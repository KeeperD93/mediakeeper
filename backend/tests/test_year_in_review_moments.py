"""When a year was watched: its days, the hours of its weeks, its months."""
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from models.playback_stats import PlaybackSession
from models.portal.profile import UserProfile
from models.user import User
from services.instance_time import INSTANCE_TIMEZONE_KEY
from services.portal.exclusions import get_exclusion_filters
from services.portal.personal_utils import _playback_user_filter
from services.portal.year_in_review import _figures, get_year_in_review
from services.settings import set_setting
from services.stats_aggregator._titles import title_rankings
from tests._portal_profile_helpers import make_portal_user
from tests._trophy_history_helpers import EXCLUDED, make_history
from tests._year_in_review_helpers import (
    HOUR,
    PARIS,
    episode,
    imported,
    in_paris,
    play,
    review_of,
    set_clock,
    utc,
)


@pytest.fixture
async def alice(db_session, monkeypatch) -> tuple[User, UserProfile]:
    set_clock(monkeypatch, _figures, utc(2026, 6, 15, 12))
    return await make_portal_user(db_session, username="alice")


def _filled(review: dict) -> dict[date, int]:
    first = date(review["year"], 1, 1)
    return {first + timedelta(days=n): minutes for n, minutes in enumerate(review["days"]) if minutes}


def _hours(review: dict) -> dict[tuple[int, int], int]:
    return {(day, hour): minutes for day, row in enumerate(review["hours"]) for hour, minutes in enumerate(row) if minutes}


async def test_each_day_holds_what_was_watched_on_it(db_session, alice):
    await in_paris(db_session)
    play(db_session, utc(2025, 3, 1, 21), seconds=3 * HOUR)  # ten in the evening in Paris: an hour of it is the day after
    play(db_session, utc(2025, 3, 2, 12), film=2, seconds=HOUR // 2)

    review = await review_of(db_session, alice, 2025)

    assert _filled(review) == {date(2025, 3, 1): 120, date(2025, 3, 2): 90}
    assert len(review["days"]) == 365


async def test_a_leap_year_has_one_more_day(db_session, alice):
    play(db_session, utc(2024, 2, 29, 12))

    review = await review_of(db_session, alice, 2024)

    assert (len(review["days"]), _filled(review)) == (366, {date(2024, 2, 29): 60})


async def test_what_runs_past_new_year_stays_on_the_last_day(db_session, alice):
    """Whole, as in the time of the year: the days and the months add up to it."""
    await in_paris(db_session)
    play(db_session, utc(2024, 12, 31, 22, 30), seconds=2 * HOUR)

    before = await review_of(db_session, alice, 2024)

    assert _filled(before) == {date(2024, 12, 31): 120}
    assert (before["months"][11]["minutes"], before["minutes"]) == (120, 120)


async def test_a_zone_off_by_half_an_hour_keeps_its_first_day(db_session, alice):
    """The hour the first play is counted in began the year before, there."""
    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, "Asia/Kolkata")
    play(db_session, utc(2024, 12, 31, 18, 40), seconds=600)  # ten past midnight

    assert _filled(await review_of(db_session, alice, 2025)) == {date(2025, 1, 1): 10}


async def test_the_hours_of_the_week_follow_the_clock_of_the_instance(db_session, alice):
    await in_paris(db_session)
    play(db_session, utc(2025, 7, 5, 20, 30), seconds=2 * HOUR)  # a Saturday, half past ten in summer
    play(db_session, utc(2025, 1, 4, 21, 0), film=2)  # a Saturday, ten in winter

    assert _hours(await review_of(db_session, alice, 2025)) == {(5, 22): 90, (5, 23): 60, (6, 0): 30}


async def test_an_import_does_not_say_at_what_time_it_was_watched(db_session, alice):
    play(db_session, utc(2025, 3, 3, 9))
    imported(db_session, utc(2025, 3, 4, 4), film=2)

    review = await review_of(db_session, alice, 2025)
    assert _hours(review) == {(0, 9): 60}
    assert _filled(review) == {date(2025, 3, 3): 60, date(2025, 3, 4): 60}

    imported(db_session, utc(2025, 3, 5, 4), film=3, seconds=60)  # most of the year, now
    assert (await review_of(db_session, alice, 2025))["hours"] == []


async def test_a_month_tells_its_time_its_titles_and_its_favourite(db_session, alice):
    for number in (1, 2):
        episode(db_session, utc(2025, 3, number), number=number)
    play(db_session, utc(2025, 3, 10), film=1, seconds=HOUR + 60)
    play(db_session, utc(2025, 3, 11), film=1, completed_at=None, seconds=120)
    play(db_session, utc(2025, 3, 20), film=1, seconds=60)  # the same film again is no second one
    play(db_session, utc(2025, 5, 11), film=2, completed_at=None)
    play(db_session, utc(2025, 6, 1), film=3, completed_at=None, seconds=0)  # opened, and nothing of it watched

    months = (await review_of(db_session, alice, 2025))["months"]

    told = {one["month"]: (one["minutes"], one["movies"], one["episodes"], one["title"] and one["title"]["title"]) for one in months}
    assert told == dict.fromkeys(range(1, 13), (0, 0, 0, None)) | {3: (184, 1, 2, "Test Show 1"), 5: (60, 0, 0, "Test Movie 2")}


@pytest.mark.parametrize("seed", [3, 4])
async def test_a_month_names_the_title_the_statistics_would_rank_first(db_session, monkeypatch, seed):
    """Two members on one account, a server installed again, titles left out, undated plays."""
    set_clock(monkeypatch, _figures, utc(2026, 6, 15, 12))
    await set_setting(db_session, "stats.exclusions", EXCLUDED)
    await in_paris(db_session)
    ids = await make_history(db_session, seed, plays=600, days=420)
    user = await db_session.get(User, ids["alice"])
    profile = await db_session.scalar(select(UserProfile).where(UserProfile.user_id == user.id))
    theirs, excluded = _playback_user_filter(user, profile), await get_exclusion_filters(db_session)

    review = await get_year_in_review(db_session, user, profile, 2024)

    assert abs(sum(one["minutes"] for one in review["months"]) - review["minutes"]) <= 12
    assert all(one["title"] for one in review["months"])
    for one in review["months"]:
        first, after = (
            datetime(2024 + month // 12, month % 12 + 1, 1, tzinfo=PARIS).astimezone(UTC) for month in (one["month"] - 1, one["month"])
        )
        ranked = await title_rankings(db_session, [
            theirs, *excluded, PlaybackSession.started_at >= first, PlaybackSession.started_at < after,
        ])
        firsts = [*ranked["top_movies"][:1], *ranked["top_series"][:1]]
        most = max(line["ticks"] for line in firsts)
        assert one["title"]["title"] in {line["name"] for line in firsts if line["ticks"] == most}
