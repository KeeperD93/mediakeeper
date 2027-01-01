"""Read-path for user lists: get single list, user lists, public lists + serialization."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import ColumnElement, and_, func, not_, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from core.pagination import decode_cursor, encode_cursor
from models.portal.profile import UserProfile
from models.portal.social import (
    PRIVACY_COLLABORATIVE,
    PRIVACY_PUBLIC_READONLY,
    UserList,
    UserListContributor,
    UserListItem,
)
from services.portal._display_name import public_display_name, staff_badge
from services.portal._leaderboard_helpers import UNNAMED
from services.portal.account_state import is_open
from services.portal.adult_in_lists import shown_to
from services.portal.lists import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    _contributor_row,
    can_view,
    may_remove,
    refusal,
)
from services.portal.media_title_localize import localize_titles

# Sentinel: lets a batched caller hand _serialize_list ready values
# (including a legitimate None / 0 / empty) and skip its per-list queries.
_UNSET = object()


_SORT_MAP = {
    "added_desc": UserListItem.added_at.desc(),
    "added_asc": UserListItem.added_at.asc(),
    "tmdb_asc": UserListItem.tmdb_id.asc(),
    "tmdb_desc": UserListItem.tmdb_id.desc(),
}


async def get_list(
    db: AsyncSession, list_id: int, user_id: int,
    *, include_items: bool = True,
    sort: str = "added_desc",
    page: int = 1, page_size: int = DEFAULT_PAGE_SIZE,
    lang: str = "fr", locale: str = "fr",
) -> dict:
    lst = await db.get(UserList, list_id)
    if not lst or not await can_view(db, lst, user_id):
        return {"error": "not_found"}

    # Who takes part comes with the first page of titles, not again with each.
    serialized = await _serialize_list(db, lst, user_id, lightweight=page > 1, lang=lang)
    if include_items:
        seen = await shown_to(db, user_id)
        items, total = await _paginated_items(
            db, lst, user_id, seen, editable=serialized["can_add"], sort=sort, page=page, page_size=page_size,
        )
        if lst.user_id == user_id:
            await _say_who_added(db, list_id, items, user_id, lang)
        for item in items:
            del item["by"]
        serialized["items"] = await localize_titles(db, items, locale)
        serialized["items_total"] = total
        # Said to whoever reads it, or a title just added would seem lost.
        serialized["items_hidden"] = await _held_by(db, list_id, not_(seen))
        serialized["items_page"] = page
        serialized["items_page_size"] = page_size
    return serialized


async def get_user_lists(
    db: AsyncSession, user_id: int, *,
    include_contributed: bool = True, lang: str = "fr",
) -> list[dict]:
    """Owner lists, plus those the user is a contributor to, but for one made private since
    or that they were taken off."""
    owned = (await db.execute(
        select(UserList)
        .where(UserList.user_id == user_id, UserList.is_deleted.is_(False))
        .order_by(UserList.sort_order, UserList.id)
    )).scalars().all()

    contrib_rows: list[UserList] = []
    if include_contributed:
        q = (
            select(UserList)
            .join(UserListContributor, UserListContributor.list_id == UserList.id)
            .where(
                UserListContributor.user_id == user_id,
                UserListContributor.muted.is_(False),
                UserList.is_deleted.is_(False),
                UserList.privacy.in_((PRIVACY_PUBLIC_READONLY, PRIVACY_COLLABORATIVE)),
            )
            .order_by(UserList.updated_at.desc(), UserList.id.desc())
        )
        contrib_rows = (await db.execute(q)).scalars().all()

    once = {lst.id: lst for lst in [*owned, *contrib_rows]}
    return await _serialize_lists_batch(db, list(once.values()), user_id, lang=lang)


async def get_public_lists(
    db: AsyncSession, user_id: int, *,
    limit: int = 50, cursor: str | None = None, lang: str = "fr",
) -> dict:
    # Exclude lists whose owner has been soft-deleted or deactivated:
    # the owner row survives but their identifying surfaces (pseudo,
    # avatar, profile) are gated everywhere else. Public list browsing
    # must honour that boundary instead of leaking ``owner_username``.
    base = select(UserList).where(
        UserList.privacy.in_((PRIVACY_PUBLIC_READONLY, PRIVACY_COLLABORATIVE)),
        UserList.is_deleted.is_(False),
        is_open(UserList.user_id),
    )
    return await _paginate_lists_by_activity(
        db, base, user_id, limit=limit, cursor=cursor, lang=lang
    )


async def get_moderation_lists(
    db: AsyncSession, user_id: int, *,
    limit: int = 50, cursor: str | None = None, lang: str = "fr",
) -> dict:
    """Admin moderation view: every public/collaborative list PLUS any
    soft-deleted list (including private ones) — so the admin can restore or
    hard-delete them. An active private list stays out of the feed; only its
    soft-deleted state surfaces it for recovery. Owner display falls back to
    the anonymous alias for a deactivated/purged owner via ``_serialize_list``."""
    base = select(UserList).where(
        or_(
            UserList.privacy.in_((PRIVACY_PUBLIC_READONLY, PRIVACY_COLLABORATIVE)),
            UserList.is_deleted.is_(True),
        )
    )
    return await _paginate_lists_by_activity(
        db, base, user_id, limit=limit, cursor=cursor, lang=lang, count_hidden=True,
    )


async def _paginate_lists_by_activity(
    db: AsyncSession, base, user_id: int, *,
    limit: int, cursor: str | None, lang: str = "fr", count_hidden: bool = False,
) -> dict:
    """Keyset-paginate a list query by ``(updated_at, id)`` descending.

    ``updated_at`` is mutable (bumped on edit/copy), so a plain offset window
    drifts when a row is re-sorted between two pages. The cursor carries both
    the activity timestamp and the id, giving a total order with no duplicate
    or skipped rows at "load more".
    """
    total = (await db.execute(
        select(func.count()).select_from(base.subquery())
    )).scalar() or 0
    q = base
    decoded = decode_cursor(cursor) if cursor else None
    c_updated = None
    if decoded and decoded.get("updated_at"):
        try:
            c_updated = datetime.fromisoformat(decoded["updated_at"])
        except (TypeError, ValueError):
            c_updated = None  # forged/malformed cursor → ignore, serve from the top
    if c_updated is not None and decoded.get("id") is not None:
        q = q.where(or_(
            UserList.updated_at < c_updated,
            and_(UserList.updated_at == c_updated, UserList.id < decoded["id"]),
        ))
    rows = (await db.execute(
        q.order_by(UserList.updated_at.desc(), UserList.id.desc()).limit(limit)
    )).scalars().all()
    items = await _serialize_lists_batch(db, rows, user_id, lang=lang, count_hidden=count_hidden)
    has_more = len(rows) >= limit
    next_cursor = (
        encode_cursor({"updated_at": rows[-1].updated_at.isoformat(), "id": rows[-1].id})
        if has_more and rows and rows[-1].updated_at
        else None
    )
    return {"items": items, "total": int(total), "next_cursor": next_cursor, "has_more": has_more}


async def _serialize_lists_batch(
    db: AsyncSession, rows, user_id: int, *, lang: str = "fr", count_hidden: bool = False,
) -> list[dict]:
    """Serialize a page of lists with batched lookups so the feed costs a
    constant 6 queries (what the viewer sees of the titles, counts, owners, preview
    posters, the viewer's own standing) instead of as many per row. Single-list /
    per-user callers keep the per-list path. ``count_hidden``: whoever moderates is told
    how many titles a list holds, whatever they see of them, as its owner always is."""
    if not rows:
        return []
    list_ids = [lst.id for lst in rows]
    owner_ids = {lst.user_id for lst in rows}
    seen = await shown_to(db, user_id)

    counts = {
        list_id: (held, visible) for list_id, held, visible in await db.execute(
            select(UserListItem.list_id, func.count(UserListItem.id), func.count(UserListItem.id).filter(seen))
            .where(UserListItem.list_id.in_(list_ids))
            .group_by(UserListItem.list_id)
        )
    }

    owners = {
        uid: (name, must_set, role)
        for uid, name, must_set, role in (await db.execute(
            select(
                UserProfile.user_id,
                UserProfile.display_name,
                UserProfile.display_name_must_set,
                UserProfile.role,
            ).where(
                UserProfile.user_id.in_(owner_ids),
                UserProfile.account_active.is_(True),
                UserProfile.deleted_at.is_(None),
            )
        )).all()
    }

    shut_out = await _shut_out_of(db, list_ids, user_id)

    # Top-4 posters per list in a single window-function pass, ordered so
    # the per-list slice keeps the added_at-desc order of the per-list query.
    rn = func.row_number().over(
        partition_by=UserListItem.list_id,
        order_by=UserListItem.added_at.desc(),
    ).label("rn")
    poster_sub = (
        select(UserListItem.list_id, UserListItem.poster_url, rn)
        .where(UserListItem.list_id.in_(list_ids), UserListItem.poster_url.isnot(None), seen)
        .subquery()
    )
    posters: dict[int, list[str]] = {}
    for lid, purl in (await db.execute(
        select(poster_sub.c.list_id, poster_sub.c.poster_url)
        .where(poster_sub.c.rn <= 4)
        .order_by(poster_sub.c.list_id, poster_sub.c.rn)
    )).all():
        posters.setdefault(lid, []).append(purl)

    return [
        await _serialize_list(
            db, lst, user_id, lightweight=True, lang=lang,
            count=counts.get(lst.id, (0, 0))[0 if count_hidden or lst.user_id == user_id else 1],
            owner=owners.get(lst.user_id),
            posters=posters.get(lst.id, []),
            shut_out=lst.id in shut_out,
        )
        for lst in rows
    ]


async def _shut_out_of(db: AsyncSession, list_ids: list[int], user_id: int) -> set[int]:
    """Of these lists, the ones whose owner no longer takes titles from this person."""
    return set((await db.scalars(
        select(UserListContributor.list_id).where(
            UserListContributor.list_id.in_(list_ids),
            UserListContributor.user_id == user_id,
            UserListContributor.muted.is_(True),
        )
    )).all())


async def _serialize_list(
    db: AsyncSession, lst: UserList, user_id: int,
    *, lightweight: bool = False, lang: str = "fr",
    count=_UNSET, owner=_UNSET, posters=_UNSET, shut_out=_UNSET,
) -> dict:
    # count / owner / posters / shut_out are queried per-list, unless a batched caller
    # (the public + moderation feeds) prefetched them for the whole page to
    # avoid the 3-queries-per-row N+1.
    seen = await shown_to(db, user_id) if count is _UNSET or posters is _UNSET else true()
    if count is _UNSET:
        count = await _held_by(db, lst.id, true() if lst.user_id == user_id else seen)
    # Privacy boundary: expose the owner's chosen portal pseudo or the
    # localized anonymous alias — never the raw Emby ``User.username``.
    # Gate on ``account_active``/``deleted_at`` so a soft-deleted or purged
    # owner yields no row and folds into the anonymous alias (the pseudo
    # comes back if the account is later restored).
    if owner is _UNSET:
        owner = (await db.execute(
            select(
                UserProfile.display_name,
                UserProfile.display_name_must_set,
                UserProfile.role,
            )
            .where(
                UserProfile.user_id == lst.user_id,
                UserProfile.account_active.is_(True),
                UserProfile.deleted_at.is_(None),
            )
        )).first()
    owner_display_name, owner_must_set, owner_role = (
        owner if owner else (None, True, None)
    )
    if posters is _UNSET:
        posters = (await db.execute(
            select(UserListItem.poster_url)
            .where(UserListItem.list_id == lst.id, UserListItem.poster_url.isnot(None), seen)
            .order_by(UserListItem.added_at.desc())
            .limit(4)
        )).scalars().all()
    if shut_out is _UNSET:
        shut_out = bool(await _shut_out_of(db, [lst.id], user_id))
    is_owner = lst.user_id == user_id
    base = {
        "id": lst.id,
        "owner_id": lst.user_id,
        "owner_username": public_display_name(
            owner_display_name, owner_must_set, lst.user_id, lang,
        ),
        "owner_badge": staff_badge(owner_role),
        "is_owner": is_owner,
        "can_add": refusal(lst, user_id, shut_out=bool(shut_out)) is None,
        "name": lst.name,
        "description": lst.description,
        "privacy": lst.privacy,
        "content_type": lst.content_type,
        "genres": lst.genres or [],
        "item_count": count,
        "preview_posters": list(posters),
        "copy_count": lst.copy_count or 0,
        "owner_muted": lst.owner_muted,
        "is_deleted": lst.is_deleted,
        "created_at": lst.created_at.isoformat() if lst.created_at else None,
        "updated_at": lst.updated_at.isoformat() if lst.updated_at else None,
    }
    if not lightweight:
        # Late import to avoid circular dependency with lists_admin.
        from services.portal.lists_admin import count_contributors, get_contributors
        base["contributors"] = await get_contributors(
            db, lst.id, viewer_id=user_id, for_owner=is_owner, lang=lang,
        )
        base["contributors_total"] = await count_contributors(db, lst.id, for_owner=is_owner)
        own = await _contributor_row(db, lst.id, user_id)
        base["takes_part"] = own is not None and not own.muted
    return base


async def _held_by(db: AsyncSession, list_id: int, which: ColumnElement[bool]) -> int:
    """How many of these titles a list holds."""
    return await db.scalar(select(func.count(UserListItem.id)).where(UserListItem.list_id == list_id, which)) or 0


async def _say_who_added(
    db: AsyncSession, list_id: int, items: list[dict], owner_id: int, lang: str,
) -> None:
    """On the titles the others put in, for the owner who looks after the list: their name, none
    for a private profile or a closed one, and their row, which tells two nameless ones apart."""
    others = {item["by"] for item in items} - {owner_id, None}
    known = {
        user_id: {"id": row_id, "username": None if unnamed else public_display_name(name, must_set, user_id, lang)}
        for user_id, name, must_set, unnamed, row_id in await db.execute(
            select(
                UserProfile.user_id, UserProfile.display_name, UserProfile.display_name_must_set, UNNAMED,
                UserListContributor.id,
            )
            .outerjoin(UserListContributor, and_(
                UserListContributor.user_id == UserProfile.user_id, UserListContributor.list_id == list_id,
            ))
            .where(UserProfile.user_id.in_(others))
        )
    } if others else {}
    for item in items:
        if item["by"] in others:
            item["added_by"] = known.get(item["by"], {"id": None, "username": None})


async def _paginated_items(
    db: AsyncSession, lst: UserList, user_id: int, seen: ColumnElement[bool], *, editable: bool,
    sort: str, page: int, page_size: int,
) -> tuple[list[dict], int]:
    order = _SORT_MAP.get(sort, _SORT_MAP["added_desc"])
    page = max(page, 1)
    page_size = max(1, min(page_size, MAX_PAGE_SIZE))
    total = await _held_by(db, lst.id, seen)
    rows = (await db.execute(
        select(UserListItem)
        .where(UserListItem.list_id == lst.id, seen)
        .order_by(order)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )).scalars().all()
    return [
        {
            "id": r.id,
            "tmdb_id": r.tmdb_id,
            "media_type": r.media_type,
            "title": r.title,
            "poster_url": r.poster_url,
            "year": r.year,
            "can_remove": editable and may_remove(lst, r, user_id),
            "by": r.added_by_user_id,
            "added_at": r.added_at.isoformat() if r.added_at else None,
        }
        for r in rows
    ], total
