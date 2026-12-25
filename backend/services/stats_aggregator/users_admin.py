"""Management admin des users : hide/unhide, delete, merge."""
import json as _json

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from services.settings import get_setting, set_setting
from models.playback_stats import PlaybackCompletion, PlaybackPauseEvent, PlaybackSession
from models.portal.finished_series import FinishedSeries
from models.portal.profile import UserProfile


async def _get_hidden_users(db: AsyncSession) -> list[str]:
    """Return the list of hidden user_id values."""
    raw = await get_setting(db, "stats.hidden_users")
    if not raw:
        return []
    try:
        return _json.loads(raw)
    except Exception:
        return []


async def _set_hidden_users(db: AsyncSession, user_ids: list[str]):
    await set_setting(db, "stats.hidden_users", _json.dumps(user_ids))


async def hide_user(db: AsyncSession, user_id: str) -> list[str]:
    hidden = await _get_hidden_users(db)
    if user_id not in hidden:
        hidden.append(user_id)
        await _set_hidden_users(db, hidden)
    return hidden


async def unhide_user(db: AsyncSession, user_id: str) -> list[str]:
    hidden = await _get_hidden_users(db)
    hidden = [uid for uid in hidden if uid != user_id]
    await _set_hidden_users(db, hidden)
    return hidden


async def delete_user_stats(db: AsyncSession, user_id: str) -> int:
    """Delete all stats for a user (watched titles go with their sessions, and the series they
    finished, that nothing proves any more, with them).

    Returns the number of sessions removed."""
    await db.execute(
        PlaybackPauseEvent.__table__.delete().where(PlaybackPauseEvent.user_id == user_id)
    )
    result = await db.execute(
        PlaybackSession.__table__.delete().where(PlaybackSession.user_id == user_id)
    )
    theirs = select(UserProfile.user_id).where(UserProfile.emby_user_id == user_id)
    await db.execute(delete(FinishedSeries).where(FinishedSeries.user_id.in_(theirs)).execution_options(synchronize_session=False))
    await db.commit()
    return result.rowcount


async def merge_user_stats(db: AsyncSession, source_user_id: str, target_user_id: str) -> int:
    """Merge stats from source to target. Returns the number of sessions transferred."""
    target_name_q = select(PlaybackSession.user_name).where(
        PlaybackSession.user_id == target_user_id
    ).limit(1)
    target_name_res = await db.execute(target_name_q)
    target_row = target_name_res.first()
    target_name = target_row[0] if target_row else target_user_id

    result = await db.execute(
        PlaybackSession.__table__.update()
        .where(PlaybackSession.user_id == source_user_id)
        .values(user_id=target_user_id, user_name=target_name)
    )
    # Watched titles and pauses follow their sessions, or the merged user
    # would lose them in the profile and the trophies.
    for model in (PlaybackCompletion, PlaybackPauseEvent):
        await db.execute(
            model.__table__.update()
            .where(model.user_id == source_user_id)
            .values(user_id=target_user_id, user_name=target_name)
        )
    await _merge_finished_series(db, source_user_id, target_user_id)
    await db.commit()
    return result.rowcount


async def _merge_finished_series(db: AsyncSession, source_user_id: str, target_user_id: str) -> None:
    """The series finished follow the plays that prove them, but for those the target has kept as well."""
    async def kept_by(emby_user_id: str) -> list[FinishedSeries]:
        return list((await db.scalars(
            select(FinishedSeries).join(UserProfile, UserProfile.user_id == FinishedSeries.user_id)
            .where(UserProfile.emby_user_id == emby_user_id)
        )).all())

    target = await db.scalar(select(UserProfile.user_id).where(UserProfile.emby_user_id == target_user_id))
    there = {(one.series_key, one.season_number) for one in await kept_by(target_user_id)}
    for one in await kept_by(source_user_id):
        if target is None or (one.series_key, one.season_number) in there:
            await db.delete(one)
        else:
            there.add((one.series_key, one.season_number))
            one.user_id = target
