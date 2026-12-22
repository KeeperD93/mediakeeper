"""Who may request an adult title: the admin setting first, then the member's own choice."""
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import update

from constants.adult_marks import MARK_PENDING, MARK_REJECTED
from models.portal.profile import UserProfile
from services.portal.admin_settings import update_portal_settings
from services.portal.requests_create import create_request
from services.tmdb import TmdbUnavailable
from tests._adult_marks_helpers import add_mark

pytestmark = pytest.mark.asyncio

CLEAN = {
    "adult": False, "title": "Test Movie", "original_title": "Test Movie",
    "overview": "A drama.", "genres": [18], "keyword_ids": frozenset(),
}
CAUGHT_BY_THE_NETS = {**CLEAN, "title": "Test Porn"}


@pytest.fixture
def signals(monkeypatch):
    lookup = AsyncMock(return_value=CLEAN)
    monkeypatch.setattr("services.tmdb.get_adult_signals", lookup)
    return lookup


@pytest.fixture
def ask(db_session, make_user):
    """Alice asks for title 1, with the admin setting and her own choice given."""
    async def _ask(*, allowed: bool, hides: bool, media_type: str = "movie", is_admin: bool = False) -> dict:
        user_id = (await make_user("alice", role="admin" if is_admin else "viewer")).id
        await db_session.execute(
            update(UserProfile).where(UserProfile.user_id == user_id).values(hide_adult=hides)
        )
        await update_portal_settings(db_session, {"portal.allow_adult_requests": allowed})
        return await create_request(
            db_session, user_id,
            {"tmdb_id": 1, "media_type": media_type, "title": "Test Movie"}, is_admin=is_admin,
        )
    return _ask


@pytest.mark.parametrize("by_hand", [True, False])
@pytest.mark.parametrize("allowed, hides, refusal", [
    (False, True, "adult_requests_disabled"),
    (False, False, "adult_requests_disabled"),
    (True, True, "adult_content_hidden"),
    (True, False, None),
])
async def test_the_setting_then_the_member_decide(db_session, signals, ask, by_hand, allowed, hides, refusal):
    """The same rule for a title confirmed by hand and for one the nets caught."""
    if by_hand:
        await add_mark(db_session, 1)
    else:
        signals.return_value = CAUGHT_BY_THE_NETS

    result = await ask(allowed=allowed, hides=hides)

    assert result.get("error") == refusal
    assert bool(result.get("success")) is (refusal is None)


@pytest.mark.parametrize("allowed", [True, False])
async def test_an_admin_is_never_refused(db_session, signals, ask, allowed):
    await add_mark(db_session, 1)

    assert (await ask(allowed=allowed, hides=True, is_admin=True))["success"] is True


@pytest.mark.parametrize("allowed", [True, False])
async def test_a_harmless_title_stays_open_to_everybody(signals, ask, allowed):
    assert (await ask(allowed=allowed, hides=True))["success"] is True


async def test_a_confirmed_film_leaves_the_series_with_the_same_number_requestable(db_session, signals, ask):
    await add_mark(db_session, 1, "movie")

    assert (await ask(allowed=False, hides=True, media_type="tv"))["success"] is True


@pytest.mark.parametrize("status", [MARK_PENDING, MARK_REJECTED])
async def test_a_report_alone_blocks_no_request(db_session, signals, ask, status):
    """Or any member could take a title away from the others."""
    await add_mark(db_session, 1, status=status)

    assert (await ask(allowed=False, hides=True))["success"] is True


async def test_a_confirmed_title_is_refused_without_asking_tmdb(db_session, signals, ask):
    signals.side_effect = TmdbUnavailable("tmdb_down")
    await add_mark(db_session, 1)

    assert await ask(allowed=False, hides=True) == {"error": "adult_requests_disabled"}
    signals.assert_not_awaited()


async def test_a_member_who_may_costs_no_tmdb_lookup(signals, ask):
    await ask(allowed=True, hides=False)

    signals.assert_not_awaited()


async def test_a_tmdb_outage_refuses_whoever_hides_adult_content(signals, ask):
    signals.side_effect = TmdbUnavailable("tmdb_down")

    assert await ask(allowed=True, hides=True) == {"error": "adult_check_unavailable"}
