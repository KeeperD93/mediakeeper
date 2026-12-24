"""Pause days in the trophies: Regular and the gourmet, live and in the zone correction."""
import json
from datetime import datetime

import pytest
from sqlalchemy import select

from models.portal.achievement import UserAchievement
from models.portal.profile import UserProfile
from services.instance_time import INSTANCE_TIMEZONE_KEY
from services.portal.achievements import check_all_achievements, seed_achievements
from services.portal.streak_pauses import STREAK_PAUSES_KEY
from services.portal.trophy_rules import _load
from services.portal.zone_correction import _judge, simulate_zone_correction
from services.portal.zone_correction._context import build_context
from services.portal.zone_correction._plan import plan_player
from services.settings import set_setting
from tests._zone_correction_helpers import (
    MID_MONTH,
    at,
    freeze,
    hold,
    play,
    player,
    save_zone,
    unlocked,
)


async def _pause(db, start: str, end: str) -> None:
    await set_setting(db, STREAK_PAUSES_KEY, json.dumps([{"start": start, "end": end, "origin": "auto"}]))


def _now(monkeypatch, moment: datetime, module=_load) -> None:
    """The clock ``module`` reads today from: the live pass, or the judge of the correction."""
    class _Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return moment

    monkeypatch.setattr(module, "datetime", _Frozen)


async def _alice_in_paris(db) -> int:
    await seed_achievements(db)
    await set_setting(db, INSTANCE_TIMEZONE_KEY, "Europe/Paris")
    return await player(db, "alice")


async def _progress(db, user_id: int, achievement_id: str) -> int:
    return (await db.execute(
        select(UserAchievement.progress).where(
            UserAchievement.user_id == user_id, UserAchievement.achievement_id == achievement_id,
        )
    )).scalar_one()


def _noons_around_the_13th(db) -> None:
    # 11:30 UTC is 12:30 in Paris in January: seven noons, none on the 13th.
    for day in (10, 11, 12, 14, 15, 16, 17):
        play(db, "alice", at(2026, 1, day, 11, 30), seconds=600)


@pytest.mark.asyncio
async def test_a_pause_keeps_the_regular_run_going(db_session, monkeypatch):
    """Faithful counts its days without asking for a run: a pause changes nothing there."""
    alice = await _alice_in_paris(db_session)
    for day in (10, 11, 14):
        play(db_session, "alice", at(2026, 10, day, 12), seconds=600)
    await db_session.commit()
    _now(monkeypatch, at(2026, 10, 14, 18))

    await check_all_achievements(db_session, alice)
    assert "regular_1" not in await unlocked(db_session, alice)
    assert await _progress(db_session, alice, "secret_dedication") == 3

    await _pause(db_session, "2026-10-12", "2026-10-13")
    await check_all_achievements(db_session, alice)
    assert "regular_1" in await unlocked(db_session, alice)
    assert await _progress(db_session, alice, "secret_dedication") == 3


@pytest.mark.asyncio
async def test_a_past_run_bridged_by_a_pause_earns_its_tier(db_session, monkeypatch):
    alice = await _alice_in_paris(db_session)
    for day in (1, 2, 4):
        play(db_session, "alice", at(2026, 10, day, 12), seconds=600)
    await db_session.commit()
    _now(monkeypatch, at(2026, 10, 14, 18))

    await check_all_achievements(db_session, alice)
    assert "regular_1" not in await unlocked(db_session, alice)

    await _pause(db_session, "2026-10-03", "2026-10-03")
    await check_all_achievements(db_session, alice)
    assert "regular_1" in await unlocked(db_session, alice)


@pytest.mark.asyncio
async def test_a_pause_keeps_the_gourmet_week_going(db_session):
    alice = await _alice_in_paris(db_session)
    _noons_around_the_13th(db_session)
    await db_session.commit()

    await check_all_achievements(db_session, alice)
    assert "secret_gourmet" not in await unlocked(db_session, alice)

    await _pause(db_session, "2026-01-13", "2026-01-13")
    await check_all_achievements(db_session, alice)
    assert "secret_gourmet" in await unlocked(db_session, alice)


async def _removed(db) -> list[str]:
    return [removal["achievement_id"] for removal in (await simulate_zone_correction(db))["removals"]]


async def _kept_nowhere(db) -> list[str]:
    return [kept["achievement_id"] for kept in (await simulate_zone_correction(db))["kept_nowhere"]]


async def _corrected_alice(db, monkeypatch) -> int:
    freeze(monkeypatch)
    await seed_achievements(db)
    await save_zone(db)
    return await player(db, "alice")


@pytest.mark.asyncio
async def test_the_correction_keeps_a_regular_tier_a_pause_holds_in_the_zone(db_session, monkeypatch):
    alice = await _corrected_alice(db_session, monkeypatch)
    # Four days in UTC; in Paris the second film starts at 00:30 on the 12th, leaving the 11th empty.
    play(db_session, "alice", at(2026, 1, 10, 12), seconds=600)
    play(db_session, "alice", at(2026, 1, 11, 23, 30), seconds=600)
    play(db_session, "alice", at(2026, 1, 12, 12), seconds=600)
    play(db_session, "alice", at(2026, 1, 13, 12), seconds=600)
    await hold(db_session, alice, "regular_1")

    assert await _removed(db_session) == ["regular_1"]
    await _pause(db_session, "2026-01-11", "2026-01-11")
    assert await _removed(db_session) == []


@pytest.mark.asyncio
async def test_the_correction_keeps_a_gourmet_a_pause_holds_in_the_zone(db_session, monkeypatch):
    alice = await _corrected_alice(db_session, monkeypatch)
    # 12:10 UTC is noon in UTC on seven days in a row, but 13:10 in Paris.
    for day in range(10, 17):
        play(db_session, "alice", at(2026, 1, day, 12, 10), seconds=600)
    _noons_around_the_13th(db_session)
    await hold(db_session, alice, "secret_gourmet")

    assert await _removed(db_session) == ["secret_gourmet"]
    await _pause(db_session, "2026-01-13", "2026-01-13")
    assert await _removed(db_session) == []


@pytest.mark.asyncio
async def test_a_pause_never_makes_the_correction_take_a_regular_tier_back(db_session, monkeypatch):
    """The UTC clock is judged as the pass that gave the tier did, before any pause existed."""
    alice = await _corrected_alice(db_session, monkeypatch)
    # The 10th, 12th and 13th in UTC; the 10th and 13th in Paris: no run of three on either clock.
    play(db_session, "alice", at(2026, 1, 10, 12), seconds=600)
    play(db_session, "alice", at(2026, 1, 12, 23, 30), seconds=600)
    play(db_session, "alice", at(2026, 1, 13, 12), seconds=600)
    await hold(db_session, alice, "regular_1")
    await _pause(db_session, "2026-01-11", "2026-01-11")

    assert await _removed(db_session) == []
    assert await _kept_nowhere(db_session) == ["regular_1"]


@pytest.mark.asyncio
async def test_a_pause_never_makes_the_correction_take_a_gourmet_back(db_session, monkeypatch):
    alice = await _corrected_alice(db_session, monkeypatch)
    # Noon in UTC around the 13th, never noon in Paris.
    for day in (10, 11, 12, 14, 15, 16, 17):
        play(db_session, "alice", at(2026, 1, day, 12, 10), seconds=600)
    await hold(db_session, alice, "secret_gourmet")
    await _pause(db_session, "2026-01-13", "2026-01-13")

    assert await _removed(db_session) == []
    assert await _kept_nowhere(db_session) == ["secret_gourmet"]


@pytest.mark.asyncio
async def test_a_tier_taken_back_keeps_the_run_in_progress_with_its_pause(db_session, monkeypatch):
    """Paris holds the 12th and 14th of June; the 13th paused, the run in progress is two days."""
    alice = await _corrected_alice(db_session, monkeypatch)
    _now(monkeypatch, MID_MONTH, _judge)
    play(db_session, "alice", at(2026, 6, 12, 12), seconds=600)
    # 22:30 UTC is 00:30 on the 14th in Paris, summer time.
    play(db_session, "alice", at(2026, 6, 13, 22, 30), seconds=600)
    play(db_session, "alice", at(2026, 6, 14, 12), seconds=600)
    await hold(db_session, alice, "regular_1")
    profile = (await db_session.execute(select(UserProfile).where(UserProfile.user_id == alice))).scalar_one()

    assert (await plan_player(db_session, await build_context(db_session), profile)).direct == {"regular_1": 1}
    await _pause(db_session, "2026-06-13", "2026-06-13")
    assert (await plan_player(db_session, await build_context(db_session), profile)).direct == {"regular_1": 2}
