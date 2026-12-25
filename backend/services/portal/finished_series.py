"""Keeps what a member watched whole, for the trophies that count it: the libraries may let go of a series
once it is finished."""
from collections.abc import Collection

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import insert_into
from models.portal.finished_series import FinishedSeries
from services.portal.trophy_rules import FINISHED, Player

_KEY = ("user_id", "series_key", "season_number")


async def keep_finished(db: AsyncSession, user_id: int, player: Player, rules: Collection[str]) -> None:
    """What each of ``rules``, that has just answered, finds today and nothing kept proves yet. The caller commits."""
    counted = {play.session_key for play in player.finished}
    kept = {(one.series_key, one.season_number): one.plays for one in player.inventory.kept if one.plays <= counted}
    rows = {}
    for rule in FINISHED.keys() & rules:
        for one in FINISHED[rule](player):
            key = one.series_key, one.season_number
            # Two namesakes without a number bear one key: the first stands for both.
            if one.series_key and key not in rows and not one.plays <= kept.get(key, frozenset()):
                rows[key] = one
    if not rows:
        return
    upsert = insert_into(db, FinishedSeries)
    # In one order: two checks of one member can run at once.
    await db.execute(
        upsert.on_conflict_do_update(
            index_elements=_KEY, set_={column: upsert.excluded[column] for column in ("series_name", "plays")},
        ),
        [
            {
                "user_id": user_id, "series_key": one.series_key, "season_number": one.season_number,
                "series_name": one.series_name, "plays": sorted(one.plays),
            }
            for _, one in sorted(rows.items())
        ],
    )


async def forget_finished(db: AsyncSession, rule: str, user_id: int | None = None) -> None:
    """With a trophy an admin takes back, from one member or from all of them: it is earned from scratch, or
    what a wrong count gave would come back. The caller commits."""
    if rule not in FINISHED:
        return
    whole_series = FinishedSeries.season_number == 0
    await db.execute(
        delete(FinishedSeries)
        .where(whole_series if rule == "series_completed" else ~whole_series, *([] if user_id is None else [FinishedSeries.user_id == user_id]))
        .execution_options(synchronize_session=False)
    )
