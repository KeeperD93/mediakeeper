"""The plan of a whole recalculation on drawn histories: written once, it leaves nothing to give, to take, to
pay or to say."""
import json
import random
from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select, text, update

from constants.achievements import LACKING_KEY
from constants.full_recalc import RECALC_AWAITED_KEY
from models.portal.achievement import UserAchievement
from models.portal.event import MKNotification
from models.portal.profile import UserProfile
from models.portal.xp_ledger import XpLedger
from services.instance_time import INSTANCE_TIMEZONE_KEY
from services.portal.achievement_defs_constants import NEEDS_SOME_OF
from services.portal.achievements import check_all_achievements, seed_achievements
from services.portal.full_recalc import Asked, _undo, plan_all
from services.settings import get_setting, set_setting
from tests._full_recalc_helpers import drawn_trophies, updated, write
from tests.test_trophy_players_together import _a_world


async def _a_past(db, seed: int) -> list[int]:
    await seed_achievements(db)
    players = await _a_world(db, seed)
    await drawn_trophies(db, random.Random(seed), players)
    if seed % 2:
        await set_setting(db, INSTANCE_TIMEZONE_KEY, "Europe/Paris")
    if seed % 3 == 1:  # Nothing in 4K here, nor any key for TMDB.
        await set_setting(db, LACKING_KEY, json.dumps(sorted(NEEDS_SOME_OF)))
    if seed % 5 == 1:  # Alice has nobody to be ranked against.
        await db.execute(update(UserProfile).where(UserProfile.user_id != players[0]).values(is_public=False))
        await db.commit()
    await updated(db)
    return players


async def _named(db) -> dict[str, list]:
    tables = {
        "user_achievements": "*", "xp_ledger": "*", "admin_audit_log": "*", "settings": "key, value", "mk_notifications": "*", "finished_series": "*",
        "user_profiles": "user_id, xp, level, CAST(selected_badges AS TEXT), selected_title, avatar_effect",
    }
    return {table: (await db.execute(text(f"SELECT {columns} FROM {table} ORDER BY 1"))).all() for table, columns in tables.items()}  # noqa: S608 -- the names above


async def _everything(db) -> list:
    return list((await _named(db)).values())


async def _beside_the_ledger(db) -> dict[int, int]:
    """The XP of each profile that no row of the ledger tells of."""
    told = select(func.coalesce(func.sum(XpLedger.xp), 0)).where(XpLedger.user_id == UserProfile.user_id).scalar_subquery()
    return dict((await db.execute(select(UserProfile.user_id, UserProfile.xp - told))).all())


@pytest.mark.parametrize("seed", range(1, 9))
async def test_a_plan_writes_nothing_and_once_written_leaves_nothing_to_do(db_session, seed):
    players = await _a_past(db_session, seed)
    before, beside = await _everything(db_session), await _beside_the_ledger(db_session)
    as_of = datetime.now(UTC)

    plan = await plan_all(db_session, as_of)

    assert plan.failed == ()
    assert await _everything(db_session) == before
    # Erin alone has no account on the media server.
    assert {one.user_id for one in plan.players} == set(players[:4])
    assert plan == await plan_all(db_session, as_of)
    assert all(any(getattr(one, kind) for one in plan.players) for kind in ("given", "taken", "kept"))

    await write(db_session, plan)

    assert await _beside_the_ledger(db_session) == beside
    levels = {user_id: (xp, level) for user_id, xp, level in await db_session.execute(select(UserProfile.user_id, UserProfile.xp, UserProfile.level))}
    assert {one.user_id: (one.xp_after, one.level_after) for one in plan.players}.items() <= levels.items()
    # The mark went with it: what kept a trophy, the former ranking or a gain, went as well.
    assert await get_setting(db_session, RECALC_AWAITED_KEY) == ""
    assert [one for one in (await plan_all(db_session)).players if not one.is_empty] == []

    # The check that follows has nothing to give, and nothing to tell.
    held = select(func.count()).select_from(UserAchievement).where(UserAchievement.unlocked.is_(True))
    count, told = await db_session.scalar(held), await db_session.scalar(select(func.count()).select_from(MKNotification))
    for user_id in players:
        assert await check_all_achievements(db_session, user_id) == []
    assert await db_session.scalar(held) == count
    assert await db_session.scalar(select(func.count()).select_from(MKNotification)) == told


@pytest.mark.parametrize("seed", range(1, 9))
async def test_once_undone_everybody_has_back_what_they_had(db_session, seed):
    await _a_past(db_session, seed)
    before, as_of = [rows for name, rows in (await _named(db_session)).items() if name != "admin_audit_log"], datetime.now(UTC)
    plan = await plan_all(db_session, as_of)
    assert (await write(db_session, plan))["taken"]

    undone = await _undo.undo_all(db_session, as_of, Asked(None), lambda step, done, total: None)
    await db_session.commit()

    assert (undone["left"], undone["xp_left"], undone["is_awaited"]) == (0, 0, True)
    assert [rows for name, rows in (await _named(db_session)).items() if name != "admin_audit_log"] == before
    assert await plan_all(db_session, as_of) == plan
