"""What a member won in a year, and the titles they gave it to."""
from datetime import datetime

import pytest

from models.portal.achievement import UserAchievement
from models.portal.removed_title import RemovedTitle
from models.portal.xp_ledger import XpLedger
from services.portal import media_title_localize
from services.portal._leaderboard_helpers import trophies_by_user_since
from services.portal.achievements import seed_achievements
from services.portal.xp import level_from_xp, xp_for_level
from services.portal.year_in_review import _figures
from services.settings import set_setting
from tests._portal_profile_helpers import make_portal_user
from tests._year_in_review_helpers import (
    HOUR,
    episode,
    in_index,
    in_paris,
    play,
    review_of,
    set_clock,
    utc,
)


@pytest.fixture
async def alice(db_session, monkeypatch):
    set_clock(monkeypatch, _figures, utc(2026, 6, 15, 12))
    member = await make_portal_user(db_session, username="alice")
    play(db_session, utc(2024, 5, 1))
    play(db_session, utc(2025, 5, 1))
    return member


async def _win(db, member, trophy: str, at: datetime | None, *, unlocked: bool = True) -> None:
    db.add(UserAchievement(user_id=member[0].id, achievement_id=trophy, progress=1, unlocked=unlocked, unlocked_at=at))


async def _earn(db, member, *gains: tuple[datetime, int], unexplained: int = 0) -> None:
    user, profile = member
    for number, (at, xp) in enumerate(gains):
        db.add(XpLedger(user_id=user.id, action="watch_movie", reference=f"film-{number}", xp=xp, created_at=at))
    profile.xp = sum(xp for _, xp in gains) + unexplained
    profile.level = level_from_xp(profile.xp)


async def test_the_trophies_of_a_year_are_those_won_on_its_days(db_session, alice):
    await in_paris(db_session)
    await seed_achievements(db_session)
    bob = await make_portal_user(db_session, username="bob")
    await _win(db_session, alice, "movie_buff_1", utc(2024, 12, 31, 22, 59))
    await _win(db_session, alice, "movie_buff_2", utc(2024, 12, 31, 23, 0))  # midnight in Paris
    await _win(db_session, alice, "movie_buff_5", utc(2025, 8, 1))
    await _win(db_session, alice, "serial_fan_1", None)
    await _win(db_session, alice, "serial_fan_2", utc(2025, 8, 1), unlocked=False)
    await _win(db_session, bob, "movie_buff_3", utc(2025, 8, 1))

    before, after = await review_of(db_session, alice, 2024), await review_of(db_session, alice, 2025)

    assert before["trophies"]["count"] == 1
    assert [trophy["id"] for trophy in after["trophies"]["hardest"]] == ["movie_buff_5", "movie_buff_2"]
    assert after["trophies"]["hardest"][0] == {
        "id": "movie_buff_5", "name_key": "portal.achievements.movieBuff", "icon": "Film", "rarity": "legendary",
    }
    # As many as the ranking counts, the undated one of no year.
    ever = await trophies_by_user_since(db_session, [alice[0].id], None)
    assert before["trophies"]["count"] + after["trophies"]["count"] == ever[alice[0].id] - 1


async def test_the_hardest_trophies_are_named_each_by_its_last_tier(db_session, alice):
    await seed_achievements(db_session)
    trophies = [f"flight_time_{tier}" for tier in range(1, 7)] + [
        "movie_buff_1", "movie_buff_2", "serial_fan_1", "marathoner_1", "chatty_1", "collector_1", "competitor_1",
    ]
    for day, trophy in enumerate(trophies, start=1):
        await _win(db_session, alice, trophy, utc(2025, 3, day))

    won = (await review_of(db_session, alice, 2025))["trophies"]

    assert won["count"] == len(trophies)
    assert [trophy["id"] for trophy in won["hardest"]] == [
        "flight_time_6", "movie_buff_2", "serial_fan_1", "marathoner_1", "chatty_1", "collector_1",
    ]


async def test_the_levels_of_a_year_are_those_its_xp_reached(db_session, alice):
    await _earn(
        db_session, alice,
        (utc(2024, 3, 1), xp_for_level(3)),
        (utc(2025, 1, 1), xp_for_level(5) - xp_for_level(3)),
        (utc(2025, 12, 31, 23, 59), xp_for_level(6) - xp_for_level(5)),
        (utc(2026, 1, 1), xp_for_level(8) - xp_for_level(6)),
    )

    assert [(await review_of(db_session, alice, year))["levels"] for year in (2024, 2025)] == [
        {"gained": 2, "reached": 3}, {"gained": 3, "reached": 6},
    ]


async def test_levels_nothing_dates_are_not_guessed(db_session, alice):
    """XP older than its journal, or gone from it: a level is then of no certain year."""
    await _earn(db_session, alice, (utc(2025, 3, 1), xp_for_level(3)), unexplained=xp_for_level(4))

    assert (await review_of(db_session, alice, 2025))["levels"] is None


async def test_a_member_still_at_the_first_level_gained_none(db_session, alice):
    assert (await review_of(db_session, alice, 2025))["levels"] == {"gained": 0, "reached": 1}


async def test_the_best_place_is_told_with_the_first_month_it_was_held(db_session, alice):
    bob = await make_portal_user(db_session, username="bob")
    await _earn(db_session, alice, *((utc(2025, month, 9), xp) for month, xp in ((1, 10), (2, 90), (3, 90), (4, 50))))
    await _earn(db_session, bob, *((utc(2025, month, 9), 40) for month in (1, 2, 3)))  # nobody in April: no contest

    assert (await review_of(db_session, alice, 2025))["best_rank"] == {"rank": 1, "month": "2025-02"}
    assert (await review_of(db_session, alice, 2024))["best_rank"] is None


async def test_the_favourites_are_what_most_time_went_to(db_session, alice):
    for number in range(1, 8):
        play(db_session, utc(2025, number, 2), film=number + 10, seconds=HOUR + number)
        episode(db_session, utc(2025, number, 3), show=1, number=number)
    episode(db_session, utc(2025, 8, 3), show=1, number=1)  # the first one again: no eighth episode
    episode(db_session, utc(2025, 9, 3), show=2, seconds=HOUR // 2)
    episode(db_session, utc(2024, 9, 3), show=2, seconds=30 * HOUR)

    review = await review_of(db_session, alice, 2025)

    assert [film["title"] for film in review["top_movies"]] == [f"Test Movie {number + 10}" for number in (7, 6, 5, 4, 3)]
    assert [(series["title"], series["minutes"], series["seen"]) for series in review["top_series"]] == [
        ("Test Show 1", 480, 7), ("Test Show 2", 30, 1),
    ]


async def test_a_favourite_has_the_page_and_the_poster_of_the_title_played(db_session, alice):
    play(db_session, utc(2025, 1, 2), film=2, seconds=3 * HOUR)
    play(db_session, utc(2025, 1, 3), film=3, seconds=2 * HOUR)
    episode(db_session, utc(2025, 1, 4), show=1)
    in_index(db_session, "film-1", 101, "Test Movie 1")
    in_index(db_session, "film-2", 102, "Another Movie")  # the server was installed again: its id went to it
    in_index(db_session, "show-1", 201, "Test Show 1")
    db_session.add(RemovedTitle(emby_item_id="film-3", tmdb_id=103, media_type="movie", title="Test Movie 3", removed_at=utc(2025, 6, 1)))

    review = await review_of(db_session, alice, 2025)

    assert [(film["title"], film["tmdb_id"], film["poster_url"]) for film in review["top_movies"]] == [
        ("Test Movie 2", None, None),
        ("Test Movie 3", 103, None),
        ("Test Movie 1", 101, "/api/emby/image/film-1?type=Primary"),
    ]
    assert [(series["tmdb_id"], series["poster_url"]) for series in review["top_series"]] == [
        (201, "/api/emby/image/show-1?type=Primary"),
    ]


async def test_a_favourite_is_named_in_the_language_of_the_reader_without_holding_a_connection(
    db_session, alice, monkeypatch,
):
    held = []

    async def named(kind, tmdb_id, db, locale):
        held.append(db.in_transaction())
        return {"title": f"{kind} {tmdb_id} [{locale}]"} if tmdb_id != 201 else {"error": "tmdb_unreachable"}

    monkeypatch.setattr(media_title_localize, "get_media_detail", named)
    monkeypatch.setattr(media_title_localize, "_title_cache", {})
    await set_setting(db_session, "tmdb.api_key", "test-key")
    episode(db_session, utc(2025, 1, 4), show=1)
    in_index(db_session, "film-1", 101, "Test Movie 1")
    in_index(db_session, "show-1", 201, "Test Show 1")

    review = await review_of(db_session, alice, 2025, lang="en")

    assert [film["title"] for film in review["top_movies"]] == ["movie 101 [en]"]
    assert [series["title"] for series in review["top_series"]] == ["Test Show 1"]  # TMDB did not say
    assert held == [False, False]
