"""Regular: tiers earned on the longest run, bars on the run in progress. Faithful: days, in a row or not."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from constants.playback import WATCH_ITEM_TYPES
from core.security import hash_password
from models.playback_stats import PlaybackSession
from models.portal.achievement import UserAchievement
from models.portal.profile import UserProfile
from models.user import User
from services.instance_time import INSTANCE_TIMEZONE_KEY
from services.portal.achievements import check_all_achievements, seed_achievements
from services.portal.trophy_rules import _load
from services.settings import set_setting
from services.watch_hours import spread_over_hours


def _at(*parts: int) -> datetime:
    return datetime(*parts, tzinfo=UTC)


async def _viewer(db, username: str = "alice") -> User:
    user = User(
        username=username,
        hashed_password=hash_password("ViewerPassword123!"),
        is_active=True,
        must_change_password=False,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    db.add(UserProfile(
        user_id=user.id, display_name=username, role="viewer", account_active=True,
        emby_user_id=f"emby-{username}",
    ))
    await db.commit()
    return user


def _session(db, started: datetime, *, user: str = "alice", item: str = "item-1", **fields) -> None:
    seconds = fields.pop("seconds", 10 * 60)
    item_type = fields.pop("item_type", "Movie")
    ended = fields.pop("ended_at", started + timedelta(seconds=seconds))
    db.add(PlaybackSession(
        session_key=f"{user}-{item}-{started.timestamp()}",
        user_id=f"emby-{user}",
        user_name=user,
        item_id=item,
        item_name=fields.pop("item_name", "Test Movie"),
        item_type=item_type,
        started_at=started,
        last_seen_at=started,
        ended_at=ended,
        completed_at=ended if item_type in WATCH_ITEM_TYPES else None,
        measured=True,
        exclusive_seconds=seconds,
        # As the collector writes it: only video keeps watched hours.
        watched_by_hour=spread_over_hours(started, seconds) if item_type in WATCH_ITEM_TYPES else None,
        **fields,
    ))


async def _progress(db, user: User, achievement_id: str) -> UserAchievement | None:
    return (await db.execute(
        select(UserAchievement).where(
            UserAchievement.user_id == user.id,
            UserAchievement.achievement_id == achievement_id,
        )
    )).scalar_one_or_none()


async def _unlocked(db, user: User, achievement_id: str) -> bool:
    row = await _progress(db, user, achievement_id)
    return bool(row and row.unlocked)


def _freeze(monkeypatch, module, moment: datetime) -> None:
    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return moment

    monkeypatch.setattr(module, "datetime", Frozen)


@pytest.mark.asyncio
async def test_a_past_run_earns_its_tier_and_the_bar_shows_the_run_in_progress(
    db_session, monkeypatch,
):
    alice = await _viewer(db_session)
    await seed_achievements(db_session)
    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, "Europe/Paris")
    now = _at(2026, 10, 16, 18)
    for day in range(3):
        _session(db_session, now - timedelta(days=30 + day))
    _session(db_session, now)
    _session(db_session, now - timedelta(days=1))
    await db_session.commit()
    _freeze(monkeypatch, _load, now)

    await check_all_achievements(db_session, alice.id)

    assert await _unlocked(db_session, alice, "regular_1")
    next_tier = await _progress(db_session, alice, "regular_2")
    assert (next_tier.unlocked, next_tier.progress) == (False, 2)
    # Faithful adds up the days of both runs.
    faithful = await _progress(db_session, alice, "secret_dedication")
    assert (faithful.unlocked, faithful.progress) == (False, 5)


@pytest.mark.asyncio
@pytest.mark.parametrize(("kind", "watched", "run"), [
    ("Recording", 600, 3), ("MusicVideo", 600, 3), ("Trailer", 600, 3),
    ("TvChannel", 0, 1),  # live television gives no position: nothing is watched, and the day stays empty
])
async def test_a_day_of_something_else_than_a_title(db_session, monkeypatch, kind, watched, run):
    """A recording or a clip fills a day like a film does, and two at once fill it only once."""
    alice = await _viewer(db_session)
    await seed_achievements(db_session)
    now = _at(2026, 10, 16, 18)
    _session(db_session, now)
    _session(db_session, now - timedelta(days=1), item="clip-1", item_type=kind, watched_seconds=watched)
    _session(db_session, now - timedelta(days=2))
    # The day before those: two screens of one account at the same time, short of five minutes.
    for item in ("clip-1", "clip-2"):
        _session(db_session, now - timedelta(days=3), item=item, item_type=kind, watched_seconds=200)
    await db_session.commit()
    _freeze(monkeypatch, _load, now)

    await check_all_achievements(db_session, alice.id)

    assert (await _progress(db_session, alice, "regular_2")).progress == run


async def _with_a_past_run(db, monkeypatch) -> User:
    alice = await _viewer(db)
    await seed_achievements(db)
    now = _at(2026, 10, 16, 18)
    for day in range(3):
        _session(db, now - timedelta(days=30 + day))
    await db.commit()
    _freeze(monkeypatch, _load, now)
    return alice


@pytest.mark.asyncio
async def test_a_past_run_earns_nothing_until_a_zone_is_chosen(db_session, monkeypatch):
    alice = await _with_a_past_run(db_session, monkeypatch)

    await check_all_achievements(db_session, alice.id)
    tier = await _progress(db_session, alice, "regular_1")
    assert (tier.unlocked, tier.progress) == (False, 0)

    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, "Europe/Paris")
    await check_all_achievements(db_session, alice.id)
    assert await _unlocked(db_session, alice, "regular_1")


@pytest.mark.asyncio
async def test_utc_chosen_on_purpose_is_a_chosen_zone(db_session, monkeypatch):
    alice = await _with_a_past_run(db_session, monkeypatch)
    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, "UTC")

    await check_all_achievements(db_session, alice.id)
    assert await _unlocked(db_session, alice, "regular_1")


@pytest.mark.asyncio
async def test_a_zone_that_cannot_be_loaded_is_not_a_chosen_zone(db_session, monkeypatch):
    alice = await _with_a_past_run(db_session, monkeypatch)
    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, "Mars/Olympus")

    await check_all_achievements(db_session, alice.id)
    assert not await _unlocked(db_session, alice, "regular_1")


@pytest.mark.asyncio
async def test_a_play_dated_tomorrow_earns_no_tier(db_session, monkeypatch):
    alice = await _viewer(db_session)
    await seed_achievements(db_session)
    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, "Europe/Paris")
    now = _at(2026, 10, 16, 12)
    for day in range(-1, 2):
        _session(db_session, now - timedelta(days=day))
    await db_session.commit()
    _freeze(monkeypatch, _load, now)

    await check_all_achievements(db_session, alice.id)

    tier = await _progress(db_session, alice, "regular_1")
    assert (tier.unlocked, tier.progress) == (False, 2)


@pytest.mark.asyncio
async def test_the_day_streak_tier_follows_the_saved_zone(db_session, monkeypatch):
    """22:22 UTC is 00:22 the next day in Paris: three days in a row there, not in UTC."""
    alice = await _viewer(db_session)
    await seed_achievements(db_session)
    _session(db_session, _at(2026, 10, 14, 22, 22))
    _session(db_session, _at(2026, 10, 16, 16, 49))
    _session(db_session, _at(2026, 10, 17, 16, 49))
    await db_session.commit()
    _freeze(monkeypatch, _load, _at(2026, 10, 17, 18))

    await check_all_achievements(db_session, alice.id)
    assert not await _unlocked(db_session, alice, "regular_1")

    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, "Europe/Paris")
    await check_all_achievements(db_session, alice.id)
    assert await _unlocked(db_session, alice, "regular_1")


@pytest.mark.asyncio
async def test_today_of_the_day_streak_follows_the_saved_zone(db_session, monkeypatch):
    """At 18:00 UTC on the 16th it is the 17th in Auckland: a run ending on the 15th is over."""
    alice = await _viewer(db_session)
    await seed_achievements(db_session)
    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, "Pacific/Auckland")
    _session(db_session, _at(2026, 10, 14, 0, 30))
    _session(db_session, _at(2026, 10, 15, 0, 30))
    await db_session.commit()
    _freeze(monkeypatch, _load, _at(2026, 10, 16, 18))

    await check_all_achievements(db_session, alice.id)

    assert (await _progress(db_session, alice, "regular_1")).progress == 0


@pytest.mark.asyncio
async def test_a_film_finished_after_midnight_extends_the_run(db_session, monkeypatch):
    """The 25th only holds the end of a film started at 23:00 in Paris: four days in a row."""
    alice = await _viewer(db_session)
    await seed_achievements(db_session)
    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, "Europe/Paris")
    _session(db_session, _at(2026, 9, 23, 18))
    # 23:00 to 00:15 in Paris, nothing started on the 25th.
    _session(db_session, _at(2026, 9, 24, 21), seconds=75 * 60)
    _session(db_session, _at(2026, 9, 26, 16))
    await db_session.commit()
    _freeze(monkeypatch, _load, _at(2026, 9, 26, 18))

    await check_all_achievements(db_session, alice.id)

    assert await _unlocked(db_session, alice, "regular_1")
    assert (await _progress(db_session, alice, "regular_2")).progress == 4


@pytest.mark.asyncio
async def test_music_fills_no_day_and_a_tier_won_stays(db_session, monkeypatch):
    alice = await _viewer(db_session)
    await seed_achievements(db_session)
    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, "Europe/Paris")
    db_session.add(UserAchievement(
        user_id=alice.id, achievement_id="regular_1", progress=3, unlocked=True,
        unlocked_at=_at(2026, 9, 1), notified=True,
    ))
    now = _at(2026, 10, 16, 18)
    for day, item_type in enumerate(("Audio", "Audio", "AudioBook")):
        _session(db_session, now - timedelta(days=day), item=f"track-{day}", item_type=item_type, seconds=3600)
    await db_session.commit()
    _freeze(monkeypatch, _load, now)

    await check_all_achievements(db_session, alice.id)

    assert await _unlocked(db_session, alice, "regular_1")
    assert (await _progress(db_session, alice, "regular_2")).progress == 0


@pytest.mark.asyncio
async def test_faithful_counts_the_days_a_title_was_finished_on(db_session, monkeypatch):
    """The last minute of an episode a day: no day of Regular, three of Faithful, a week apart."""
    alice = await _viewer(db_session)
    await seed_achievements(db_session)
    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, "Europe/Paris")
    now = _at(2026, 10, 16, 18)
    for day in range(3):
        _session(db_session, now - timedelta(days=7 * day), seconds=60)
    await db_session.commit()
    _freeze(monkeypatch, _load, now)

    await check_all_achievements(db_session, alice.id)

    regular = await _progress(db_session, alice, "regular_1")
    assert (regular.unlocked, regular.progress) == (False, 0)
    assert (await _progress(db_session, alice, "secret_dedication")).progress == 3


@pytest.mark.asyncio
async def test_a_long_run_of_late_films_earns_its_tiers(db_session, monkeypatch):
    """124 days in Paris: a film each evening until 00:30, nothing started every tenth day."""
    alice = await _viewer(db_session)
    await seed_achievements(db_session)
    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, "Europe/Paris")
    first = _at(2026, 6, 1, 20, 30)  # 22:30 in Paris, summer time
    for n in range(123):
        if n % 10 != 5:
            _session(db_session, first + timedelta(days=n), seconds=2 * 3600)
    await db_session.commit()
    _freeze(monkeypatch, _load, _at(2026, 10, 2, 16))

    await check_all_achievements(db_session, alice.id)

    for tier in ("regular_1", "regular_2", "regular_3", "regular_4"):
        assert await _unlocked(db_session, alice, tier)
    assert (await _progress(db_session, alice, "regular_5")).progress == 124
