"""The rows of the push boxes, where a browser's address is the identity."""
import pytest
from sqlalchemy import select

from models.portal.push_subscription import PushSubscription
from services.portal.push import (
    devices_of,
    drop_gone_device,
    forget_device,
    save_device,
)

ENDPOINT = "https://push.example.net/push/JzLQ3raZJfFBR0aqvOMsLrt54w4rJUsV"
OTHER_ENDPOINT = "https://push.example.net/push/8kQpR2vXmN4bL7wT1yZ3cF6hJ9sA5dE0"


async def _rows(db_session) -> list[PushSubscription]:
    result = await db_session.execute(select(PushSubscription).order_by(PushSubscription.id))
    return list(result.scalars().all())


async def _save(db_session, user_id: int, endpoint: str = ENDPOINT, **over) -> None:
    await save_device(
        db_session,
        user_id,
        endpoint=endpoint,
        p256dh=over.get("p256dh", "device-key"),
        auth=over.get("auth", "secret"),
        label=over.get("label"),
    )
    await db_session.commit()


@pytest.mark.asyncio
async def test_a_device_is_held_once_per_address(db_session, admin_user):
    await _save(db_session, admin_user.id, label="first")
    await _save(db_session, admin_user.id, label="second", p256dh="rotated")

    rows = await _rows(db_session)
    assert len(rows) == 1
    assert rows[0].device_label == "second"
    assert rows[0].p256dh == "rotated"


@pytest.mark.asyncio
async def test_a_shared_browser_follows_whoever_signed_in_last(db_session, admin_user, make_user):
    """One browser hands out one address: it belongs to the person signed in."""
    alice = await make_user("alice", role="viewer")
    await _save(db_session, admin_user.id, label="shared computer")

    await _save(db_session, alice.id, label="shared computer")

    rows = await _rows(db_session)
    assert len(rows) == 1
    assert rows[0].user_id == alice.id
    assert await devices_of(db_session, admin_user.id) == []
    assert len(await devices_of(db_session, alice.id)) == 1


@pytest.mark.asyncio
async def test_two_devices_of_one_account_both_stand(db_session, admin_user):
    await _save(db_session, admin_user.id, ENDPOINT, label="phone")
    await _save(db_session, admin_user.id, OTHER_ENDPOINT, label="laptop")

    devices = await devices_of(db_session, admin_user.id)
    assert [d.device_label for d in devices] == ["phone", "laptop"]


@pytest.mark.asyncio
async def test_forgetting_touches_only_the_account_that_asks(db_session, admin_user, make_user):
    alice = await make_user("alice", role="viewer")
    await _save(db_session, admin_user.id, ENDPOINT)
    await _save(db_session, alice.id, OTHER_ENDPOINT)

    assert await forget_device(db_session, admin_user.id, endpoint=OTHER_ENDPOINT) is False
    assert await forget_device(db_session, admin_user.id, endpoint=ENDPOINT) is True
    await db_session.commit()

    rows = await _rows(db_session)
    assert [r.user_id for r in rows] == [alice.id]


@pytest.mark.asyncio
async def test_a_device_reported_gone_leaves_whoever_held_it(db_session, admin_user):
    await _save(db_session, admin_user.id)

    await drop_gone_device(db_session, endpoint=ENDPOINT)
    await db_session.commit()

    assert await _rows(db_session) == []
