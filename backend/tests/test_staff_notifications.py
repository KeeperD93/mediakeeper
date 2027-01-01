"""The administrators hear of a request to settle, of an account that closes and of
new duplicates: the right ones among them, and once for each."""
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import update

from constants.notifications import (
    NOTIF_ACCOUNT_EXPIRED,
    NOTIF_DUPLICATE_FOUND,
    NOTIF_NEW_REQUEST,
)
from models.ignored_duplicate import IgnoredDoublon
from models.portal.profile import UserProfile
from models.portal.request import RequestQuota
from services.emby import library
from services.portal import admin_users_expiration
from services.portal import notifications as notifs
from services.portal.admin_settings import PORTAL_SETTING_FLAGS
from services.portal.requests import create_request
from services.portal.requests_quota import current_month
from services.portal.requests_status import update_request_status
from services.portal.staff_notifications import tell_new_duplicates
from services.scheduler import _handlers
from services.settings import set_setting
from tests._adult_marks_helpers import add_mark
from tests._detached_notices_helpers import told
from tests._portal_profile_helpers import make_portal_user

MOVIE = {"tmdb_id": 12345, "media_type": "movie", "title": "Test Movie"}


@pytest.fixture
async def team(db_session, monkeypatch):
    """Two administrators, one of them let into the backoffice, a moderator and a member."""
    monkeypatch.setenv("MK_ADMIN_USERS", "owner")
    assert "portal.allow_adult_requests" in PORTAL_SETTING_FLAGS
    await set_setting(db_session, "portal.allow_adult_requests", "true")
    ids = {}
    for name, role in (
        ("owner", "admin"), ("helper", "admin"), ("mod", "moderator"), ("alice", "viewer"),
    ):
        ids[name] = (await make_portal_user(db_session, username=name, role=role))[0].id
        # Written out: SQLite holds the server-side defaults of these flags as text.
        db_session.add(RequestQuota(
            user_id=ids[name], month=await current_month(db_session), used=0, max_allowed=10,
            unlimited=False, auto_approve=False,
        ))
    await db_session.commit()
    return ids


async def _readers(db, kind: str) -> list[int]:
    return [n.user_id for n in await told(db, kind)]


def _break_the_bell(monkeypatch) -> None:
    async def refuses(*_args, **_kwargs):
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr(notifs, "create_many", refuses)


@pytest.mark.asyncio
async def test_a_request_to_settle_goes_to_those_who_can_settle_it(db_session, team):
    result = await create_request(db_session, team["alice"], MOVIE)

    rows = await told(db_session, NOTIF_NEW_REQUEST)
    # Not the moderator: only an administrator can answer it.
    assert [n.user_id for n in rows] == [team["owner"], team["helper"]]
    assert rows[0].payload == {"request_id": result["id"], **MOVIE}


@pytest.mark.asyncio
async def test_a_refused_try_tells_nothing_and_a_new_ask_after_a_no_does(db_session, team):
    first = await create_request(db_session, team["alice"], MOVIE)
    assert (await create_request(db_session, team["alice"], MOVIE))["error"] == "already_requested"
    assert len(await told(db_session, NOTIF_NEW_REQUEST)) == 2

    await update_request_status(db_session, first["id"], "rejected", team["owner"])
    await create_request(db_session, team["alice"], MOVIE)

    assert len(await told(db_session, NOTIF_NEW_REQUEST)) == 4


@pytest.mark.asyncio
@pytest.mark.parametrize("hides, refusal, told_of_it", [
    (True, "adult_content_hidden", []),
    (False, None, ["owner", "helper"]),
])
async def test_a_title_refused_as_adult_tells_nobody(db_session, team, hides, refusal, told_of_it):
    await add_mark(db_session, MOVIE["tmdb_id"])
    await db_session.execute(
        update(UserProfile).where(UserProfile.user_id == team["alice"]).values(hide_adult=hides)
    )

    result = await create_request(db_session, team["alice"], MOVIE)

    assert result.get("error") == refusal
    assert await _readers(db_session, NOTIF_NEW_REQUEST) == [team[name] for name in told_of_it]


@pytest.mark.asyncio
async def test_a_request_approved_on_its_own_leaves_nothing_to_settle(db_session, team):
    await db_session.execute(
        update(RequestQuota).where(RequestQuota.user_id == team["alice"]).values(auto_approve=True)
    )
    await db_session.commit()

    result = await create_request(db_session, team["alice"], MOVIE)

    assert result["auto_approved"] is True
    assert await told(db_session, NOTIF_NEW_REQUEST) == []


@pytest.mark.asyncio
async def test_an_administrator_is_not_told_of_a_request_they_made(db_session, team):
    await create_request(db_session, team["helper"], MOVIE, is_admin=True)
    assert await _readers(db_session, NOTIF_NEW_REQUEST) == [team["owner"]]

    await create_request(
        db_session, team["alice"],
        {**MOVIE, "tmdb_id": 54321, "requested_by_admin": team["owner"]}, is_admin=True,
    )
    assert await _readers(db_session, NOTIF_NEW_REQUEST) == [team["owner"], team["helper"]]


@pytest.mark.asyncio
async def test_a_request_is_made_even_when_the_bell_breaks(db_session, team, monkeypatch):
    _break_the_bell(monkeypatch)

    result = await create_request(db_session, team["alice"], MOVIE)

    assert result["success"] is True
    assert result["quota"]["used"] == 1
    await db_session.rollback()
    assert (await create_request(db_session, team["alice"], MOVIE))["error"] == "already_requested"


async def _expired(db, name: str = "bob"):
    user, profile = await make_portal_user(db, username=name, display_name="Bob")
    profile.access_end_date = datetime.now(UTC) - timedelta(days=1)
    await db.commit()
    return user, profile


@pytest.mark.asyncio
async def test_an_expired_account_is_told_once_to_the_backoffice(db_session, team, monkeypatch):
    # The media server refuses, so the pass comes back for the same account.
    monkeypatch.setattr(
        admin_users_expiration, "set_emby_user_enabled",
        AsyncMock(return_value={"ok": False, "error": "synthetic"}),
    )
    user, profile = await _expired(db_session)

    for _ in range(2):
        assert (await admin_users_expiration.expire_due_users(db_session))["processed"] == 1
    assert await admin_users_expiration.expire_profile_if_due(db_session, profile, user) is True

    rows = await told(db_session, NOTIF_ACCOUNT_EXPIRED)
    assert [(n.user_id, n.payload) for n in rows] == [
        (team["owner"], {"user_id": user.id, "name": "Bob"}),
    ]


@pytest.mark.asyncio
async def test_an_account_that_expires_at_the_door_is_told_too(db_session, team, monkeypatch):
    monkeypatch.setattr(
        admin_users_expiration, "set_emby_user_enabled", AsyncMock(return_value={"ok": True}),
    )
    user, profile = await _expired(db_session)

    assert await admin_users_expiration.expire_profile_if_due(db_session, profile, user) is True

    assert await _readers(db_session, NOTIF_ACCOUNT_EXPIRED) == [team["owner"]]


@pytest.mark.asyncio
async def test_an_account_closes_even_when_the_bell_breaks(db_session, team, monkeypatch):
    monkeypatch.setattr(
        admin_users_expiration, "set_emby_user_enabled", AsyncMock(return_value={"ok": True}),
    )
    user, profile = await _expired(db_session)
    _break_the_bell(monkeypatch)

    result = await admin_users_expiration.expire_due_users(db_session)

    assert (result["processed"], result["errors"]) == (1, [])
    await db_session.rollback()
    await db_session.refresh(profile)
    assert profile.account_active is False


def _duplicate(number: int, sources: int = 2) -> dict:
    return {
        "id": f"item-{number}", "group": f"tmdb_{number}", "title": f"Test Movie {number}",
        "sources": [{}] * sources,
    }


@pytest.mark.asyncio
async def test_the_duplicates_of_the_first_scan_are_not_news(db_session, team):
    assert await tell_new_duplicates(db_session, [_duplicate(1), _duplicate(2)]) == 0

    assert await told(db_session, NOTIF_DUPLICATE_FOUND) == []


@pytest.mark.asyncio
async def test_a_new_duplicate_is_told_once_over_the_scans(db_session, team):
    await tell_new_duplicates(db_session, [_duplicate(1)])

    assert await tell_new_duplicates(db_session, [_duplicate(1), _duplicate(2)]) == 1
    await db_session.rollback()
    # Same groups again, in another order, one with a third copy, and after a
    # scan the media server did not answer.
    for found in ([_duplicate(2), _duplicate(1)], None, [_duplicate(1, 3), _duplicate(2)]):
        assert await tell_new_duplicates(db_session, found) == 0

    rows = await told(db_session, NOTIF_DUPLICATE_FOUND)
    assert [(n.user_id, n.payload) for n in rows] == [
        (team["owner"], {"count": 1, "title": "Test Movie 2"}),
    ]


@pytest.mark.asyncio
async def test_the_first_duplicate_of_a_library_that_had_none_is_news(db_session, team):
    assert await tell_new_duplicates(db_session, []) == 0

    assert await tell_new_duplicates(db_session, [_duplicate(1)]) == 1


@pytest.mark.asyncio
async def test_several_new_duplicates_make_one_line(db_session, team):
    await tell_new_duplicates(db_session, [_duplicate(1)])

    await tell_new_duplicates(db_session, [_duplicate(n) for n in range(1, 5)])

    assert [n.payload for n in await told(db_session, NOTIF_DUPLICATE_FOUND)] == [
        {"count": 3, "title": ""},
    ]


@pytest.mark.asyncio
async def test_a_duplicate_that_came_back_is_news_an_ignored_one_never(db_session, team):
    await tell_new_duplicates(db_session, [_duplicate(1), _duplicate(2)])
    await tell_new_duplicates(db_session, [_duplicate(1)])
    db_session.add(IgnoredDoublon(doublon_key="item-3_2"))
    await db_session.commit()

    assert await tell_new_duplicates(db_session, [_duplicate(n) for n in (1, 2, 3)]) == 1


@pytest.mark.asyncio
async def test_the_scheduled_scan_tells_what_it_finds(db_session, team, monkeypatch):
    def film(item_id: str, tmdb: str) -> dict:
        return {
            "Id": item_id, "Name": f"Test Movie {tmdb}", "Type": "Movie",
            "ProviderIds": {"Tmdb": tmdb}, "MediaSources": [{"Path": f"/media/{item_id}.mkv"}],
        }

    films = [film("a", "1"), film("b", "1")]
    answer = {"status_code": 200, "json": lambda: {"Items": films}}

    class FakeClient:
        async def get(self, *_args, **_kwargs):
            return AsyncMock(**answer)

    monkeypatch.setattr(library, "_get_emby_config", AsyncMock(return_value=("http://emby.test", "key")))
    monkeypatch.setattr(library, "get_internal_client", lambda: FakeClient())

    assert await _handlers._handler_duplicates(db_session) == {"new": 0}
    films += [film("c", "2"), film("d", "2")]
    assert await _handlers._handler_duplicates(db_session) == {"new": 1}

    # A server that refuses, or answers before its library is there, changes nothing.
    for broken in ({"status_code": 503}, {"json": lambda: {"Items": []}}):
        with monkeypatch.context() as down:
            for field, value in broken.items():
                down.setitem(answer, field, value)
            assert await library.scan_duplicates(db_session) is None
            assert await _handlers._handler_duplicates(db_session) == {"new": 0}
    assert await _handlers._handler_duplicates(db_session) == {"new": 0}

    assert (await told(db_session, NOTIF_DUPLICATE_FOUND))[0].payload["title"] == "Test Movie 2"
