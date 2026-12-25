"""The year of a member says what the profile page would, had they watched nothing else."""
from collections import Counter
from datetime import UTC, datetime

import pytest
from sqlalchemy import delete, or_, select

from constants.tmdb_media import TMDB_GENRE_HORROR as HORROR
from models.playback_stats import PlaybackSession
from models.portal.profile import UserProfile
from models.user import User
from services.instance_time import INSTANCE_TIMEZONE_KEY, get_instance_zone
from services.portal import personal_genres
from services.portal.exclusions import get_exclusion_filters
from services.portal.personal_utils import _playback_user_filter
from services.portal.profile_stats_playback import (
    compute_calendar_stats,
    compute_genre_stats,
    compute_longest_session,
    compute_totals,
)
from services.portal.trophy_rules import RULES, load_player
from services.portal.year_in_review import _figures, get_year_in_review
from services.settings import set_setting
from tests._portal_profile_helpers import make_portal_user
from tests._trophy_history_helpers import EXCLUDED, PLAYERS, make_history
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


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    """Sets the time, a day of June to begin with."""
    def at(moment: datetime) -> None:
        set_clock(monkeypatch, _figures, moment)

    at(utc(2026, 6, 15, 12))
    return at


@pytest.fixture
async def alice(db_session) -> tuple[User, UserProfile]:
    return await make_portal_user(db_session, username="alice")


def _past_the_cut(genres: list[dict]) -> tuple[list[int], dict[int, int]]:
    """How many titles each line holds, and the genres of the lines no other could have taken: which
    of two equal ones comes first, or is left out, is up to the database."""
    counts = [genre["count"] for genre in genres]
    return counts, {genre["id"]: genre["percentage"] for genre in genres if genre["count"] > min(counts, default=0)}


async def _profile_page(db, user: User, profile: UserProfile) -> dict:
    """The figures of the profile page and of its trophies, over all there is."""
    theirs, excluded, zone = _playback_user_filter(user, profile), await get_exclusion_filters(db), await get_instance_zone(db)
    player = await load_player(db, user.id, ["watch_movies"])
    episodes = {player.apart(one) for one in player.finished if one.item_type == "Episode"}
    plays, minutes = await compute_totals(db, theirs, excluded)
    return {
        "plays": plays,
        "minutes": minutes,
        "longest_session": await compute_longest_session(db, theirs, excluded),
        "busiest_month": (await compute_calendar_stats(db, theirs, excluded, zone))["record_month"],
        "genres": await compute_genre_stats(db, user, profile, theirs, excluded),
        "movies": RULES["watch_movies"].read(player).value,
        "episodes": len(episodes),
    }


@pytest.mark.parametrize("year", [2024, 2025])
@pytest.mark.parametrize("seed", [1, 2])
async def test_a_year_reads_as_the_profile_page_would_with_that_year_alone(db_session, seed, year):
    """Two members on one account, a server installed again, titles left out, undated plays."""
    await set_setting(db_session, "stats.exclusions", EXCLUDED)
    await in_paris(db_session)
    ids = await make_history(db_session, seed, plays=600, days=700)
    members = {
        name: ((await db_session.get(User, ids[name])), await db_session.scalar(
            select(UserProfile).where(UserProfile.user_id == ids[name])
        )) for name in PLAYERS
    }
    reviews = {name: await get_year_in_review(db_session, *member, year) for name, member in members.items()}
    start, end = (datetime(one, 1, 1, tzinfo=PARIS).astimezone(UTC) for one in (year, year + 1))

    await db_session.execute(delete(PlaybackSession).where(or_(
        PlaybackSession.started_at.is_(None), PlaybackSession.started_at < start, PlaybackSession.started_at >= end,
    )))

    for name, member in members.items():
        page = await _profile_page(db_session, *member)
        assert page["minutes"] and page["movies"] and page["episodes"] and page["genres"], name
        assert _past_the_cut(reviews[name]["genres"]) == _past_the_cut(page.pop("genres")), name
        assert reviews[name]["records"]["longest_session"] == page.pop("longest_session") > 0, name
        assert {figure: reviews[name][figure] for figure in page} == page, name


async def test_a_film_running_past_new_year_is_of_the_year_it_started_in(db_session, alice):
    """On the clock of the instance: half past eleven in Paris is still that year, though a play
    started an hour later is already the next one in Paris and not in UTC."""
    await in_paris(db_session)
    play(db_session, utc(2024, 12, 31, 22, 30), film=1, seconds=2 * HOUR)
    play(db_session, utc(2024, 12, 31, 23, 30), film=2)

    before, after = await review_of(db_session, alice, 2024), await review_of(db_session, alice, 2025)

    assert (before["minutes"], before["movies"], before["busiest_month"]["month"]) == (120, 1, "2024-12")
    assert (after["minutes"], after["movies"], after["busiest_month"]["month"]) == (60, 1, "2025-01")


async def test_a_clock_changed_along_the_way_counts_the_whole_year_again(db_session, alice):
    play(db_session, utc(2024, 12, 31, 23, 30))
    assert (await review_of(db_session, alice))["years"] == [2024]

    await in_paris(db_session)
    assert (await review_of(db_session, alice))["years"] == [2025]

    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, "America/New_York")
    assert (await review_of(db_session, alice))["years"] == [2024]


async def test_a_film_seen_again_counts_once_and_its_time_twice(db_session, alice):
    for month in (1, 5, 9):
        play(db_session, utc(2025, month, 3), film=1)
    play(db_session, utc(2025, 5, 4), film=2, seconds=2 * HOUR)

    review = await review_of(db_session, alice, 2025)

    assert (review["movies"], review["minutes"]) == (2, 300)
    assert [(film["title"], film["minutes"], film["seen"]) for film in review["top_movies"]] == [
        ("Test Movie 1", 180, 3), ("Test Movie 2", 120, 1),
    ]


async def test_an_imported_play_counts_its_time_and_a_film_once_its_length_is_known(db_session, alice):
    row = imported(db_session, utc(2025, 3, 1))
    undated = imported(db_session, utc(2025, 3, 2), film=2)
    imported(db_session, datetime(1, 1, 1, tzinfo=UTC), film=3)
    imported(db_session, utc(1970, 1, 1), film=4)
    await db_session.flush()
    undated.started_at = None  # of no year

    review = await review_of(db_session, alice)
    assert (review["years"], review["minutes"], review["movies"]) == ([2025], 60, 0)

    row.runtime_ticks = HOUR * 10_000_000
    assert (await review_of(db_session, alice))["movies"] == 1


async def test_an_episode_watched_and_imported_is_one_episode(db_session, alice):
    episode(db_session, utc(2025, 2, 1), number=1)
    episode(db_session, utc(2025, 2, 2), number=2)
    episode(db_session, utc(2025, 2, 3), number=2, session_key="js_1", item_id="show-1")

    assert (await review_of(db_session, alice))["episodes"] == 2


async def test_two_profiles_on_one_account_each_have_their_own_year(db_session):
    carol = await make_portal_user(db_session, username="carol", emby_user_id="emby-shared")
    dave = await make_portal_user(db_session, username="dave", emby_user_id="emby-shared")
    play(db_session, utc(2025, 1, 5), who="carol", user_id="emby-shared")
    play(db_session, utc(2024, 1, 5), who="dave", user_id="emby-shared", seconds=2 * HOUR)

    assert [(r["years"], r["minutes"]) for r in (await review_of(db_session, carol), await review_of(db_session, dave))] == [
        ([2025], 60), ([2024], 120),
    ]


async def test_an_administrator_without_an_account_there_has_no_year(db_session, alice):
    admin = await make_portal_user(db_session, username="admin", role="admin", emby_user_id=None)
    play(db_session, utc(2025, 1, 5))

    assert await review_of(db_session, admin) == {"years": [], "year": None}
    assert await review_of(db_session, admin, 2025) is None


async def test_plays_erased_take_their_year_with_them(db_session, alice):
    play(db_session, utc(2025, 1, 5))
    assert (await review_of(db_session, alice, 2025))["years"] == [2025]

    await db_session.execute(delete(PlaybackSession))
    assert await review_of(db_session, alice, 2025) is None
    assert await review_of(db_session, alice) == {"years": [], "year": None}


async def test_less_than_a_minute_makes_no_year(db_session, alice):
    play(db_session, utc(2024, 1, 5), seconds=59)
    play(db_session, utc(2025, 1, 5), seconds=60)
    play(db_session, utc(2023, 1, 5), item_type="Audio", exclusive_seconds=0)

    assert (await review_of(db_session, alice))["years"] == [2025]


async def test_titles_the_admin_left_out_make_no_year(db_session, alice):
    await set_setting(db_session, "stats.exclusions", EXCLUDED)
    play(db_session, utc(2024, 1, 5), item_name="Test Intro")
    play(db_session, utc(2025, 1, 5))
    play(db_session, utc(2025, 1, 6), film=2, item_name="A jingle", seconds=9 * HOUR)

    review = await review_of(db_session, alice)

    assert (review["years"], review["minutes"], review["movies"]) == ([2025], 60, 1)
    assert [film["title"] for film in review["top_movies"]] == ["Test Movie 1"]


async def test_the_year_under_way_is_said_to_be(db_session, alice):
    play(db_session, utc(2025, 5, 1))
    play(db_session, utc(2026, 5, 1))
    play(db_session, utc(2027, 5, 1))  # a server whose clock was once ahead

    review = await review_of(db_session, alice)

    assert (review["years"], review["year"], review["in_progress"]) == ([2026, 2025], 2026, True)
    assert (await review_of(db_session, alice, 2025))["in_progress"] is False
    assert await review_of(db_session, alice, 2027) is None


@pytest.mark.parametrize(("moment", "opened"), [
    (utc(2025, 12, 31, 22, 59), 2025),
    (utc(2025, 12, 31, 23, 0), 2025),  # midnight in Paris: nothing watched in the new year yet
    (utc(2026, 1, 20), 2025),
    (utc(2026, 1, 31, 23, 0), 2026),
])
async def test_january_opens_on_the_year_just_ended(db_session, alice, clock, moment, opened):
    await in_paris(db_session)
    play(db_session, utc(2025, 5, 1))
    if moment > utc(2026, 1, 1):
        play(db_session, utc(2026, 1, 1, 12))
    clock(moment)

    review = await review_of(db_session, alice)

    assert review["year"] == opened
    assert review["in_progress"] is (moment < utc(2025, 12, 31, 23) or opened == 2026)


async def test_january_opens_on_the_year_under_way_for_whoever_has_no_other(db_session, alice, clock):
    clock(utc(2026, 1, 20))
    play(db_session, utc(2026, 1, 5))

    review = await review_of(db_session, alice)

    assert (review["year"], review["in_progress"]) == (2026, True)


async def test_a_year_nobody_knows_the_genres_of_says_none(db_session, alice, monkeypatch):
    """The profile page then asks TMDB about the latest plays: those of any year."""
    async def of_the_latest_plays(*_args):
        return Counter({HORROR: 3}), Counter()

    monkeypatch.setattr(personal_genres, "_fetch_genres_per_play", of_the_latest_plays)
    play(db_session, utc(2024, 5, 1))
    await db_session.commit()
    assert [genre["id"] for genre in (await _profile_page(db_session, *alice))["genres"]] == [HORROR]

    assert (await review_of(db_session, alice, 2024))["genres"] == []

    play(db_session, utc(2025, 5, 1), film=2, genres="Comedy")
    assert (await review_of(db_session, alice, 2025))["genres"] == [{"id": 35, "percentage": 100, "count": 1}]
    assert (await review_of(db_session, alice, 2024))["genres"] == []
