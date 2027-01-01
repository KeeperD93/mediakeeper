"""One way into a list and one way out, whoever asks and wherever the titles come from."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.social import UserList, UserListContributor, UserListItem
from services.portal.adult_in_lists import ask_as_they_come_in
from services.portal.lists import (
    MAX_ITEMS_PER_CONTRIBUTOR,
    MAX_ITEMS_PER_GESTURE,
    MAX_ITEMS_PER_LIST,
    _contributor_row,
    _log,
    _rate_limited,
    can_edit_items,
    lock_list,
    may_remove,
)
from services.portal.lists_news import tell_owner, titles_left
from services.portal.title_from_tmdb import title_from_tmdb


async def held(db: AsyncSession, list_id: int, user_id: int) -> UserList | str:
    """The list, held until the commit, or why this person may not write to it."""
    lst = await lock_list(db, list_id)
    if not lst:
        return "not_found"
    return (await can_edit_items(db, lst, user_id))[1] or lst


async def brought(
    db: AsyncSession, list_id: int, user_id: int, entries: list[dict],
) -> tuple[list[dict], str | None]:
    """What somebody brings to the list of another: at their pace, and under the name TMDB gives
    each title. Their own list takes it as it comes. Before anything is held: TMDB is asked which
    are adult, too."""
    lst = await db.get(UserList, list_id)
    if not lst:
        return entries, None
    if lst.user_id == user_id:
        await ask_as_they_come_in(db, [(one["tmdb_id"], one["media_type"]) for one in entries])
        return entries, None
    reason = (await can_edit_items(db, lst, user_id))[1] or paced(lst, user_id)
    if reason:
        return [], reason
    if len(entries) > MAX_ITEMS_PER_GESTURE:
        return [], "too_many_titles"
    named = []
    for entry in entries:
        if title := await title_from_tmdb(db, entry["tmdb_id"], entry["media_type"]):
            named.append(entry | title)
    await ask_as_they_come_in(db, [(one["tmdb_id"], one["media_type"]) for one in named])
    return named, None if named or not entries else "title_unavailable"


def paced(lst: UserList, user_id: int) -> str | None:
    return "rate_limited" if lst.user_id != user_id and _rate_limited(user_id) else None


async def _room(db: AsyncSession, lst: UserList, user_id: int) -> tuple[int, str | None]:
    """How many titles this person may still add, or why none."""
    within, theirs = (await db.execute(
        select(
            func.count(UserListItem.id),
            func.count(UserListItem.id).filter(UserListItem.added_by_user_id == user_id),
        ).where(UserListItem.list_id == lst.id)
    )).one()
    if lst.user_id == user_id:
        left = MAX_ITEMS_PER_LIST - within
    elif theirs >= MAX_ITEMS_PER_CONTRIBUTOR:
        return 0, "contributor_full"
    else:
        left = min(MAX_ITEMS_PER_LIST - MAX_ITEMS_PER_CONTRIBUTOR - within, MAX_ITEMS_PER_CONTRIBUTOR - theirs)
    return (left, None) if left > 0 else (0, "list_full")


async def put_in(
    db: AsyncSession, lst: UserList, user_id: int, entries: list[dict], *, source: int | None = None,
) -> dict:
    """Add ``entries`` to a list that is held. A first title makes a contributor, who reads the
    history from there on, and its owner is told. Answers with the entries that got in, and how many were there."""
    since = datetime.now(timezone.utc)
    room, reason = await _room(db, lst, user_id)
    if reason:
        return {"error": reason}
    entered, duplicates, first = [], 0, 0
    for entry in entries[:room]:
        item = UserListItem(list_id=lst.id, added_by_user_id=user_id, **_columns(entry))
        try:
            async with db.begin_nested():
                db.add(item)
                await db.flush()
        except IntegrityError:
            duplicates += 1
            if lst.user_id == user_id:
                await _complete(db, lst.id, entry)
            continue
        first = first or item.id
        entered.append(entry)
        await _log(
            db, lst.id, user_id, "added", tmdb_id=entry["tmdb_id"], media_type=entry["media_type"],
            title=entry["title"], extra={"source_list_id": source} if source else None,
        )
    if entered:
        lst.updated_at = datetime.now(timezone.utc)
        if lst.user_id != user_id:
            if await _contributor_row(db, lst.id, user_id) is None:
                db.add(UserListContributor(list_id=lst.id, user_id=user_id, added_at=since))
            await tell_owner(db, lst, first)
    return {"entered": entered, "duplicates": duplicates}


def _columns(entry: dict) -> dict:
    return {key: entry[key] for key in ("tmdb_id", "media_type", "title", "poster_url", "year")}


async def _complete(db: AsyncSession, list_id: int, entry: dict) -> None:
    """The title is there already: rows older than these columns have none of them."""
    existing = await db.scalar(select(UserListItem).where(
        UserListItem.list_id == list_id,
        UserListItem.tmdb_id == entry["tmdb_id"],
        UserListItem.media_type == entry["media_type"],
    ))
    for column in ("title", "poster_url", "year"):
        if existing and not getattr(existing, column) and entry[column]:
            setattr(existing, column, entry[column])


async def take_out(db: AsyncSession, lst: UserList, user_id: int, rows: list[UserListItem]) -> str | None:
    """Remove ``rows`` from a list that is held, or none of them when one is not theirs to remove.
    Whoever takes out their last title no longer takes part."""
    if not all(may_remove(lst, row, user_id) for row in rows):
        return "forbidden"
    for row in rows:
        await _log(
            db, lst.id, user_id, "removed", tmdb_id=row.tmdb_id, media_type=row.media_type,
        )
        await db.delete(row)
    if not rows:
        return None
    lst.updated_at = datetime.now(timezone.utc)
    if lst.user_id != user_id:
        await db.flush()
        left = await db.scalar(select(func.count(UserListItem.id)).where(
            UserListItem.list_id == lst.id, UserListItem.added_by_user_id == user_id,
        ))
        if not left and (contributor := await _contributor_row(db, lst.id, user_id)):
            await db.delete(contributor)
    await titles_left(db, lst)
    return None
