"""User-list item operations: add, remove, move, copy items + copy a full list."""
from __future__ import annotations

import logging

from sqlalchemy import func, or_, select, tuple_, update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.tmdb_media import TMDB_MEDIA_TYPES
from models.portal.social import PRIVACY_PRIVATE, UserList, UserListItem
from services.portal import strip_tags_and_trim
from services.portal.adult_in_lists import shown_to
from services.portal.image_urls import safe_image_url
from services.portal.lists import MAX_NAME_LEN, _log, can_view, may_remove
from services.portal.lists_entry import brought, held, paced, put_in, take_out

logger = logging.getLogger("mediakeeper.portal.lists_items")

# A list is shown in the order its titles were added: those of a copy are added in the same one.
_AS_ADDED = (UserListItem.added_at, UserListItem.id)


def _entry(raw: dict) -> dict | None:
    """A title as the browser gives it, or ``None`` when it names none."""
    tmdb_id = int(raw.get("tmdb_id") or 0)
    media_type = str(raw.get("media_type") or "").strip().lower()
    if not tmdb_id or media_type not in TMDB_MEDIA_TYPES:
        return None
    try:
        year = int(raw.get("year") or 0) or None
    except (TypeError, ValueError):
        year = None
    return {
        "tmdb_id": tmdb_id, "media_type": media_type, "year": year,
        "title": strip_tags_and_trim(raw.get("title"), 500) or None,
        "poster_url": safe_image_url(raw.get("poster_url")),
    }


async def _reward(db: AsyncSession, lst: UserList) -> None:
    """Librarian rewards the *owner* of the list, not the contributor who
    added the rows — only the owner's collection grew. ``lists_max_items``
    tracks the peak count across the owner's lists, so re-running the
    check is enough to catch any tier crossing."""
    from services.portal.achievements import (
        BESIDE_WATCHING,
        safe_check_all_achievements,
    )
    await safe_check_all_achievements(db, lst.user_id, source="list_items_added", only=BESIDE_WATCHING)


async def add_items(
    db: AsyncSession, list_id: int, user_id: int, items: list[dict],
) -> dict:
    entries, reason = await brought(db, list_id, user_id, [one for one in map(_entry, items) if one])
    if reason:
        return {"error": reason}
    lst = await held(db, list_id, user_id)
    if isinstance(lst, str):
        return {"error": lst}
    done = await put_in(db, lst, user_id, entries)
    if "error" in done:
        return done
    await db.commit()
    if done["entered"]:
        await _reward(db, lst)
    return {"success": True, "added": len(done["entered"]), "duplicates": done["duplicates"]}


async def remove_items(
    db: AsyncSession, list_id: int, user_id: int,
    items: list[dict] | None = None, item_ids: list[int] | None = None,
) -> dict:
    lst = await held(db, list_id, user_id)
    if isinstance(lst, str):
        return {"error": lst}
    if reason := paced(lst, user_id):
        return {"error": reason}

    named = {(one["tmdb_id"], one["media_type"]) for one in map(_entry, items or ()) if one}
    rows = (await db.scalars(select(UserListItem).where(
        UserListItem.list_id == list_id,
        or_(UserListItem.id.in_(item_ids or ()), tuple_(UserListItem.tmdb_id, UserListItem.media_type).in_(named)),
    ))).all()
    if reason := await take_out(db, lst, user_id, list(rows)):
        return {"error": reason}
    await db.commit()
    return {"success": True, "removed": len(rows)}


async def move_items(
    db: AsyncSession, src_list_id: int, dst_list_id: int,
    user_id: int, item_ids: list[int],
) -> dict:
    if src_list_id == dst_list_id:
        return {"error": "same_list"}
    return await _copy_or_move(
        db, src_list_id, dst_list_id, user_id, item_ids, move=True,
    )


async def copy_items(
    db: AsyncSession, src_list_id: int, dst_list_id: int,
    user_id: int, item_ids: list[int],
) -> dict:
    return await _copy_or_move(
        db, src_list_id, dst_list_id, user_id, item_ids, move=False,
    )


async def _copy_or_move(
    db: AsyncSession, src_list_id: int, dst_list_id: int,
    user_id: int, item_ids: list[int], *, move: bool,
) -> dict:
    src = await db.get(UserList, src_list_id)
    if not src or not await db.get(UserList, dst_list_id):
        return {"error": "not_found"}
    if not await can_view(db, src, user_id):
        return {"error": "forbidden"}
    chosen = select(UserListItem).where(
        UserListItem.list_id == src_list_id, UserListItem.id.in_(item_ids),
    ).order_by(*_AS_ADDED)
    entries, reason = await brought(db, dst_list_id, user_id, [
        {
            "tmdb_id": row.tmdb_id, "media_type": row.media_type,
            "title": row.title, "poster_url": row.poster_url, "year": row.year,
        }
        for row in await db.scalars(chosen)
    ])
    if reason:
        return {"error": reason}

    # Always in the same order: two moves that cross never wait for each other.
    lists: dict[int, UserList] = {}
    for list_id in sorted({dst_list_id, src_list_id} if move else {dst_list_id}):
        lst = await held(db, list_id, user_id)
        if isinstance(lst, str):
            return {"error": lst}
        lists[list_id] = lst
    leaving = []
    if move:
        src = lists[src_list_id]
        if reason := paced(src, user_id):
            return {"error": reason}
        leaving = (await db.scalars(chosen)).all()
        if not all(may_remove(src, row, user_id) for row in leaving):
            return {"error": "forbidden"}
    done = await put_in(db, lists[dst_list_id], user_id, entries, source=src_list_id)
    if "error" in done:
        return done
    if move:
        entered = {(one["tmdb_id"], one["media_type"]) for one in done["entered"]}
        await take_out(db, src, user_id, [row for row in leaving if (row.tmdb_id, row.media_type) in entered])
    await db.commit()
    return {"success": True, "added": len(done["entered"])}


async def copy_list(
    db: AsyncSession, source_id: int, user_id: int,
    new_name: str | None = None,
) -> dict:
    src = await db.get(UserList, source_id)
    if not src or not await can_view(db, src, user_id):
        return {"error": "not_found"}
    if src.privacy == PRIVACY_PRIVATE and src.user_id != user_id:
        return {"error": "forbidden"}

    name = strip_tags_and_trim(new_name or src.name, MAX_NAME_LEN) or src.name
    new_list = UserList(
        user_id=user_id, name=name, description=src.description,
        privacy=PRIVACY_PRIVATE, content_type=src.content_type,
        genres=src.genres,
    )
    db.add(new_list)
    await db.flush()

    # What they do not see stays there.
    items = (await db.execute(
        select(UserListItem).where(UserListItem.list_id == source_id, await shown_to(db, user_id)).order_by(*_AS_ADDED)
    )).scalars().all()
    for row in items:
        db.add(UserListItem(
            list_id=new_list.id,
            tmdb_id=row.tmdb_id, media_type=row.media_type,
            title=row.title, poster_url=row.poster_url, year=row.year,
            added_by_user_id=user_id,
        ))

    await _log(db, new_list.id, user_id, "created",
               extra={"copied_from": source_id})
    await _log(db, source_id, user_id, "copied",
               extra={"copy_list_id": new_list.id})
    # Atomic SQL increment — ``src`` may be a stale identity-map snapshot
    # if a concurrent peer already bumped the counter, so reading it,
    # adding 1, and writing it back would silently drop the peer's update.
    await db.execute(
        update(UserList)
        .where(UserList.id == source_id)
        .values(copy_count=func.coalesce(UserList.copy_count, 0) + 1)
    )
    await db.commit()
    await db.refresh(new_list)
    return {
        "success": True,
        "id": new_list.id,
        "items_copied": len(items),
        "source_owner_id": src.user_id if src.user_id != user_id else None,
        "source_list_id": source_id,
    }
