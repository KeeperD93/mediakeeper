"""The bell's own graft point: what the devices get, and when.

A notification written on the bell must reach the phones only once its
transaction lands, exactly once per device, and never for a type no device is
told about.
"""
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import sessionmaker

from constants.notifications import (
    NOTIF_EVENT_ROOM_OPEN,
    NOTIF_LIST_COPIED,
    NOTIF_REQUEST_AVAILABLE,
    NOTIF_TICKET_REPLIED,
    NOTIF_TICKET_RESOLVED,
    TICKET_NEWS_WINDOW_SECONDS,
)
from constants.push import FAILED, GONE, SENT, VAPID_SUBJECT_SETTING
from models.portal.profile import UserProfile
from models.portal.push_subscription import PushSubscription
from services.portal import notifications as bell
from services.portal.push import _dispatch, b64url_encode, ensure_keys
from services.settings._kv import set_settings_map

ENDPOINT = "https://push.example.net/push/JzLQ3raZJfFBR0aqvOMsLrt54w4rJUsV"
OTHER_ENDPOINT = "https://push.example.net/push/8kQpR2vXmN4bL7wT1yZ3cF6hJ9sA5dE0"
THIRD_ENDPOINT = "https://push.example.net/push/5mW8nK2qT7bY1xV4cZ6hJ3sA9dE0rLpQ"
AUTH = b64url_encode(b"0123456789abcdef")
P256DH = b64url_encode(b"\x04" + b"\x01" * 64)

BELL_PAYLOAD = {
    "tmdb_id": 12345,
    "media_type": "movie",
    "title": "Test Movie",
    "request_id": 7,
}


def _factory(db_session):
    """Sessionmaker on the engine the fixture uses, so the detached send sees
    the rows the test committed."""
    return sessionmaker(bind=db_session.bind, class_=AsyncSession, expire_on_commit=False)


@pytest.fixture
async def reader(db_session, make_user):
    """A member with notifications turned on for two of their devices."""
    user = await make_user("alice", role="user")
    for endpoint in (ENDPOINT, OTHER_ENDPOINT):
        db_session.add(PushSubscription(
            user_id=user.id, endpoint=endpoint, p256dh=P256DH, auth=AUTH,
            device_label="A browser",
        ))
    await ensure_keys(db_session)
    await set_settings_map(db_session, {VAPID_SUBJECT_SETTING: "mailto:admin@example.invalid"})
    await db_session.commit()
    return user


async def _devices(db_session) -> list[PushSubscription]:
    rows = await db_session.execute(
        select(PushSubscription).order_by(PushSubscription.id)
    )
    return list(rows.scalars().all())


@pytest.mark.asyncio
async def test_a_notification_leaves_only_once_its_transaction_lands(db_session, reader):
    with patch.object(_dispatch, "_deliver", new=AsyncMock()) as deliver:
        await bell.create(db_session, reader.id, NOTIF_REQUEST_AVAILABLE, BELL_PAYLOAD)
        deliver.assert_not_called()

        await db_session.commit()

    deliver.assert_called_once()
    queued = deliver.call_args.args[0]
    assert [(q.user_id, q.kind) for q in queued] == [(reader.id, NOTIF_REQUEST_AVAILABLE)]


@pytest.mark.asyncio
async def test_a_notification_rolled_back_never_leaves(db_session, reader):
    with patch.object(_dispatch, "_deliver", new=AsyncMock()) as deliver:
        await bell.create(db_session, reader.id, NOTIF_REQUEST_AVAILABLE, BELL_PAYLOAD)
        await db_session.rollback()
        # The row is gone with the transaction, and a later commit on the same
        # session must not send what that one wrote.
        await db_session.commit()

    deliver.assert_not_called()


def _sent(deliver) -> list[int]:
    return [q.payload["request_id"] for call in deliver.call_args_list for q in call.args[0]]


@pytest.mark.asyncio
async def test_a_savepoint_released_sends_nothing_before_the_transaction_lands(db_session, reader):
    reader_id = reader.id
    with patch.object(_dispatch, "_deliver", new=AsyncMock()) as deliver:
        async with db_session.begin_nested():
            await bell.create(db_session, reader_id, NOTIF_REQUEST_AVAILABLE, BELL_PAYLOAD)
            async with db_session.begin_nested():
                pass
        deliver.assert_not_called()
        await db_session.rollback()
        await db_session.commit()
        deliver.assert_not_called()

        async with db_session.begin_nested():
            await bell.create(db_session, reader_id, NOTIF_REQUEST_AVAILABLE, BELL_PAYLOAD)
        await db_session.commit()

    assert _sent(deliver) == [7]


@pytest.mark.asyncio
async def test_a_savepoint_undone_takes_back_its_own_notifications_only(db_session, reader):
    async def tell(request_id: int) -> None:
        payload = BELL_PAYLOAD | {"request_id": request_id}
        await bell.create(db_session, reader.id, NOTIF_REQUEST_AVAILABLE, payload)

    with patch.object(_dispatch, "_deliver", new=AsyncMock()) as deliver:
        await tell(1)
        with pytest.raises(RuntimeError):
            async with db_session.begin_nested():
                await tell(2)
                async with db_session.begin_nested():
                    await tell(3)
                raise RuntimeError("synthetic failure")
        async with db_session.begin_nested():
            await tell(4)
        await db_session.commit()

    assert _sent(deliver) == [1, 4]


@pytest.mark.asyncio
async def test_a_type_no_device_is_told_about_queues_nothing(db_session, reader):
    with patch.object(_dispatch, "_deliver", new=AsyncMock()) as deliver:
        await bell.create(db_session, reader.id, NOTIF_LIST_COPIED, {"source_list_id": 3})
        await db_session.commit()

    deliver.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", [NOTIF_TICKET_REPLIED, NOTIF_TICKET_RESOLVED])
async def test_what_may_be_taken_back_waits_that_long_and_holds_up_nothing_else(
    db_session, reader, monkeypatch, kind
):
    with (
        patch.object(_dispatch, "_deliver", new=AsyncMock()) as deliver,
        patch.object(_dispatch, "_deliver_later", new=AsyncMock()) as later,
    ):
        await bell.create(db_session, reader.id, NOTIF_REQUEST_AVAILABLE, BELL_PAYLOAD)
        line = await bell.create(db_session, reader.id, kind, {"ticket_id": 3})
        await db_session.commit()

    assert [q.kind for q in deliver.call_args.args[0]] == [NOTIF_REQUEST_AVAILABLE]
    held = later.call_args.args[0]
    assert [(q.kind, q.row_id) for q in held] == [(kind, line.id)]

    monkeypatch.setattr(_dispatch, "AsyncSessionLocal", _factory(db_session))
    waits = AsyncMock()
    monkeypatch.setattr(_dispatch.asyncio, "sleep", waits)
    with patch.object(_dispatch, "_deliver", new=AsyncMock()) as deliver:
        await _dispatch._deliver_later(held)

    assert waits.await_args_list[0].args == (TICKET_NEWS_WINDOW_SECONDS,)
    deliver.assert_awaited_once_with(held)


@pytest.mark.asyncio
async def test_every_device_of_the_reader_gets_the_message(db_session, reader, monkeypatch):
    monkeypatch.setattr(_dispatch, "AsyncSessionLocal", _factory(db_session))
    send = AsyncMock(return_value=SENT)
    monkeypatch.setattr(_dispatch, "send_to_device", send)

    await _dispatch._deliver([_dispatch._Queued(
        user_id=reader.id, kind=NOTIF_REQUEST_AVAILABLE, payload=BELL_PAYLOAD,
    )])

    assert send.await_count == 2
    assert {call.args[0] for call in send.await_args_list} == {ENDPOINT, OTHER_ENDPOINT}
    payload = send.await_args.kwargs["payload"]
    assert payload["url"] == "/portal/media/movie/12345"
    assert "Test Movie" in payload["body"]
    assert send.await_args.kwargs["expires_in"] is None


@pytest.mark.asyncio
async def test_a_reminder_is_handed_over_with_the_time_it_has_left(
    db_session, reader, monkeypatch
):
    monkeypatch.setattr(_dispatch, "AsyncSessionLocal", _factory(db_session))
    send = AsyncMock(return_value=SENT)
    monkeypatch.setattr(_dispatch, "send_to_device", send)

    def reminder(minutes: float) -> _dispatch._Queued:
        start = datetime.now(UTC) + timedelta(minutes=minutes)
        return _dispatch._Queued(
            user_id=reader.id,
            kind=NOTIF_EVENT_ROOM_OPEN,
            payload={"event_id": 3, "title": "Test Movie night", "scheduled_at": start.isoformat()},
        )

    await _dispatch._deliver([reminder(-1)])
    send.assert_not_awaited()

    await _dispatch._deliver([reminder(4)])
    assert send.await_args.kwargs["payload"]["url"] == "/portal/rooms/3"
    assert 230 <= send.await_args.kwargs["expires_in"] <= 240


@pytest.mark.asyncio
async def test_a_device_its_service_reports_gone_is_forgotten(db_session, reader, monkeypatch):
    monkeypatch.setattr(_dispatch, "AsyncSessionLocal", _factory(db_session))
    monkeypatch.setattr(_dispatch, "send_to_device", AsyncMock(side_effect=[SENT, GONE]))

    await _dispatch._deliver([_dispatch._Queued(
        user_id=reader.id, kind=NOTIF_REQUEST_AVAILABLE, payload=BELL_PAYLOAD,
    )])

    remaining = await _devices(db_session)
    assert [d.endpoint for d in remaining] == [ENDPOINT]
    assert remaining[0].last_error_at is None


@pytest.mark.asyncio
async def test_what_came_of_each_send_is_written_on_the_device(db_session, reader, monkeypatch):
    monkeypatch.setattr(_dispatch, "AsyncSessionLocal", _factory(db_session))
    monkeypatch.setattr(_dispatch, "send_to_device", AsyncMock(side_effect=[SENT, FAILED]))
    before = [d.last_seen_at for d in await _devices(db_session)]

    await _dispatch._deliver([_dispatch._Queued(
        user_id=reader.id, kind=NOTIF_REQUEST_AVAILABLE, payload=BELL_PAYLOAD,
    )])

    reached, failed = await _devices(db_session)
    assert reached.last_seen_at > before[0]
    assert reached.last_error_at is None
    assert failed.last_error_at is not None


@pytest.mark.asyncio
async def test_nothing_leaves_an_instance_whose_switch_is_off(db_session, reader, monkeypatch):
    monkeypatch.setattr(_dispatch, "AsyncSessionLocal", _factory(db_session))
    send = AsyncMock(return_value=SENT)
    monkeypatch.setattr(_dispatch, "send_to_device", send)
    await set_settings_map(db_session, {"portal.push.enabled": "false"})
    await db_session.commit()

    await _dispatch._deliver([_dispatch._Queued(
        user_id=reader.id, kind=NOTIF_REQUEST_AVAILABLE, payload=BELL_PAYLOAD,
    )])

    send.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_message_is_written_in_the_reader_s_own_language(
    db_session, reader, monkeypatch
):
    monkeypatch.setattr(_dispatch, "AsyncSessionLocal", _factory(db_session))
    send = AsyncMock(return_value=SENT)
    monkeypatch.setattr(_dispatch, "send_to_device", send)
    profile = (await db_session.execute(
        select(UserProfile).where(UserProfile.user_id == reader.id)
    )).scalar_one()
    profile.language = "en"
    await db_session.commit()

    await _dispatch._deliver([_dispatch._Queued(
        user_id=reader.id, kind=NOTIF_REQUEST_AVAILABLE, payload=BELL_PAYLOAD,
    )])

    assert "is now available" in send.await_args.kwargs["payload"]["body"]


@pytest.mark.asyncio
async def test_a_send_that_breaks_leaves_the_next_reader_served(
    db_session, reader, make_user, monkeypatch
):
    """A fault of ours on one send takes neither the batch nor its records along."""
    bob = await make_user("bob", role="user")
    db_session.add(PushSubscription(
        user_id=bob.id, endpoint=THIRD_ENDPOINT, p256dh=P256DH, auth=AUTH,
        device_label="Another browser",
    ))
    await db_session.commit()
    monkeypatch.setattr(_dispatch, "AsyncSessionLocal", _factory(db_session))
    send = AsyncMock(side_effect=[RuntimeError("unreadable key"), GONE, SENT])
    monkeypatch.setattr(_dispatch, "send_to_device", send)

    await _dispatch._deliver([
        _dispatch._Queued(user_id=reader.id, kind=NOTIF_REQUEST_AVAILABLE, payload=BELL_PAYLOAD),
        _dispatch._Queued(user_id=bob.id, kind=NOTIF_REQUEST_AVAILABLE, payload=BELL_PAYLOAD),
    ])

    assert send.await_count == 3
    # What the others came to is written down, and nothing about the broken one.
    first, second = await _devices(db_session)
    assert (first.endpoint, first.last_error_at) == (ENDPOINT, None)
    assert second.endpoint == THIRD_ENDPOINT
