"""The rows of the push boxes, where a browser's address is the identity."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select, update

from constants.push import (
    ASIDE_SECONDS,
    DEVICES_PER_ACCOUNT,
    FAILED,
    GONE,
    RETRY,
    SENT,
    TIMED_OUT,
    TIMEOUTS_BEFORE_ASIDE,
)
from models.portal.push_subscription import PushSubscription
from services.portal.push import (
    _store,
    devices_of,
    forget_device,
    record_outcomes,
    save_device,
)
from services.portal.push._store import ready_devices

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
async def test_a_device_is_dated_by_the_clock_that_dates_the_sign_outs(db_session, admin_user, monkeypatch):
    """The two are compared: by the one of the database, a device could be older than a sign-out before it."""
    ours = datetime(2031, 5, 4, 3, 2, 1, 987654, tzinfo=timezone.utc)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return ours

    monkeypatch.setattr(_store, "datetime", Clock)
    await _save(db_session, admin_user.id)
    await db_session.execute(update(PushSubscription).values(device_label="read again"))
    db_session.expire_all()
    [row] = await _rows(db_session)
    assert row.created_at.replace(tzinfo=timezone.utc) == ours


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

    await _record(db_session, GONE)

    assert await _rows(db_session) == []


async def _record(db_session, *outcomes: str, endpoint: str = ENDPOINT) -> None:
    for outcome in outcomes:
        await record_outcomes(db_session, [(endpoint, outcome)])
        await db_session.commit()


async def _is_ready(db_session, user_id: int) -> bool:
    return bool(await ready_devices(db_session, [user_id]))


@pytest.mark.asyncio
async def test_a_device_that_keeps_timing_out_is_set_aside_for_a_while(db_session, admin_user):
    await _save(db_session, admin_user.id)

    await _record(db_session, *[TIMED_OUT] * (TIMEOUTS_BEFORE_ASIDE - 1))
    assert await _is_ready(db_session, admin_user.id)
    await _record(db_session, TIMED_OUT)
    assert not await _is_ready(db_session, admin_user.id)

    # Still in the person's own list, and tried again once the time is up...
    assert len(await devices_of(db_session, admin_user.id)) == 1
    await db_session.execute(update(PushSubscription).values(
        aside_until=datetime.now(timezone.utc) - timedelta(seconds=1),
    ))
    await db_session.commit()
    assert await _is_ready(db_session, admin_user.id)
    # ... where one more is enough to send it back for as long.
    await _record(db_session, TIMED_OUT)
    assert not await _is_ready(db_session, admin_user.id)
    until = (await _rows(db_session))[0].aside_until.replace(tzinfo=timezone.utc)
    assert until - datetime.now(timezone.utc) > timedelta(seconds=ASIDE_SECONDS - 60)


@pytest.mark.asyncio
async def test_a_message_taken_starts_the_count_over(db_session, admin_user):
    await _save(db_session, admin_user.id)

    await _record(db_session, *[TIMED_OUT] * TIMEOUTS_BEFORE_ASIDE, SENT)
    assert await _is_ready(db_session, admin_user.id)
    await _record(db_session, *[TIMED_OUT] * (TIMEOUTS_BEFORE_ASIDE - 1))
    assert await _is_ready(db_session, admin_user.id)


@pytest.mark.asyncio
async def test_what_a_device_did_counts_for_one_account_only(db_session, admin_user, make_user):
    """The next one signed in on a shared computer starts afresh; signing in again does not."""
    alice = await make_user("alice", role="viewer")
    await _save(db_session, admin_user.id)
    await _record(db_session, *[TIMED_OUT] * TIMEOUTS_BEFORE_ASIDE)

    await _save(db_session, admin_user.id)
    assert not await _is_ready(db_session, admin_user.id)

    await _save(db_session, alice.id)
    assert await _is_ready(db_session, alice.id)
    await _record(db_session, TIMED_OUT)
    assert await _is_ready(db_session, alice.id)


@pytest.mark.asyncio
async def test_a_plain_refusal_sets_nothing_aside(db_session, admin_user):
    await _save(db_session, admin_user.id)

    await _record(db_session, *[FAILED, RETRY] * TIMEOUTS_BEFORE_ASIDE)

    assert await _is_ready(db_session, admin_user.id)
    assert (await _rows(db_session))[0].last_error_at is not None


@pytest.mark.asyncio
async def test_an_account_holds_so_many_devices_and_keeps_the_latest(
    db_session, admin_user, make_user
):
    alice = await make_user("alice", role="viewer")
    await _save(db_session, alice.id, "https://push.example.net/push/alice")
    for number in range(DEVICES_PER_ACCOUNT):
        await _save(db_session, admin_user.id, f"https://push.example.net/push/{number}")
    # The first one took a message since: the second is the one long gone.
    await db_session.execute(
        update(PushSubscription)
        .where(PushSubscription.endpoint.like("%/push/0"))
        .values(last_seen_at=datetime.now(timezone.utc) + timedelta(minutes=1))
    )

    await _save(db_session, admin_user.id, ENDPOINT)

    held = [d.endpoint.rsplit("/", 1)[1] for d in await devices_of(db_session, admin_user.id)]
    assert held == ["0", *(str(n) for n in range(2, DEVICES_PER_ACCOUNT)), ENDPOINT.rsplit("/", 1)[1]]
    assert len(await devices_of(db_session, alice.id)) == 1
