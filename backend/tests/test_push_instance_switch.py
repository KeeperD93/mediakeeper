"""The administrator's hold on the chain: one switch, and what the screen reads.

Turning notifications off must stop every send, the test button included, and
tell the member rather than let them turn on something that cannot work.
"""
from unittest.mock import patch

import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from constants.push import PUSH_ENABLED_SETTING, SENT, VAPID_SUBJECT_SETTING
from services.portal.push import b64url_encode, ensure_keys
from services.settings._kv import set_settings_map

ENDPOINT = "https://push.example.net/push/JzLQ3raZJfFBR0aqvOMsLrt54w4rJUsV"
AUTH = b64url_encode(b"0123456789abcdef")


def _box() -> dict:
    key = ec.generate_private_key(ec.SECP256R1())
    return {
        "endpoint": ENDPOINT,
        "p256dh": b64url_encode(
            key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
        ),
        "auth": AUTH,
    }


@pytest.fixture
async def ready_instance(db_session):
    """An instance a message can leave from: its key pair and a contact."""
    await ensure_keys(db_session)
    await set_settings_map(db_session, {VAPID_SUBJECT_SETTING: "mailto:admin@example.invalid"})
    await db_session.commit()


async def _switch(db_session, on: bool) -> None:
    await set_settings_map(db_session, {PUSH_ENABLED_SETTING: "true" if on else "false"})
    await db_session.commit()


@pytest.mark.asyncio
async def test_a_ready_instance_says_so_to_the_browser(
    client, admin_user, portal_login, ready_instance
):
    await portal_login(client)
    r = await client.get("/api/portal/push/key")
    assert r.status_code == 200
    assert r.json()["ready"] is True


@pytest.mark.asyncio
async def test_an_instance_switched_off_says_it_is_not_ready(
    client, admin_user, db_session, portal_login, ready_instance
):
    await portal_login(client)
    await _switch(db_session, on=False)

    r = await client.get("/api/portal/push/key")

    assert r.status_code == 200
    # The key still travels: the browser may already hold a subscription of it.
    assert r.json()["key"]
    assert r.json()["ready"] is False


@pytest.mark.asyncio
async def test_an_instance_with_no_contact_says_it_is_not_ready(
    client, admin_user, portal_login
):
    """Nothing to sign with: an instance behind no configured address."""
    await portal_login(client)
    r = await client.get("/api/portal/push/key")
    assert r.json()["ready"] is False


@pytest.mark.asyncio
async def test_the_test_button_sends_nothing_while_the_switch_is_off(
    client, admin_user, db_session, portal_login, ready_instance
):
    await portal_login(client)
    await client.post("/api/portal/push/subscribe", json=_box())
    await _switch(db_session, on=False)

    with patch("api.portal.push.push.send_to_device", return_value=SENT) as send:
        r = await client.post("/api/portal/push/test")

    assert r.status_code == 200
    assert r.json() == {"reached": 0, "gone": 0}
    send.assert_not_called()


@pytest.mark.asyncio
async def test_the_state_of_the_chain_is_not_served_to_a_visitor(client):
    r = await client.get("/api/portal/push/status")
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_the_state_of_the_chain_tells_the_admin_what_is_missing(
    client, admin_user, db_session, portal_login
):
    await portal_login(client)

    before = (await client.get("/api/portal/push/status")).json()
    assert before == {
        "keys_ready": False,
        "contact_ready": False,
        "devices": 0,
        "last_error_at": None,
    }

    await ensure_keys(db_session)
    await set_settings_map(db_session, {VAPID_SUBJECT_SETTING: "mailto:admin@example.invalid"})
    await db_session.commit()
    await client.post("/api/portal/push/subscribe", json=_box())

    after = (await client.get("/api/portal/push/status")).json()
    assert after["keys_ready"] is True
    assert after["contact_ready"] is True
    assert after["devices"] == 1
    assert after["last_error_at"] is None


@pytest.mark.asyncio
async def test_the_admin_screen_reads_and_writes_the_switch(client, admin_user, portal_login):
    await portal_login(client)

    assert (await client.get("/api/portal/admin/settings")).json()["push.enabled"] is True

    r = await client.patch("/api/portal/admin/settings", json={"push.enabled": False})

    assert r.status_code == 200
    assert r.json()["push.enabled"] is False
    assert (await client.get("/api/portal/admin/settings")).json()["push.enabled"] is False
