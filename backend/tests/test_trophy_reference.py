"""What every trophy gives on made-up histories, pinned one line per trophy.

``data/trophy_reference.csv`` has one column per player: the progress stored after two
checks, then ``*`` when the first one unlocks the trophy, ``+`` when it takes the second.
A rule that changes on purpose changes its own lines and no other: the failure prints them.
"""
import csv
from pathlib import Path

import pytest
from sqlalchemy import func, select

from models.playback_stats import PlaybackSession
from models.portal.achievement import UserAchievement
from services.instance_time import INSTANCE_TIMEZONE_KEY
from services.portal.achievement_defs import ACHIEVEMENT_DEFS
from services.portal.achievements import check_all_achievements, seed_achievements
from services.settings import set_setting
from tests._trophy_account_helpers import make_accounts, make_champion
from tests._trophy_history_helpers import EXCLUDED, make_history

REFERENCE = Path(__file__).parent / "data" / "trophy_reference.csv"


async def _outcome(db, user_id: int) -> dict[str, str]:
    """``{trophy: cell}`` after two checks of one player."""
    first = {unlock["achievement_id"] for unlock in await check_all_achievements(db, user_id)}
    await check_all_achievements(db, user_id)
    rows = (await db.execute(
        select(UserAchievement).where(UserAchievement.user_id == user_id)
    )).scalars().all()
    return {
        row.achievement_id: f"{row.progress}{'*' if row.achievement_id in first else '+' if row.unlocked else ''}"
        for row in rows
    }


async def _settle(db, zone: str) -> None:
    await seed_achievements(db)
    await set_setting(db, INSTANCE_TIMEZONE_KEY, zone)
    await set_setting(db, "stats.exclusions", EXCLUDED)


def _expected() -> dict[str, dict[str, str]]:
    with REFERENCE.open(encoding="utf-8", newline="") as file:
        lines = {line.pop("trophy"): line for line in csv.DictReader(file)}
    players = next(iter(lines.values()))
    return {player: {trophy: cells[player] for trophy, cells in lines.items()} for player in players}


def _assert_as_pinned(player: str, outcome: dict[str, str]) -> None:
    expected = _expected()[player]
    got = {trophy: outcome.get(trophy, "") for trophy in expected}
    changed = {trophy: f"{expected[trophy]!r} -> {got[trophy]!r}" for trophy in expected if expected[trophy] != got[trophy]}
    assert changed == {}, f"column {player}"


def test_the_reference_holds_every_trophy_once():
    assert sorted(_expected()["alice"]) == sorted(definition["id"] for definition in ACHIEVEMENT_DEFS)


@pytest.mark.asyncio
async def test_four_ordinary_players(db_session):
    await _settle(db_session, "Europe/Paris")
    ids = await make_history(db_session, seed=11)
    # Without a start for good, not dated by the hour the suite runs at.
    assert await db_session.scalar(select(func.count(PlaybackSession.id)).where(PlaybackSession.started_at.is_(None)))
    await make_accounts(db_session, 11, ids)
    for name, user_id in ids.items():
        _assert_as_pinned(name, await _outcome(db_session, user_id))


@pytest.mark.asyncio
async def test_a_champion(db_session):
    await _settle(db_session, "UTC")
    ids = await make_history(db_session, seed=12, plays=60)
    await make_accounts(db_session, 12, ids, most=4)
    await make_champion(db_session, ids["alice"], ids["bob"])
    _assert_as_pinned("champion", await _outcome(db_session, ids["alice"]))
