"""The rival of a year: who it is, whom it never is, and what is said of them."""
import json
from datetime import datetime, timedelta

import pytest

from models.portal.achievement import UserAchievement
from models.portal.profile import UserProfile
from models.portal.xp_ledger import XpLedger
from models.user import User
from services.portal.achievements import seed_achievements
from services.portal.year_in_review import _figures, _rival, get_rival
from tests._adult_marks_helpers import sign_in
from tests._portal_profile_helpers import make_portal_user
from tests._year_in_review_helpers import (
    in_paris,
    play,
    review_of,
    set_clock,
    utc,
)

URL = "/api/portal/year-in-review/rival"


@pytest.fixture
async def members(db_session, monkeypatch) -> dict[str, tuple[User, UserProfile]]:
    """Alice, who watched in 2025, and the others."""
    for module in (_figures, _rival):
        set_clock(monkeypatch, module, utc(2026, 6, 15, 12))
    await in_paris(db_session)
    members = {name: await make_portal_user(db_session, username=name) for name in ("alice", "bob", "carol", "dave")}
    play(db_session, utc(2025, 1, 2))
    return members


def _month(db, month: int, year: int = 2025, **xp: int) -> None:
    """What each earned that month, of the activity the ranking adds up."""
    for member_id, earned in xp.items():
        db.add(XpLedger(
            user_id=int(member_id[1:]), action="watch_movie", reference=f"{year}-{month}", xp=earned, created_at=utc(year, month, 9),
        ))


def _xp(members, **by_name: int) -> dict[str, int]:
    return {f"u{members[name][0].id}": xp for name, xp in by_name.items()}


async def _name_of_the_rival(db, members, year: int = 2025) -> str | None:
    await db.commit()
    rival = await get_rival(db, *members["alice"], year)
    # The page only offers to reveal somebody when there is somebody.
    assert (await review_of(db, members["alice"], year))["has_rival"] is (rival is not None)
    return rival and rival["display_name"]


async def test_the_rival_is_whoever_ended_one_place_away_the_most(db_session, members):
    """Bob is next to Alice twice out of four, Carol three times; Dave always leads, two places above."""
    _month(db_session, 1, **_xp(members, dave=90, bob=50, alice=40, carol=30))
    _month(db_session, 2, **_xp(members, dave=90, carol=50, alice=40, bob=5))
    _month(db_session, 3, **_xp(members, dave=90, bob=50, carol=40, alice=30))
    _month(db_session, 4, **_xp(members, dave=90, bob=50, carol=45, alice=30))

    assert await _name_of_the_rival(db_session, members) == "carol"


async def test_three_months_together_make_a_rival_and_two_do_not(db_session, members):
    for month in (1, 2):
        _month(db_session, month, **_xp(members, alice=40, bob=30))
    assert await _name_of_the_rival(db_session, members) is None

    _month(db_session, 3, **_xp(members, alice=40, bob=30))
    assert await _name_of_the_rival(db_session, members) == "bob"


async def test_months_far_apart_make_no_rival(db_session, members):
    for month in (1, 2, 3):
        _month(db_session, month, **_xp(members, dave=90, bob=50, alice=10))
        _month(db_session, month + 3, **_xp(members, dave=90))

    assert await _name_of_the_rival(db_session, members) == "bob"
    (await db_session.get(UserProfile, members["bob"][1].id)).is_public = False
    # With Bob out of the ranking, Dave is right above.
    assert await _name_of_the_rival(db_session, members) == "dave"
    assert (await get_rival(db_session, *members["alice"], 2025))["months_together"] == 3


async def test_only_whoever_ended_a_place_away_is_a_rival(db_session, members):
    """Bob, an administrator, is ranked and is nobody's rival: Dave, beyond him, does not take his place."""
    members["bob"][1].role = "admin"
    for month in (1, 2, 3):
        _month(db_session, month, **_xp(members, dave=90, bob=50, alice=10))

    assert await _name_of_the_rival(db_session, members) is None


async def test_the_month_under_way_and_the_other_years_do_not_count(db_session, members):
    play(db_session, utc(2026, 1, 2))
    for month in (4, 5, 6):  # June is not over
        _month(db_session, month, 2026, **_xp(members, alice=40, bob=30))
    _month(db_session, 12, **_xp(members, alice=40, bob=30))

    assert await _name_of_the_rival(db_session, members, 2026) is None
    assert await _name_of_the_rival(db_session, members, 2025) is None


async def test_the_first_place_then_the_gap_settle_a_tie(db_session, members):
    """Bob and Dave, three months each at one place: Bob for the first one."""
    for month in (1, 2, 3):
        _month(db_session, month, **_xp(members, alice=50, bob=40, carol=30))
    for month in (4, 5, 6):
        _month(db_session, month, **_xp(members, bob=90, carol=80, dave=41, alice=40))
    assert await _name_of_the_rival(db_session, members) == "bob"

    for month in (7, 8, 9):  # Carol as well, never for the first place
        _month(db_session, month, **_xp(members, dave=90, bob=80, carol=60, alice=40))
    assert await _name_of_the_rival(db_session, members) == "bob"

    (await db_session.get(UserProfile, members["bob"][1].id)).role = "admin"
    # Three months each again, never for the first place: Dave by 1 XP a month, Carol by 20.
    assert await _name_of_the_rival(db_session, members) == "dave"


async def test_two_members_level_are_not_even_a_place_apart(db_session, members):
    for month in (1, 2, 3):
        _month(db_session, month, **_xp(members, alice=40, bob=40, carol=30))
    await db_session.commit()

    rival = await get_rival(db_session, *members["alice"], 2025)

    # Neither was ever ahead of the other.
    assert (rival["display_name"], rival["months_apart"], rival["duel"]["months_ahead"]) == ("bob", 3, [0, 0])


@pytest.mark.parametrize(("kind", "seen"), [
    ({}, True),
    ({"role": "moderator"}, True),
    ({"is_public": False}, False),
    ({"account_active": False}, False),
    ({"deleted_at": utc(2026, 5, 1)}, False),
    ({"role": "admin"}, False),
    ({"emby_user_id": None}, False),
    ({"is_active": False}, False),
])
async def test_only_a_member_whose_profile_can_be_opened_is_a_rival(db_session, members, kind, seen):
    """Whoever cannot be leaves the place to the next one, here Carol."""
    user, profile = members["bob"]
    for month in range(1, 5):
        _month(db_session, month, **_xp(members, alice=40, bob=30, carol=20))
        _month(db_session, month + 4, **_xp(members, alice=40, carol=20))
    for field, value in kind.items():
        setattr(user if hasattr(user, field) else profile, field, value)

    assert await _name_of_the_rival(db_session, members) == ("bob" if seen else "carol")


async def test_a_private_member_has_no_rival(db_session, members):
    for month in (1, 2, 3):
        _month(db_session, month, **_xp(members, alice=40, bob=30))
    (await db_session.get(UserProfile, members["alice"][1].id)).is_public = False

    assert await _name_of_the_rival(db_session, members) is None


async def _win(db, member, trophy: str, at: datetime) -> None:
    db.add(UserAchievement(user_id=member[0].id, achievement_id=trophy, progress=1, unlocked=True, unlocked_at=at))


async def test_the_rival_says_nothing_their_profile_does_not(client, db_session, members):
    await seed_achievements(db_session)
    alice, bob = members["alice"], members["bob"]
    for month, bobs in ((1, 30), (2, 50), (3, 30), (4, 30)):
        _month(db_session, month, **_xp(members, alice=40, bob=bobs))
    _month(db_session, 5, **_xp(members, alice=40, carol=60, dave=50, bob=10))
    await _win(db_session, alice, "movie_buff_1", utc(2025, 2, 1))
    for trophy, at in (("movie_buff_1", utc(2025, 2, 1)), ("movie_buff_2", utc(2025, 3, 1)), ("movie_buff_3", utc(2026, 3, 1))):
        await _win(db_session, bob, trophy, at)
    profile = await db_session.get(UserProfile, bob[1].id)
    profile.level, profile.avatar_effect, profile.bio = 21, "ranking", "Test bio"
    # Watched by Bob: his public profile tells nobody.
    play(db_session, utc(2025, 1, 2), who="bob", seconds=40 * 3600)
    await db_session.commit()
    sign_in(client, "alice")

    answer = await client.get(URL, params={"year": 2025})

    assert answer.status_code == 200, answer.text
    assert answer.json() == {
        "user_id": bob[0].id, "display_name": "bob", "avatar_url": None, "avatar_effect": "ranking", "tier": answer.json()["tier"],
        "months_together": 5, "months_apart": 5,
        "duel": {"months_ahead": [4, 1], "trophies": [1, 2], "level": [1, 21]},
    }
    profile_page = (await client.get(f"/api/portal/profiles/by-user-id/{bob[0].id}/public")).json()
    assert {key: profile_page[key] for key in ("user_id", "display_name", "avatar_url", "avatar_effect", "tier", "level")} == {
        key: answer.json().get(key, 21) for key in ("user_id", "display_name", "avatar_url", "avatar_effect", "tier", "level")
    }


async def test_a_rival_who_owes_a_name_keeps_their_sign_in_name_hidden(db_session, members):
    for month in (1, 2, 3):
        _month(db_session, month, **_xp(members, alice=40, bob=30))
    (await db_session.get(UserProfile, members["bob"][1].id)).display_name_must_set = True
    await db_session.commit()

    assert "bob" not in json.dumps(await get_rival(db_session, *members["alice"], 2025)).lower()


async def test_the_route_says_the_same_whatever_the_reason(client, db_session, members):
    await db_session.commit()
    sign_in(client, "alice")

    for year in (2025, 2024, 9998):  # nobody, a year of nothing, a year to come
        answer = await client.get(URL, params={"year": year})
        assert (answer.status_code, answer.json()) == (404, {"detail": "rival_not_found"})
    assert (await client.get(URL)).status_code == 422
    assert (await client.get(URL, params={"year": 1999})).status_code == 422
    client.cookies.clear()
    assert (await client.get(URL, params={"year": 2025})).status_code == 401


async def test_nothing_in_the_request_asks_for_the_rival_of_somebody_else(client, db_session, members):
    for month in (1, 2, 3):
        _month(db_session, month, **_xp(members, bob=40, carol=30, alice=5))
    play(db_session, utc(2025, 1, 2) + timedelta(days=1), who="dave")
    await db_session.commit()
    sign_in(client, "dave")

    for name in ("user_id", "user", "member", "id"):
        answer = await client.get(URL, params={"year": 2025, name: members["bob"][0].id})
        assert answer.status_code == 404
