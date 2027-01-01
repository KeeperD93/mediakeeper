"""Keeps what a member watched whole, for the trophies that count it: the libraries may let go of a series
once it is finished."""
from collections.abc import Collection

from sqlalchemy import delete, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import insert_into
from models.portal.finished_series import FinishedSeries
from models.user import User
from services.portal.trophy_rules import FINISHED, Known, Player, still_finished

_KEY = ("user_id", "series_key", "season_number")


async def keep_finished(db: AsyncSession, user_id: int, player: Player, rules: Collection[str]) -> None:
    """What each of ``rules``, that has just answered, finds today and nothing kept proves yet. The caller commits."""
    today = {}
    for rule in FINISHED.keys() & rules:
        for one in FINISHED[rule](player):
            if one.series_key:  # Two namesakes without a number bear one key: the first stands for both.
                today.setdefault((one.series_key, one.season_number), one)
    kept = {(one.series_key, one.season_number): one for one in still_finished(player.inventory.kept, player.finished)}
    new = {key: one for key, one in today.items() if key not in kept or not one.plays <= kept[key].plays}
    if not new:
        return
    # A new row holds the account: held first, as the deletion of the account takes it before these rows.
    await db.execute(select(User.id).where(User.id == user_id).with_for_update(read=True, key_share=True))
    # Of the same episodes, under a name or a number it bears no more.
    known = Known(new.values())
    former = sorted(key for key, one in kept.items() if key not in today and known.holds_the_episodes_of(one))
    if former:
        await db.execute(delete(FinishedSeries).where(
            FinishedSeries.user_id == user_id, tuple_(FinishedSeries.series_key, FinishedSeries.season_number).in_(former),
        ).execution_options(synchronize_session=False))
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
            for _, one in sorted(new.items())
        ],
    )


async def forget_finished(db: AsyncSession, rule: str, user_id: int | None = None) -> None:
    """With a trophy an admin takes back, from one member or from all of them: it is earned from scratch, or
    what a wrong count gave would come back. The caller commits."""
    if rule not in FINISHED:
        return
    whole_series = FinishedSeries.season_number == 0
    theirs = [whole_series if rule == "series_completed" else ~whole_series]
    if user_id is not None:
        theirs.append(FinishedSeries.user_id == user_id)
    await db.execute(delete(FinishedSeries).where(*theirs).execution_options(synchronize_session=False))
