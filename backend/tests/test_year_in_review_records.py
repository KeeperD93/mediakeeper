"""What stands out in a year. What nobody can tell for certain is left out, never guessed."""
import json
from datetime import datetime, timedelta

import pytest
from sqlalchemy import delete

from models.playback_stats import PlaybackSession
from models.portal.achievement import UserAchievement
from models.portal.event import MKEvent, MKEventInvitation
from models.portal.finished_series import FinishedSeries
from models.portal.request import MediaRequest
from services.portal.achievements import seed_achievements
from services.portal.streak_pauses import STREAK_PAUSES_KEY
from services.portal.year_in_review import _figures
from services.settings import set_setting
from tests._portal_profile_helpers import make_portal_user
from tests._year_in_review_helpers import (
    HOUR,
    episode,
    imported,
    in_paris,
    play,
    review_of,
    set_clock,
    utc,
)


@pytest.fixture
async def alice(db_session, monkeypatch):
    set_clock(monkeypatch, _figures, utc(2026, 6, 15, 12))
    return await make_portal_user(db_session, username="alice")


async def _record(db, member, name: str, year: int = 2025):
    return (await review_of(db, member, year))["records"][name]


async def test_a_member_of_one_film_has_no_record_but_the_first(db_session, alice):
    play(db_session, utc(2025, 3, 1, 20))

    records = (await review_of(db_session, alice, 2025))["records"]

    assert records.pop("first_title")["title"]["title"] == "Test Movie 1"
    assert records == {
        "longest_session": 60, "streak": None, "series_finished": 0, "year_before": None,
        "rewatched": None, "requests_served": 0, "evenings_held": 0,
    }


async def test_the_longest_sitting_is_watched_and_never_twice_at_once(db_session, alice):
    """Music goes on for hours, and a tablet plays while the film is on: neither makes the evening longer. A clip
    opened on the way does not cut it either."""
    for n in range(9):
        play(db_session, utc(2025, 4, 6, 9 + n), film=50 + n, item_type="Audio", exclusive_seconds=0)
    play(db_session, utc(2025, 3, 1, 18), film=1, seconds=3 * HOUR)
    episode(db_session, utc(2025, 3, 1, 18, 10), number=1, seconds=300, exclusive_seconds=0)
    episode(db_session, utc(2025, 3, 1, 19), number=2, exclusive_seconds=0)
    play(db_session, utc(2025, 3, 1, 21, 5), film=2, seconds=2 * HOUR)

    assert await _record(db_session, alice, "longest_session") == 5 * 60


async def test_the_longest_run_of_days_skips_the_days_the_server_was_down(db_session, alice):
    await in_paris(db_session)
    await set_setting(db_session, STREAK_PAUSES_KEY, json.dumps([{"start": "2025-04-03", "end": "2025-04-04"}]))
    for day in (1, 2, 5, 6):
        play(db_session, utc(2025, 4, day, 12), film=day)
    for day in (1, 2, 3):
        play(db_session, utc(2025, 6, day, 12), film=day)
    play(db_session, utc(2025, 6, 4, 12), film=4, seconds=299)  # under five minutes: no day

    assert await _record(db_session, alice, "streak") == {"days": 4, "from": "2025-04-01", "to": "2025-04-06"}


async def test_a_run_of_days_is_told_as_far_as_the_year_goes(db_session, alice):
    for n in range(6):
        play(db_session, utc(2024, 12, 29, 20) + timedelta(days=n), film=n)
    play(db_session, utc(2024, 12, 31, 23, 30), film=9)  # half of it is of the new year

    assert await _record(db_session, alice, "streak", 2024) == {"days": 3, "from": "2024-12-29", "to": "2024-12-31"}
    assert await _record(db_session, alice, "streak", 2025) == {"days": 3, "from": "2025-01-01", "to": "2025-01-03"}


def _keep(db, member, name: str, *plays: PlaybackSession, season: int = 0) -> None:
    db.add(FinishedSeries(
        user_id=member[0].id, series_key=name, season_number=season, series_name=name, plays=[one.session_key for one in plays],
    ))


async def test_a_series_is_finished_in_the_year_of_its_last_episode(db_session, alice):
    await seed_achievements(db_session)
    bob = await make_portal_user(db_session, username="bob")
    play(db_session, utc(2026, 1, 1))
    early = [episode(db_session, utc(2024, 5, n), show=1, number=n) for n in (1, 2)]
    late = [episode(db_session, utc(2025, 5, n), show=1, number=n) for n in (3, 4)]
    after = episode(db_session, utc(2026, 2, 1), show=2, number=9)
    _keep(db_session, alice, "test show 1", *early, *late)
    _keep(db_session, alice, "test show 2", late[0], after)
    _keep(db_session, alice, "test show 3", *early)
    _keep(db_session, alice, "test show 4", *late, season=1)
    _keep(db_session, bob, "test show 5", *late)

    assert [await _record(db_session, alice, "series_finished", year) for year in (2024, 2025, 2026)] == [1, 1, 1]

    # An episode erased since: the series is watched whole no more.
    await db_session.execute(delete(PlaybackSession).where(PlaybackSession.session_key == early[0].session_key))
    assert [await _record(db_session, alice, "series_finished", year) for year in (2024, 2025, 2026)] == [0, 0, 1]


async def test_the_series_finished_are_not_told_once_nobody_keeps_them(db_session, alice):
    """The last tier of the trophy is held: what is finished after it is written nowhere."""
    await seed_achievements(db_session)
    _keep(db_session, alice, "test show 1", episode(db_session, utc(2024, 5, 1)))
    play(db_session, utc(2025, 5, 1))
    db_session.add(UserAchievement(
        user_id=alice[0].id, achievement_id="completionist_4", progress=50, unlocked=True, unlocked_at=utc(2025, 2, 1),
    ))

    assert [await _record(db_session, alice, "series_finished", year) for year in (2024, 2025)] == [1, None]


async def test_a_year_is_compared_with_the_one_before_when_it_says_enough(db_session, alice):
    play(db_session, utc(2023, 5, 1), seconds=10 * HOUR - 60)
    play(db_session, utc(2024, 5, 1), seconds=10 * HOUR)
    play(db_session, utc(2025, 5, 1))

    assert await _record(db_session, alice, "year_before", 2023) is None  # the first one
    assert await _record(db_session, alice, "year_before", 2024) is None
    assert await _record(db_session, alice, "year_before", 2025) == {"year": 2024, "minutes": 600}


async def test_a_year_under_way_is_compared_with_none(db_session, alice):
    play(db_session, utc(2025, 5, 1), seconds=20 * HOUR)
    play(db_session, utc(2026, 5, 1))

    assert await _record(db_session, alice, "year_before", 2026) is None


async def test_the_film_seen_again_is_the_one_finished_the_most_times(db_session, alice):
    for month in (1, 2, 3):
        play(db_session, utc(2025, month, 1), film=1)
        play(db_session, utc(2025, month, 2), film=2, **({"completed_at": None} if month == 3 else {}))
        episode(db_session, utc(2025, month, 3), number=1)
        episode(db_session, utc(2025, month, 4), number=1)
    play(db_session, utc(2024, 1, 1), film=2)

    told = await _record(db_session, alice, "rewatched")

    assert (told["title"]["title"], told["times"]) == ("Test Movie 1", 3)
    assert await _record(db_session, alice, "rewatched", 2024) is None


async def test_the_first_title_is_the_first_one_watched_a_minute(db_session, alice):
    await in_paris(db_session)
    play(db_session, utc(2025, 1, 1, 10), film=1, seconds=59)
    play(db_session, utc(2025, 1, 2, 23, 30), film=2, completed_at=None, seconds=60)
    imported(db_session, utc(2025, 2, 1), film=3)

    told = await _record(db_session, alice, "first_title")

    assert (told["title"]["title"], told["day"]) == ("Test Movie 2", "2025-01-03")


async def test_the_requests_served_are_those_that_came_in_the_year(db_session, alice):
    bob = await make_portal_user(db_session, username="bob")
    play(db_session, utc(2025, 1, 1))
    for owner, status, at in (
        (alice, "available", utc(2025, 3, 1)), (alice, "available", utc(2025, 12, 31, 23, 59)),
        (alice, "available", utc(2026, 1, 1)), (alice, "available", None), (alice, "approved", utc(2025, 3, 1)),
        (bob, "available", utc(2025, 3, 1)),
    ):
        db_session.add(MediaRequest(
            user_id=owner[0].id, tmdb_id=1, media_type="movie", title="Test Movie", status=status,
            available_at=at, created_at=utc(2024, 12, 1),
        ))

    assert await _record(db_session, alice, "requests_served") == 2


async def _evening(db, host, at: datetime, guest=None, *, status: str = "scheduled") -> None:
    event = MKEvent(creator_user_id=host[0].id, title="Test evening", tmdb_ids=[], scheduled_at=at, status=status)
    db.add(event)
    await db.flush()
    if guest:
        db.add(MKEventInvitation(event_id=event.id, user_id=guest[0].id, status="accepted", seat_index=1))


async def test_the_evenings_held_are_those_somebody_came_to(db_session, alice):
    bob = await make_portal_user(db_session, username="bob")
    play(db_session, utc(2025, 1, 1))
    play(db_session, utc(2026, 1, 1))
    await _evening(db_session, alice, utc(2025, 3, 1), bob)
    await _evening(db_session, alice, utc(2025, 3, 2), bob, status="cancelled")
    await _evening(db_session, alice, utc(2025, 3, 3))
    await _evening(db_session, bob, utc(2025, 3, 4), alice)
    await _evening(db_session, alice, utc(2026, 3, 4), bob)
    await _evening(db_session, alice, utc(2026, 9, 1), bob)  # moved to a day to come

    assert [await _record(db_session, alice, "evenings_held", year) for year in (2025, 2026)] == [1, 1]
