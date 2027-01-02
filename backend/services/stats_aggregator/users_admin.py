"""Management admin des users : hide/unhide, delete, merge."""
import json as _json
from collections.abc import Collection

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from services.emby.users import list_emby_users
from services.settings import get_setting, lock_setting, set_setting
from models.playback_stats import PlaybackCompletion, PlaybackPauseEvent, PlaybackSession
from models.portal.finished_series import FinishedSeries
from models.user import User
from services.portal.erased_plays import note_erased_plays
from services.portal.playback_owner import Holding, holding_of
from services.portal.user_import import find_account_for_emby_user

_HIDDEN_KEY = "stats.hidden_users"


async def _get_hidden_users(db: AsyncSession) -> list[str]:
    """Return the list of hidden user_id values."""
    raw = await get_setting(db, _HIDDEN_KEY)
    if not raw:
        return []
    try:
        return _json.loads(raw)
    except Exception:
        return []


async def _set_hidden_users(db: AsyncSession, user_ids: list[str]):
    await set_setting(db, _HIDDEN_KEY, _json.dumps(user_ids))


async def hide_user(db: AsyncSession, user_id: str) -> list[str]:
    await lock_setting(db, _HIDDEN_KEY)
    hidden = await _get_hidden_users(db)
    if user_id not in hidden:
        hidden.append(user_id)
    await _set_hidden_users(db, hidden)
    return hidden


async def unhide_user(db: AsyncSession, user_id: str) -> list[str]:
    await lock_setting(db, _HIDDEN_KEY)
    hidden = await _get_hidden_users(db)
    hidden = [uid for uid in hidden if uid != user_id]
    await _set_hidden_users(db, hidden)
    return hidden


async def delete_user_stats(db: AsyncSession, user_id: str, *, admin_user_id: int | None = None) -> int:
    """Delete all stats for a user (watched titles go with their sessions, and the series they
    finished, that nothing proves any more, with them).

    Returns the number of sessions removed."""
    reader = await _reader_of(db, user_id)
    await note_erased_plays(db, PlaybackSession.user_id == user_id, admin_user_id=admin_user_id)
    await db.execute(
        PlaybackPauseEvent.__table__.delete().where(PlaybackPauseEvent.user_id == user_id)
    )
    erased = (await db.scalars(
        PlaybackSession.__table__.delete().where(PlaybackSession.user_id == user_id).returning(PlaybackSession.session_key)
    )).all()
    for one in await _proved_by(db, reader, erased):
        await db.delete(one)
    await db.commit()
    return len(erased)


async def merge_user_stats(
    db: AsyncSession, source_user_id: str, target_user_id: str, *, admin_user_id: int | None = None,
) -> int:
    """Merge stats from source to target. Returns the number of sessions transferred."""
    target_name = await _name_of(db, target_user_id) or target_user_id
    reader = await _reader_of(db, source_user_id)
    target = await find_account_for_emby_user(db, emby_username=target_name, emby_user_id=target_user_id)
    if target is not reader:  # Whoever they leave has them no more, as if they were erased.
        await note_erased_plays(db, PlaybackSession.user_id == source_user_id, admin_user_id=admin_user_id)

    moved = (await db.scalars(
        PlaybackSession.__table__.update()
        .where(PlaybackSession.user_id == source_user_id)
        .values(user_id=target_user_id, user_name=target_name)
        .returning(PlaybackSession.session_key)
    )).all()
    # Watched titles and pauses follow their sessions, or the merged user
    # would lose them in the profile and the trophies.
    for model in (PlaybackCompletion, PlaybackPauseEvent):
        await db.execute(
            model.__table__.update()
            .where(model.user_id == source_user_id)
            .values(user_id=target_user_id, user_name=target_name)
        )
    if target is not reader:
        await _hand_over(db, await _proved_by(db, reader, moved), target)
    await db.commit()
    return len(moved)


async def is_somebody(db: AsyncSession, emby_user_id: str) -> bool:
    """Whether an account or a play bears this id of the media server. An imported play can bear none."""
    if not emby_user_id.strip():
        return False
    return await holding_of(db, emby_user_id) is not Holding.NOBODY or await _name_of(db, emby_user_id) is not None


async def is_on_emby(db: AsyncSession, emby_user_id: str) -> bool:
    """Whether the media server has it: an account made again there has no play yet, and no account here."""
    return any(user.get("Id") == emby_user_id for user in await list_emby_users(db))


async def _name_of(db: AsyncSession, emby_user_id: str) -> str | None:
    return await db.scalar(select(PlaybackSession.user_name).where(PlaybackSession.user_id == emby_user_id).limit(1))


async def _reader_of(db: AsyncSession, emby_user_id: str) -> User | None:
    """The account these plays belong to: by their name when the media server was installed again."""
    return await find_account_for_emby_user(
        db, emby_username=await _name_of(db, emby_user_id) or "", emby_user_id=emby_user_id,
    )


async def _proved_by(db: AsyncSession, reader: User | None, plays: Collection[str]) -> list[FinishedSeries]:
    """The series this account finished that one of these plays proves."""
    if reader is None or not plays:
        return []
    kept = await db.scalars(select(FinishedSeries).where(FinishedSeries.user_id == reader.id))
    proofs = set(plays)
    return [one for one in kept if not proofs.isdisjoint(one.plays)]


async def _hand_over(db: AsyncSession, proved: list[FinishedSeries], target: User | None) -> None:
    """The series finished follow the plays that prove them, but for those the target has kept as well."""
    there = set() if target is None else {
        (one.series_key, one.season_number)
        for one in await db.scalars(select(FinishedSeries).where(FinishedSeries.user_id == target.id))
    }
    for one in proved:
        if target is None or (one.series_key, one.season_number) in there:
            await db.delete(one)
        else:
            one.user_id = target.id
