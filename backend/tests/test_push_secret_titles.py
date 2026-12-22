"""What a locked screen must not name: the title a member gave an event announced to
everybody, and anything adult. The bell keeps them."""
import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import sessionmaker

from constants.adult_marks import MARK_PENDING
from constants.notifications import NOTIF_EVENT_INVITATION, NOTIF_REQUEST_APPROVED
from constants.push import SENT, VAPID_SUBJECT_SETTING
from models.portal.event import MKEvent, MKNotification
from models.portal.push_subscription import PushSubscription
from services.portal import notifications as bell
from services.portal.mk_events_crud import create_event
from services.portal.push import _dispatch, _secret_titles, ensure_keys
from services.portal.push._secret_titles import secret_titles
from services.settings._kv import set_settings_map
from services.tmdb import TmdbUnavailable
from tests._adult_marks_helpers import add_mark
from tests._portal_profile_helpers import make_portal_user

CLEAN = {"adult": False, "title": "", "original_title": "", "overview": "", "keyword_ids": set()}


@pytest.fixture
def tmdb(monkeypatch) -> AsyncMock:
    """What TMDB says of every title it is asked about: nothing adult, to begin with."""
    asked = AsyncMock(return_value=CLEAN)
    monkeypatch.setattr(_secret_titles, "get_adult_signals", asked)
    return asked


def _film(tmdb_id: int = 12345, media_type: str = "movie", title: str = "Test Movie") -> dict:
    return {"tmdb_id": tmdb_id, "media_type": media_type, "title": title}


async def _event(db, kind: str, *films: dict) -> dict:
    """An event of this kind, as the bell names it."""
    creator = (await make_portal_user(db, username=f"creator-{kind}-{len(films)}"))[0].id
    event = MKEvent(
        creator_user_id=creator, title="Test Movie night", kind=kind, tmdb_ids=list(films),
        scheduled_at=datetime.now(UTC) + timedelta(hours=2), status="scheduled",
        max_participants=10,
    )
    db.add(event)
    await db.commit()
    return {"event_id": event.id, "title": event.title}


async def test_the_title_of_a_public_event_alone_is_secret(db_session, tmdb):
    public = await _event(db_session, "public", _film())
    private = await _event(db_session, "private", _film())

    assert await secret_titles(db_session, [public, private, _film(), {}]) == [
        True, False, False, False,
    ]


async def test_an_event_gone_since_keeps_its_title_to_itself(db_session, tmdb):
    assert await secret_titles(db_session, [{"event_id": 999, "title": "Test Movie night"}]) == [True]


async def test_a_title_marked_by_hand_is_secret_wherever_it_shows(db_session, tmdb):
    await add_mark(db_session, 12345)
    await add_mark(db_session, 777, "tv")
    await add_mark(db_session, 888, status=MARK_PENDING)
    event = await _event(db_session, "private", _film(1), _film(12345))

    assert await secret_titles(db_session, [
        _film(12345),
        event,
        # A ticket names a series by the part of it that is broken.
        _film(777, "season"),
        # Another title under the same number, and a report nobody has confirmed.
        _film(12345, "tv"),
        _film(888),
    ]) == [True, True, True, False, False]


@pytest.mark.parametrize("signals", [
    {"adult": True}, {"keyword_ids": {445}}, {"overview": "A pornographic film"},
])
async def test_a_title_tmdb_gives_as_adult_is_secret(db_session, tmdb, signals):
    tmdb.return_value = CLEAN | signals

    assert await secret_titles(db_session, [_film()]) == [True]
    assert tmdb.await_args.args[:2] == ("movie", 12345)


async def test_an_obscure_title_without_a_genre_is_not_adult(db_session, tmdb):
    tmdb.return_value = CLEAN | {"genres": []}

    assert await secret_titles(db_session, [_film()]) == [False]


async def test_a_title_that_spells_it_out_needs_no_number(db_session, tmdb):
    free_text = {"ticket_id": 9, "tmdb_id": None, "media_type": "other"}

    assert await secret_titles(db_session, [
        free_text | {"title": "Test porno"}, free_text | {"title": "Test sound"},
    ]) == [True, False]
    tmdb.assert_not_awaited()


@pytest.mark.parametrize("media_type", ["movie", "series", "season", "episode"])
async def test_a_library_title_without_its_number_cannot_be_checked(db_session, tmdb, media_type):
    assert await secret_titles(db_session, [_film(None, media_type)]) == [True]
    tmdb.assert_not_awaited()


async def test_a_silent_tmdb_leaves_titles_out_after_one_wait(db_session, tmdb):
    tmdb.side_effect = TmdbUnavailable("tmdb_request_failed")

    assert await secret_titles(db_session, [_film(1), _film(2), _film(3)]) == [True] * 3
    assert tmdb.await_count == 1


async def test_a_slow_tmdb_holds_the_messages_up_for_so_long_and_no_longer(
    db_session, tmdb, monkeypatch
):
    """However many titles there are: the ones answered in time keep their name."""
    monkeypatch.setattr(_secret_titles, "TITLES_CHECK_SECONDS", 0.2)
    answered = []

    async def slower_each_time(_type, tmdb_id, _db, *, strict):
        await asyncio.sleep(0 if not answered else 30)
        answered.append(tmdb_id)
        return CLEAN

    tmdb.side_effect = slower_each_time
    films = [_film(tmdb_id) for tmdb_id in range(1, 21)]

    secret = await asyncio.wait_for(secret_titles(db_session, films), 5)

    assert [film["tmdb_id"] for film, hidden in zip(films, secret, strict=True) if not hidden] == answered
    assert len(answered) == 1
    # The session still serves whoever comes next.
    assert await db_session.scalar(select(MKEvent.id)) is None


async def test_a_title_told_to_many_is_looked_up_once(db_session, tmdb):
    await secret_titles(db_session, [_film()] * 50)

    assert tmdb.await_count == 1


@pytest.fixture
async def phone(db_session, tmdb, monkeypatch) -> tuple[int, AsyncMock, list]:
    """A member with a phone, and what a commit leaves running, to be awaited by hand."""
    member = (await make_portal_user(db_session, username="alice"))[0].id
    await ensure_keys(db_session)
    await set_settings_map(db_session, {VAPID_SUBJECT_SETTING: "mailto:admin@example.invalid"})
    db_session.add(PushSubscription(
        user_id=member, endpoint="https://push.example.net/push/alice", p256dh="k", auth="a",
    ))
    await db_session.commit()
    send, running = AsyncMock(return_value=SENT), []
    monkeypatch.setattr(_dispatch, "send_to_device", send)
    monkeypatch.setattr(_dispatch, "safe_create_task", lambda coro, **_: running.append(coro))
    monkeypatch.setattr(_dispatch, "AsyncSessionLocal", sessionmaker(
        bind=db_session.bind, class_=AsyncSession, expire_on_commit=False,
    ))
    return member, send, running


async def _on_the_phone(send, running) -> str:
    for left in running:
        await left
    return send.await_args.kwargs["payload"]["body"]


async def _on_the_bell(db, member: int) -> str:
    return (await db.scalar(
        select(MKNotification.payload).where(MKNotification.user_id == member)
    ))["title"]


async def test_the_phone_leaves_out_what_the_bell_says_of_a_public_event(db_session, phone):
    member, send, running = phone
    bob = (await make_portal_user(db_session, username="bob"))[0].id

    await create_event(
        db_session, bob, title="Test Movie night", kind="public", tmdb_ids=[_film()],
        scheduled_at=datetime.now(UTC) + timedelta(hours=2), comment=None, max_participants=10,
    )

    assert await _on_the_phone(send, running) == "bob vous invite."
    assert await _on_the_bell(db_session, member) == "Test Movie night"


async def test_the_phone_leaves_out_the_name_of_an_adult_film(db_session, phone):
    member, send, running = phone
    await add_mark(db_session, 12345)

    await bell.create(db_session, member, NOTIF_REQUEST_APPROVED, _film())
    await db_session.commit()

    assert await _on_the_phone(send, running) == "Les détails sont dans le portail."
    assert await _on_the_bell(db_session, member) == "Test Movie"


async def test_the_phone_still_names_everything_else(db_session, phone):
    member, send, running = phone
    private = await _event(db_session, "private", _film())

    await bell.create(
        db_session, member, NOTIF_EVENT_INVITATION,
        private | {"from": "Bob", "scheduled_at": "2999-01-01T21:00:00+00:00"},
    )
    await db_session.commit()

    assert await _on_the_phone(send, running) == "Bob vous invite : Test Movie night"
