"""Pause days: the dates the server was down, which break no day streak."""
import json
import logging
from datetime import UTC, date, datetime, timedelta

import pytest

from models.playback_stats import PlaybackSession
from services.portal import daily_digest_sources, profile_stats_playback, streak_pauses
from services.portal.play_streak import current_streak, longest_streak
from services.portal.streak_pauses import STREAK_PAUSES_KEY, load_paused_days
from services.settings import set_setting
from services.stats_aggregator.records import get_records
from tests._portal_profile_helpers import make_portal_user
from tests._stats_local_time_helpers import freeze, play, utc

TODAY = date(2026, 10, 16)
# Enough watching to fill a day of the streak on its own.
WATCHED_DAY = 10 * 60


def _day(offset: int) -> date:
    return TODAY + timedelta(days=offset)


async def _pause(db, start: str, end: str) -> None:
    await set_setting(db, STREAK_PAUSES_KEY, json.dumps([{"start": start, "end": end, "origin": "manual"}]))


def _watch(db, started: datetime) -> None:
    play(db, started, watched=WATCHED_DAY, exclusive=WATCHED_DAY)


def test_a_pause_bridges_the_current_run_without_counting():
    played = {_day(-5), _day(-4), _day(0)}
    paused = {_day(-3), _day(-2), _day(-1)}
    assert current_streak(played, TODAY) == 1
    assert current_streak(played, TODAY, paused) == 3


def test_a_day_played_during_a_pause_counts():
    played = {_day(-2), _day(-1), _day(0)}
    assert current_streak(played, TODAY, {_day(-2), _day(-1)}) == 3
    assert longest_streak(played, {_day(-1)}) == 3


def test_a_pause_alone_makes_no_run():
    paused = {_day(-1), _day(0)}
    assert current_streak(set(), TODAY, paused) == 0
    assert longest_streak([], paused) == 0


def test_a_run_up_to_a_pause_that_ended_yesterday_still_holds():
    played = {_day(-4), _day(-3)}
    assert current_streak(played, TODAY, {_day(-2), _day(-1)}) == 2
    assert current_streak(played, TODAY, {_day(-2)}) == 0


def test_a_gap_only_partly_paused_breaks_the_longest_run():
    played = [_day(-10), _day(-9), _day(-5), _day(-4)]
    assert longest_streak(played, {_day(-8), _day(-7), _day(-6)}) == 4
    assert longest_streak(played, {_day(-8), _day(-6)}) == 2
    assert longest_streak(played) == 2
    # Each day of the gap must be paused, the last one included.
    assert longest_streak(played, {_day(-8), _day(-7), _day(-20)}) == 2
    assert longest_streak([_day(-2), _day(0)], {_day(-10)}) == 1
    assert longest_streak([date(1, 1, 1), TODAY], {_day(-1)}) == 1


@pytest.mark.asyncio
async def test_the_pause_days_are_those_of_every_period(db_session):
    assert await load_paused_days(db_session) == frozenset()
    await set_setting(db_session, STREAK_PAUSES_KEY, json.dumps([
        {"start": "2026-12-10", "end": "2026-12-12", "origin": "manual"},
        {"start": "2026-12-20", "end": "2026-12-20", "origin": "auto"},
    ]))
    assert await load_paused_days(db_session) == {
        date(2026, 12, 10), date(2026, 12, 11), date(2026, 12, 12), date(2026, 12, 20),
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("raw", [
    "not json",
    "null",
    '{"start": "2026-12-10", "end": "2026-12-11"}',
    '[{"start": "2026-12-10"}]',
    '[{"start": "10/12/2026", "end": "2026-12-11"}]',
    '[{"start": 20261210, "end": "2026-12-11"}]',
    pytest.param("[" * 100_000 + "]" * 100_000, id="nested-too-deep"),
    # Out of bounds: the last day before the first, then periods too early and too long.
    '[{"start": "2026-12-25", "end": "2026-12-24"}]',
    '[{"start": "1999-12-31", "end": "2000-01-02"}]',
    '[{"start": "2026-01-01", "end": "2027-01-02"}]',
    '[{"start": "0001-01-01", "end": "9999-12-31"}]',
])
async def test_an_unreadable_value_pauses_nothing_and_warns_once(db_session, monkeypatch, caplog, raw):
    monkeypatch.setattr(streak_pauses, "_warned_values", set())
    await set_setting(db_session, STREAK_PAUSES_KEY, raw)
    with caplog.at_level(logging.WARNING, logger="mediakeeper.portal.streak_pauses"):
        assert await load_paused_days(db_session) == frozenset()
        assert await load_paused_days(db_session) == frozenset()
    assert caplog.text.count("pause days unreadable") == 1


@pytest.mark.asyncio
async def test_the_profile_and_the_digest_skip_the_pause_days(db_session, monkeypatch):
    class _Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return utc(2026, 10, 16, 18)

    user, profile = await make_portal_user(db_session, username="alice")
    for day in (12, 13, 16):
        _watch(db_session, utc(2026, 10, day, 12))
    await db_session.commit()
    monkeypatch.setattr(profile_stats_playback, "datetime", _Frozen)
    alice = PlaybackSession.user_name == "alice"
    paused = frozenset({date(2026, 10, 14), date(2026, 10, 15)})

    assert await profile_stats_playback.compute_streak(db_session, alice, [], UTC, frozenset()) == 1
    assert await profile_stats_playback.compute_streak(db_session, alice, [], UTC, paused) == 3
    assert await daily_digest_sources.current_streak(db_session, user, profile) == 1
    await _pause(db_session, "2026-10-14", "2026-10-15")
    assert await daily_digest_sources.current_streak(db_session, user, profile) == 3


@pytest.mark.asyncio
async def test_the_records_skip_the_pause_days(db_session, monkeypatch):
    freeze(monkeypatch, utc(2026, 10, 16, 18))
    for day in (10, 11, 12, 15, 16):
        _watch(db_session, utc(2026, 10, day, 12))
    await db_session.commit()

    before = await get_records(db_session)
    await _pause(db_session, "2026-10-13", "2026-10-14")
    after = await get_records(db_session)

    assert (before["current_streak"], before["longest_streak"]) == (2, 3)
    assert (after["current_streak"], after["longest_streak"]) == (5, 5)
