"""What a member keeps to themselves, or shares with somebody only, reaches nobody else."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from constants.notifications import NOTIF_CHAT_MESSAGE_REPORTED
from models.playback_stats import PlaybackSession
from models.portal.chat import ChatMessage, ChatRoom
from models.portal.event import MKNotification
from models.portal.help import HelpArticle
from models.portal.request import MediaRequest
from models.portal.social import (
    PRIVACY_COLLABORATIVE,
    PRIVACY_PRIVATE,
    PRIVACY_PUBLIC_READONLY,
    UserList,
    UserListContributor,
)
from services.portal.chat_reports import report_message
from services.portal.mk_events_marathon import compute_marathon_progress
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token
from tests.test_marathon_progress import (
    _accept_and_seat,
    _index_tmdb,
    _make_event,
    _record_playback,
)
from tests.test_marathon_progress import _make_user as _make_viewer

UNKNOWN = 999_999


def _sign_in(client, name: str) -> None:
    client.cookies.set(PORTAL_COOKIE, portal_token(name))


async def _member(db, name: str, **profile) -> int:
    user, row = await make_portal_user(db, username=name)
    for key, value in profile.items():
        setattr(row, key, value)
    await db.commit()
    return user.id


async def _list(db, owner: int, privacy: str = PRIVACY_COLLABORATIVE, contributor: int | None = None) -> int:
    row = UserList(user_id=owner, name="Test list", description="Said to nobody", privacy=privacy)
    db.add(row)
    await db.flush()
    if contributor:
        db.add(UserListContributor(list_id=row.id, user_id=contributor))
    await db.commit()
    return row.id


@pytest.mark.parametrize("hidden", [
    {"is_public": False}, {"role": "admin"}, {"account_active": False}, None,
])
async def test_a_contributor_is_somebody_one_may_ask_to_an_event(client, db_session, hidden):
    alice = await _member(db_session, "alice", is_public=True)
    bob = await _member(db_session, "bob", **{"is_public": True, **hidden}) if hidden else UNKNOWN
    shared = await _list(db_session, alice)
    _sign_in(client, "alice")

    answer = await client.post(f"/api/portal/lists/{shared}/contributors", json={"user_id": bob})

    # The same for all of them: which one it is would tell something already.
    assert (answer.status_code, answer.json()["detail"]) == (404, "user_not_found")
    assert (await client.get(f"/api/portal/lists/{shared}")).json()["contributors"] == []


async def test_a_private_profile_that_takes_part_is_not_found_by_trying_its_number(client, db_session):
    alice = await _member(db_session, "alice", is_public=True)
    bob, carol = await _member(db_session, "bob", is_public=True), await _member(db_session, "carol", is_public=False)
    shared = await _list(db_session, alice, contributor=carol)
    _sign_in(client, "alice")

    async def add(who: int) -> tuple:
        answer = await client.post(f"/api/portal/lists/{shared}/contributors", json={"user_id": who})
        return answer.status_code, answer.json().get("already"), answer.json().get("detail")

    assert [await add(bob), await add(bob)] == [(200, None, None), (200, True, None)]
    assert await add(carol) == await add(UNKNOWN) == (404, None, "user_not_found")
    # She still takes part, without a name.
    page = (await client.get(f"/api/portal/lists/{shared}")).json()
    assert sorted(one["username"] or "" for one in page["contributors"]) == ["", "bob"]


@pytest.mark.parametrize(("privacy", "is_shown"), [
    (PRIVACY_PRIVATE, False), (PRIVACY_COLLABORATIVE, True), (PRIVACY_PUBLIC_READONLY, True),
])
async def test_a_list_made_private_leaves_those_who_filled_it(client, db_session, privacy, is_shown):
    alice, bob = await _member(db_session, "alice"), await _member(db_session, "bob")
    shared = await _list(db_session, alice, contributor=bob)
    _sign_in(client, "alice")
    added = await client.post(f"/api/portal/lists/{shared}/items", json={
        "items": [{"tmdb_id": 11, "media_type": "movie", "title": "Test Movie"}],
    })
    assert added.status_code == 200, added.text
    await db_session.execute(update(UserList).values(privacy=privacy))
    await db_session.commit()

    _sign_in(client, "bob")
    mine = (await client.get("/api/portal/lists")).json()["items"]
    history = (await client.get(f"/api/portal/lists/{shared}/history")).json()["items"]
    assert ([one["id"] for one in mine] == [shared], bool(history)) == (is_shown, is_shown)


async def test_a_draft_does_not_open_by_its_address(client, db_session):
    await _member(db_session, "alice")
    _sign_in(client, "alice")
    article = await db_session.scalar(select(HelpArticle).where(HelpArticle.is_draft.is_(False)))
    if article is None:
        article = HelpArticle(slug="test-article", category="general", is_draft=False)
        db_session.add(article)
        await db_session.commit()
    address = f"/api/portal/help/articles/{article.slug}"
    assert (await client.get(address)).status_code == 200

    article.is_draft = True
    await db_session.commit()
    assert (await client.get(address)).status_code == 404


async def test_whoever_is_reported_does_not_hear_by_whom(db_session):
    author = await _member(db_session, "author", role="moderator")
    other = await _member(db_session, "other", role="moderator")
    reporter = await _member(db_session, "reporter")
    room = ChatRoom(type="general", name="test")
    db_session.add(room)
    await db_session.flush()
    message = ChatMessage(room_id=room.id, user_id=author, content="Test")
    db_session.add(message)
    await db_session.commit()

    await report_message(db_session, message.id, reporter)

    told = await db_session.scalars(
        select(MKNotification.user_id).where(MKNotification.type == NOTIF_CHAT_MESSAGE_REPORTED)
    )
    assert list(told) == [other]


async def test_why_a_request_was_refused_is_told_to_whoever_made_it(client, db_session):
    alice = await _member(db_session, "alice", is_public=False)
    await _member(db_session, "bob")
    await _member(db_session, "boss", role="admin")
    db_session.add(MediaRequest(
        user_id=alice, tmdb_id=11, media_type="movie", title="Test Movie", status="rejected", reject_reason="Between us",
    ))
    await db_session.commit()

    async def reason(name: str) -> str | None:
        _sign_in(client, name)
        answer = await client.post("/api/portal/requests/batch-status", json={"items": [{"media_type": "movie", "tmdb_id": 11}]})
        return answer.json()["results"]["movie:11"]["reject_reason"]

    assert [await reason(name) for name in ("alice", "bob", "boss")] == ["Between us", None, "Between us"]


@pytest.mark.parametrize(("ago", "ratio", "ready"), [
    (timedelta(days=60), 0.0, False),
    (timedelta(0), 0.9, True),
])
async def test_the_room_shows_what_is_watched_since_it_opened(db_session, ago, ratio, ready):
    """Who saw the film on another day starts from nothing, and is not ready."""
    host = await _make_viewer(db_session, username="host", emby_user_id="emby")
    event = await _make_event(db_session, creator=host, tmdb_items=[{"tmdb_id": 11, "media_type": "movie"}] * 2)
    await _accept_and_seat(db_session, event=event, user=host, seat=1)
    await _index_tmdb(db_session, emby_item_id="film", tmdb_id=11)
    await _record_playback(db_session, user=host, emby_item_id="film", position_ticks=90, duration_ticks=100)
    await db_session.execute(update(PlaybackSession).values(last_seen_at=datetime.now(UTC) - ago))
    await db_session.commit()

    seen = await compute_marathon_progress(db_session, event.id, host.id)

    assert (seen["participants"][0]["ratio"], seen["ready"]) == (ratio, ready)
