"""The four portal push endpoints: the key, the box, its removal, one test."""
import asyncio
from unittest.mock import patch

import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from sqlalchemy import select

from constants.push import GONE, SENT
from models.portal.push_subscription import PushSubscription
from services.portal.push import b64url_encode

ENDPOINT = "https://push.example.net/push/JzLQ3raZJfFBR0aqvOMsLrt54w4rJUsV"
OTHER_ENDPOINT = "https://push.example.net/push/8kQpR2vXmN4bL7wT1yZ3cF6hJ9sA5dE0"
AUTH = b64url_encode(b"0123456789abcdef")


def _device_key() -> str:
    key = ec.generate_private_key(ec.SECP256R1())
    return b64url_encode(
        key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    )


def _box(endpoint: str = ENDPOINT, **over) -> dict:
    return {"endpoint": endpoint, "p256dh": _device_key(), "auth": AUTH, **over}


async def _rows(db_session) -> list[PushSubscription]:
    result = await db_session.execute(select(PushSubscription).order_by(PushSubscription.id))
    return list(result.scalars().all())


@pytest.mark.asyncio
async def test_the_key_is_generated_once_and_handed_back_unchanged(client, admin_user, portal_login):
    await portal_login(client)

    first = await client.get("/api/portal/push/key")
    second = await client.get("/api/portal/push/key")

    assert first.status_code == 200
    assert len(first.json()["key"]) > 80
    assert second.json()["key"] == first.json()["key"]


@pytest.mark.asyncio
async def test_the_key_is_not_handed_to_a_visitor(client):
    r = await client.get("/api/portal/push/key")
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_a_device_is_held_for_the_signed_in_account(client, admin_user, db_session, portal_login):
    await portal_login(client)

    r = await client.post("/api/portal/push/subscribe", json=_box(label="A browser"))

    assert r.status_code == 200
    rows = await _rows(db_session)
    assert len(rows) == 1
    assert rows[0].user_id == admin_user.id
    assert rows[0].endpoint == ENDPOINT
    assert rows[0].device_label == "A browser"


@pytest.mark.asyncio
async def test_subscribing_twice_updates_the_same_row(client, admin_user, db_session, portal_login):
    await portal_login(client)
    await client.post("/api/portal/push/subscribe", json=_box(label="first"))

    second = _box(label="second")
    r = await client.post("/api/portal/push/subscribe", json=second)

    assert r.status_code == 200
    rows = await _rows(db_session)
    assert len(rows) == 1
    assert rows[0].device_label == "second"
    assert rows[0].p256dh == second["p256dh"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body",
    [
        {"endpoint": "http://push.example.net/push/abc", "p256dh": "k", "auth": "a"},
        {"endpoint": "javascript:alert(1)", "p256dh": "k", "auth": "a"},
        {"endpoint": "https://push.example.net/" + "x" * 500, "p256dh": "k", "auth": "a"},
        {"endpoint": ENDPOINT, "p256dh": "k", "auth": "a", "unexpected": "field"},
        {"endpoint": ENDPOINT, "p256dh": "k", "auth": "a", "label": "bad\x00label"},
        {"endpoint": "", "p256dh": "k", "auth": "a"},
        {"p256dh": "k", "auth": "a"},
    ],
)
async def test_a_malformed_box_is_refused(client, admin_user, db_session, portal_login, body):
    await portal_login(client)

    r = await client.post("/api/portal/push/subscribe", json=body)

    assert r.status_code == 422
    assert await _rows(db_session) == []


@pytest.mark.asyncio
async def test_a_device_is_forgotten_on_request(client, admin_user, db_session, portal_login):
    await portal_login(client)
    await client.post("/api/portal/push/subscribe", json=_box())

    r = await client.post("/api/portal/push/unsubscribe", json={"endpoint": ENDPOINT})

    assert r.status_code == 200
    assert await _rows(db_session) == []


@pytest.mark.asyncio
async def test_nobody_can_forget_a_device_they_do_not_hold(
    client, admin_user, db_session, make_user, portal_login
):
    alice = await make_user("alice", role="viewer")
    db_session.add(
        PushSubscription(user_id=alice.id, endpoint=OTHER_ENDPOINT, p256dh="k", auth="a")
    )
    await db_session.commit()
    await portal_login(client)

    r = await client.post("/api/portal/push/unsubscribe", json={"endpoint": OTHER_ENDPOINT})

    assert r.status_code == 404
    assert r.json()["detail"] == "not_found"
    assert len(await _rows(db_session)) == 1


@pytest.mark.asyncio
async def test_a_test_without_any_device_says_so(client, admin_user, portal_login):
    await portal_login(client)

    r = await client.post("/api/portal/push/test")

    assert r.status_code == 404
    assert r.json()["detail"] == "no_device"


@pytest.mark.asyncio
async def test_a_test_reaches_every_device_of_the_account(client, admin_user, db_session, portal_login):
    await portal_login(client)
    await client.post("/api/portal/push/subscribe", json=_box())
    await client.post("/api/portal/push/subscribe", json=_box(OTHER_ENDPOINT))

    with patch("api.portal.push.push.send_to_device", return_value=SENT) as send:
        r = await client.post("/api/portal/push/test")

    assert r.status_code == 200
    assert r.json() == {"reached": 2, "gone": 0}
    assert send.call_count == 2
    # The wording is the server's, in the reader's language.
    payload = send.call_args.kwargs["payload"]
    assert payload["body"]
    assert payload["url"] == "/portal"
    assert len(await _rows(db_session)) == 2


@pytest.mark.asyncio
async def test_a_device_reported_gone_is_dropped_by_the_test(client, admin_user, db_session, portal_login):
    await portal_login(client)
    await client.post("/api/portal/push/subscribe", json=_box())

    with patch("api.portal.push.push.send_to_device", return_value=GONE):
        r = await client.post("/api/portal/push/test")

    assert r.status_code == 200
    assert r.json() == {"reached": 0, "gone": 1}
    assert await _rows(db_session) == []


@pytest.mark.asyncio
async def test_a_visitor_can_neither_subscribe_nor_test(client):
    assert (await client.post("/api/portal/push/subscribe", json=_box())).status_code == 401
    assert (await client.post("/api/portal/push/test")).status_code == 401


@pytest.mark.asyncio
async def test_the_test_reaches_the_devices_side_by_side(client, admin_user, portal_login):
    """Two devices are pushed to at once, not one after the other.

    Counted rather than timed: the stand-in records how many sends are in
    flight together, so a sequential loop reads 1 and fails outright.
    """
    await portal_login(client)
    await client.post("/api/portal/push/subscribe", json=_box())
    await client.post("/api/portal/push/subscribe", json=_box(OTHER_ENDPOINT))

    in_flight = 0
    peak = 0

    async def _send(*_args, **_kwargs):
        nonlocal in_flight, peak
        in_flight += 1
        peak = max(peak, in_flight)
        await asyncio.sleep(0)
        in_flight -= 1
        return SENT

    with patch("api.portal.push.push.send_to_device", new=_send):
        r = await client.post("/api/portal/push/test")

    assert r.status_code == 200
    assert r.json() == {"reached": 2, "gone": 0}
    assert peak == 2
