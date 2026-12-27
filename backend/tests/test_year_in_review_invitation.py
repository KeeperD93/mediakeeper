"""The card of the profile page: in December and January, until the member looked back to the end."""
import json

import pytest

from services.portal.year_in_review import _invitation
from services.settings import load_preferences, set_setting, upsert_user_preferences
from tests._adult_marks_helpers import sign_in
from tests._portal_profile_helpers import make_portal_user
from tests._year_in_review_helpers import in_paris, play, set_clock, utc

PROFILE = "/api/portal/catalog/profile-full"
SEEN = "/api/portal/year-in-review/seen"
DECEMBER = utc(2026, 12, 27, 12)
JANUARY = utc(2027, 1, 3, 12)


@pytest.fixture
async def alice(client, db_session) -> int:
    """Signed in, she watched in 2026; Bob in 2025 and 2027."""
    ids = [(await make_portal_user(db_session, username=name))[0].id for name in ("alice", "bob")]
    play(db_session, utc(2026, 3, 1))
    for year in (2025, 2027):
        play(db_session, utc(year, 1, 2), who="bob")
    await db_session.commit()
    sign_in(client, "alice")
    return ids[0]


@pytest.fixture
def at(monkeypatch):
    return lambda moment: set_clock(monkeypatch, _invitation, moment)


async def _invited(client) -> int | None:
    answer = await client.get(PROFILE)
    assert answer.status_code == 200, answer.text
    return answer.json()["year_in_review"]


async def _looks_back(client, year: int) -> None:
    answer = await client.post(SEEN, json={"year": year})
    assert (answer.status_code, answer.json()) == (200, {"success": True})


async def test_the_card_goes_once_they_looked_back_and_returns_for_the_whole_year(client, alice, at):
    at(DECEMBER)
    assert await _invited(client) == 2026
    await _looks_back(client, 2026)
    assert await _invited(client) is None

    at(JANUARY)
    assert await _invited(client) == 2026
    await _looks_back(client, 2026)
    assert await _invited(client) is None


@pytest.mark.parametrize("month", range(2, 12))
async def test_nobody_is_invited_the_rest_of_the_year(client, alice, at, month):
    at(utc(2026, month, 15))
    assert await _invited(client) is None


@pytest.mark.parametrize("moment, year", [
    (utc(2026, 11, 30, 22, 59), None), (utc(2026, 11, 30, 23), 2026),
    (utc(2027, 1, 31, 22, 59), 2026), (utc(2027, 1, 31, 23), None),
])
async def test_the_season_opens_and_closes_at_midnight_here(client, db_session, alice, at, moment, year):
    await in_paris(db_session)
    await db_session.commit()
    at(moment)
    assert await _invited(client) == year


async def test_looking_back_before_the_season_does_not_count(client, alice, at):
    at(utc(2026, 11, 20))
    await _looks_back(client, 2026)
    at(DECEMBER)
    assert await _invited(client) == 2026


async def test_another_year_leaves_the_card_where_it_is(client, alice, at):
    at(DECEMBER)
    await _looks_back(client, 2025)
    assert await _invited(client) == 2026


async def test_a_member_with_nothing_that_year_is_not_invited(client, alice, at):
    """Bob watched the year before and the one after: neither is the one the card would open."""
    sign_in(client, "bob")
    for moment in (DECEMBER, JANUARY):
        at(moment)
        assert await _invited(client) is None


async def test_a_play_the_admin_left_out_invites_nobody(client, db_session, alice, at):
    at(DECEMBER)
    await set_setting(db_session, "stats.exclusions", json.dumps([{"mode": "exact", "value": "Test Movie 1"}]))
    await db_session.commit()
    assert await _invited(client) is None


async def test_what_one_member_saw_is_not_what_another_did(client, db_session, alice, at):
    play(db_session, utc(2026, 5, 1), who="bob")
    await db_session.commit()
    at(DECEMBER)
    await _looks_back(client, 2026)
    sign_in(client, "bob")
    assert await _invited(client) == 2026


async def test_the_other_choices_of_the_account_are_kept(client, db_session, alice, at):
    await upsert_user_preferences(db_session, alice, preferences=json.dumps({"portal_daily_digest_compact": True}))
    at(DECEMBER)
    await _looks_back(client, 2026)
    db_session.expire_all()
    assert (await load_preferences(db_session, alice))["portal_daily_digest_compact"] is True


@pytest.mark.parametrize("kept", ["", "not json", "[1]", "null"])
async def test_preferences_that_cannot_be_read_do_not_close_the_page(client, db_session, alice, at, kept):
    await upsert_user_preferences(db_session, alice, preferences=kept)
    at(DECEMBER)
    assert await _invited(client) == 2026
    await _looks_back(client, 2026)
    assert await _invited(client) is None


@pytest.mark.parametrize("body", [{}, {"year": None}, {"year": "last"}, {"year": 1999}, {"year": 9999}, {"year": 2026, "user_id": 2}])
async def test_what_is_no_year_is_refused(client, alice, body):
    assert (await client.post(SEEN, json=body)).status_code == 422


async def test_a_visitor_is_told_to_sign_in(client, alice):
    client.cookies.clear()
    assert (await client.post(SEEN, json={"year": 2026})).status_code == 401
