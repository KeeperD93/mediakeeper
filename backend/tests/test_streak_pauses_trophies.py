"""Pause days in the trophies: Regular, Faithful and the gourmet, live and in the zone correction."""
import json
from datetime import datetime

import pytest
from sqlalchemy import select

from models.portal.achievement import UserAchievement
from services.instance_time import INSTANCE_TIMEZONE_KEY
from services.portal import achievements_checks_local_time
from services.portal.achievements import check_all_achievements, seed_achievements
from services.portal.streak_pauses import STREAK_PAUSES_KEY
from services.portal.zone_correction import simulate_zone_correction
from services.settings import set_setting
from tests._zone_correction_helpers import at, freeze, hold, play, player, save_zone, unlocked

GOURMET = "secret_gourmet"


async def _pause(db, start: str, end: str) -> None:
    await set_setting(db, STREAK_PAUSES_KEY, json.dumps([{"start": start, "end": end, "origin": "auto"}]))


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
async def test_a_pause_keeps_the_regular_and_faithful_runs_going(db_session, monkeypatch):
    class _Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return at(2026, 10, 14, 18)

    alice = await _alice_in_paris(db_session)
    for day in (10, 11, 14):
        play(db_session, "alice", at(2026, 10, day, 12), seconds=600)
    await db_session.commit()
    monkeypatch.setattr(achievements_checks_local_time, "datetime", _Frozen)

    await check_all_achievements(db_session, alice)
    assert "regular_1" not in await unlocked(db_session, alice)
    assert await _progress(db_session, alice, "secret_dedication") == 1

    await _pause(db_session, "2026-10-12", "2026-10-13")
    await check_all_achievements(db_session, alice)
    assert "regular_1" in await unlocked(db_session, alice)
    assert await _progress(db_session, alice, "secret_dedication") == 3


@pytest.mark.asyncio
async def test_a_pause_keeps_the_gourmet_week_going(db_session):
    alice = await _alice_in_paris(db_session)
    _noons_around_the_13th(db_session)
    await db_session.commit()

    await check_all_achievements(db_session, alice)
    assert GOURMET not in await unlocked(db_session, alice)

    await _pause(db_session, "2026-01-13", "2026-01-13")
    await check_all_achievements(db_session, alice)
    assert GOURMET in await unlocked(db_session, alice)


async def _removed(db) -> list[str]:
    return [removal["achievement_id"] for removal in (await simulate_zone_correction(db))["removals"]]


@pytest.mark.asyncio
async def test_the_correction_keeps_a_regular_tier_a_pause_holds_in_the_zone(db_session, monkeypatch):
    freeze(monkeypatch)
    await seed_achievements(db_session)
    await save_zone(db_session)
    alice = await player(db_session, "alice")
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
    freeze(monkeypatch)
    await seed_achievements(db_session)
    await save_zone(db_session)
    alice = await player(db_session, "alice")
    # 12:10 UTC is noon in UTC on seven days in a row, but 13:10 in Paris.
    for day in range(10, 17):
        play(db_session, "alice", at(2026, 1, day, 12, 10), seconds=600)
    _noons_around_the_13th(db_session)
    await hold(db_session, alice, GOURMET)

    assert await _removed(db_session) == [GOURMET]
    await _pause(db_session, "2026-01-13", "2026-01-13")
    assert await _removed(db_session) == []
