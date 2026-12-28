"""List contributors, history, export, and admin moderation."""
from __future__ import annotations

import csv
import io
import json
import logging
import re

from sqlalchemy import ColumnElement, and_, case, delete, func, not_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.csv_safe import safe_csv_row
from models.portal.profile import UserProfile
from models.portal.social import (
    PRIVACY_COLLABORATIVE,
    UserList,
    UserListContributor,
    UserListHistory,
    UserListItem,
)
from models.user import User
from services.portal._display_name import public_display_name, staff_badge
from services.portal._leaderboard_helpers import IS_CLOSED, UNNAMED
from services.portal._rank_tiers import tier_for_level
from services.portal.adult_in_lists import shown_to
from services.portal.avatars import resolve_avatar_url
from services.portal.lists import (
    MAX_CONTRIBUTORS_SHOWN,
    _contributor_row,
    _log,
    can_manage,
    can_view,
    lock_list,
)
from services.portal.lists_entry import take_out
from services.portal.media_title_localize import localize_titles
from services.portal.mk_events_utils import is_invitable

logger = logging.getLogger("mediakeeper.portal.lists_admin")


# ── Contributors ──

async def add_contributor(
    db: AsyncSession, list_id: int, owner_id: int, target_user_id: int,
) -> dict:
    lst = await lock_list(db, list_id)
    if not lst or not await can_manage(lst, owner_id):
        return {"error": "forbidden"}
    if lst.privacy != PRIVACY_COLLABORATIVE:
        return {"error": "not_collaborative"}
    if target_user_id == owner_id:
        return {"error": "owner_implicit"}

    # The panel shows who they are: nobody the member may not ask to an event either. Asked
    # first: "already there" would tell which private profile stands behind a nameless row.
    if not await is_invitable(db, target_user_id):
        return {"error": "user_not_found"}
    if await _contributor_row(db, list_id, target_user_id):
        return {"success": True, "already": True}

    db.add(UserListContributor(list_id=list_id, user_id=target_user_id))
    await _log(db, list_id, owner_id, "contributor_added",
               extra={"target_user_id": target_user_id})
    await db.commit()
    return {"success": True}


async def shut_contributor_out(
    db: AsyncSession, list_id: int, owner_id: int, contributor_id: int, *, out: bool,
    with_titles: bool = False,
) -> dict:
    """The owner takes a contributor off the list, with what they put there or not, or lets
    them back in. Their row stays: without it, adding a title would be enough to come back."""
    lst = await lock_list(db, list_id)
    if not lst or not await can_manage(lst, owner_id):
        return {"error": "forbidden"}
    row = await db.get(UserListContributor, contributor_id)
    if not row or row.list_id != list_id:
        return {"error": "contributor_gone"}
    if row.muted != out:
        row.muted = out
        await _log(db, list_id, owner_id, "contributor_removed" if out else "contributor_added",
                   extra={"target_user_id": row.user_id})
    titles = await _titles_of(db, list_id, row.user_id) if out and with_titles else []
    await take_out(db, lst, owner_id, titles)
    await db.commit()
    return {"success": True, "removed": len(titles)}


async def leave_list(db: AsyncSession, list_id: int, user_id: int) -> dict:
    """A contributor goes, and their titles with them, even from a list that takes no more.
    Whoever was taken off it is out already, and leaving would let them come back."""
    lst = await lock_list(db, list_id)
    row = await _contributor_row(db, list_id, user_id)
    if not lst or not row or row.muted:
        return {"error": "not_found"}
    titles = await _titles_of(db, list_id, user_id)
    await take_out(db, lst, user_id, titles)
    await db.execute(delete(UserListContributor).where(UserListContributor.id == row.id))
    await db.commit()
    return {"success": True, "removed": len(titles)}


async def _titles_of(db: AsyncSession, list_id: int, user_id: int) -> list[UserListItem]:
    return list((await db.scalars(select(UserListItem).where(
        UserListItem.list_id == list_id, UserListItem.added_by_user_id == user_id,
    ))).all())


# Neither deactivated nor deleted.
_OPEN_ACCOUNT = and_(User.is_active.is_(True), UserProfile.account_active.is_(True), UserProfile.deleted_at.is_(None))


def _shown(list_id: int, for_owner: bool) -> list[ColumnElement[bool]]:
    """Of the contributors of a list, joined to their account and profile, those this viewer sees.
    The owner sees them all: their titles are still there, to look after."""
    on_it = [UserListContributor.list_id == list_id]
    return on_it if for_owner else [*on_it, UserListContributor.muted.is_(False), _OPEN_ACCOUNT]


async def count_contributors(db: AsyncSession, list_id: int, *, for_owner: bool = False) -> int:
    return await db.scalar(
        select(func.count(UserListContributor.id))
        .join(User, User.id == UserListContributor.user_id)
        .join(UserProfile, UserProfile.user_id == UserListContributor.user_id)
        .where(*_shown(list_id, for_owner))
    ) or 0


async def get_contributors(
    db: AsyncSession, list_id: int, *, viewer_id: int | None = None, for_owner: bool = False,
    lang: str = "fr",
) -> list[dict]:
    # Inner-join UserProfile and gate on account_active / deleted_at so a
    # soft-deleted contributor disappears from the panel. The contributor
    # row stays in DB (un-mute, history audit) and re-appears as soon as
    # the account is restored — only the surfaced pseudo is hidden.
    #
    # Privacy boundary: expose the contributor's chosen
    # portal pseudo or the localized anonymous alias — never the raw
    # Emby ``User.username``, joined here only for the gate on
    # ``is_active``. No admin caller reuses this function
    # today (audited 2026-05-12); admin moderation paths must keep
    # raw fields by querying directly.
    #
    # A private profile stays without a name, but for themselves: a pseudo
    # drawn from their number would give them away. Those shut out only show
    # to the owner, who may let them back in. The last to come first.
    rows = (await db.execute(
        select(
            UserListContributor,
            UserProfile.display_name,
            UserProfile.display_name_must_set,
            UserProfile.avatar_url,
            UserProfile.avatar_custom_path,
            UserProfile.level,
            UserProfile.role,
            or_(UNNAMED, not_(_OPEN_ACCOUNT)),
        )
        .join(User, User.id == UserListContributor.user_id)
        .join(UserProfile, UserProfile.user_id == UserListContributor.user_id)
        .where(*_shown(list_id, for_owner))
        .order_by(UserListContributor.added_at.desc(), UserListContributor.id.desc())
        .limit(MAX_CONTRIBUTORS_SHOWN)
    )).all()
    out = []
    for c, display_name, must_set, avatar_url, avatar_custom_path, level, role, unnamed in rows:
        row = {
            "id": c.id, "muted": c.muted,
            "added_at": c.added_at.isoformat() if c.added_at else None,
        }
        if unnamed and c.user_id != viewer_id:
            row |= dict.fromkeys(("user_id", "username", "badge", "avatar_url", "level", "tier"))
        else:
            row |= {
                "user_id": c.user_id,
                "username": public_display_name(display_name, must_set, c.user_id, lang),
                "badge": staff_badge(role),
                "avatar_url": resolve_avatar_url(avatar_url, avatar_custom_path),
                "level": level or 1,
                "tier": tier_for_level(level or 1),
            }
        out.append(row)
    return out


# ── History ──

async def get_history(
    db: AsyncSession, list_id: int, user_id: int, *,
    limit: int = 100, lang: str = "fr", locale: str = "fr",
) -> list[dict]:
    """Return audit log entries for a list — restricted to the owner
    and named contributors. ``can_view`` is too permissive here: it
    grants ``public_readonly`` viewers access, but the history reveals
    *who* added or removed *which* item, which is contributor metadata
    rather than published content.

    A contributor reads what went in and out since they take part: what the
    list was called, or held, while it was private is its owner's business.

    Privacy boundary (mirrors ``get_contributors``): surface each actor's
    chosen portal pseudo or the localized anonymous alias — never the raw
    Emby ``User.username`` — and no name at all for a closed one, or a private one but its owner."""
    lst = await db.get(UserList, list_id)
    if not lst or not await can_view(db, lst, user_id):
        return []
    is_owner = lst.user_id == user_id
    readable = [UserListHistory.list_id == list_id, await shown_to(db, user_id, UserListHistory)]
    if not is_owner:
        contributor = await _contributor_row(db, list_id, user_id)
        if contributor is None or contributor.muted:
            return []
        readable += [
            UserListHistory.action.in_(("added", "removed")),
            UserListHistory.created_at >= contributor.added_at,
        ]
    rows = (await db.execute(
        select(
            UserListHistory,
            UserProfile.display_name,
            UserProfile.display_name_must_set,
            UserProfile.role,
            # A list bears the name of its owner, private or not.
            case((UserListHistory.user_id == lst.user_id, IS_CLOSED), else_=UNNAMED),
        )
        .outerjoin(UserProfile, UserProfile.user_id == UserListHistory.user_id)
        .where(*readable)
        .order_by(UserListHistory.created_at.desc())
        .limit(min(limit, 500))
    )).all()
    items = []
    for h, display_name, must_set, role, private in rows:
        unnamed = bool(private) and h.user_id != user_id
        named = h.user_id is not None and not unnamed
        items.append({
            "id": h.id, "action": h.action,
            "tmdb_id": h.tmdb_id, "media_type": h.media_type,
            "title": h.title,
            "user_id": h.user_id if named else None,
            "username": public_display_name(display_name, must_set, h.user_id, lang) if named else None,
            "badge": staff_badge(role) if named else None,
            "unnamed": unnamed,
            "created_at": h.created_at.isoformat() if h.created_at else None,
        })
    return await localize_titles(db, items, locale)


# ── Export ──

_FILENAME_UNSAFE = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')


def _safe_filename(name: str | None, max_len: int = 80) -> str:
    """Strip filesystem-unsafe chars and collapse whitespace; empty-safe."""
    if not name:
        return ""
    cleaned = _FILENAME_UNSAFE.sub(" ", name).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned[:max_len].strip(" .")


async def export_list(
    db: AsyncSession, list_id: int, user_id: int, fmt: str = "json",
    locale: str = "fr",
) -> dict | None:
    lst = await db.get(UserList, list_id)
    if not lst or not await can_view(db, lst, user_id):
        return None
    items = (await db.execute(
        select(UserListItem)
        .where(UserListItem.list_id == list_id, await shown_to(db, user_id))
        .order_by(UserListItem.added_at)
    )).scalars().all()

    if fmt == "csv":
        rows = await localize_titles(db, [
            {
                "tmdb_id": r.tmdb_id, "media_type": r.media_type,
                "title": r.title or "",
                "year": r.year,
                "added_at": r.added_at.isoformat() if r.added_at else "",
            }
            for r in items
        ], locale)
        buf = io.StringIO()
        # BOM so Excel opens UTF-8 titles correctly.
        buf.write("\ufeff")
        writer = csv.writer(buf)
        writer.writerow(["title", "year", "added_at"])
        for row in rows:
            writer.writerow(safe_csv_row([
                row["title"],
                row["year"] if row["year"] else "",
                row["added_at"],
            ]))
        return {
            "content": buf.getvalue(),
            "mime": "text/csv; charset=utf-8",
            "filename": f"{_safe_filename(lst.name) or f'list-{list_id}'}.csv",
        }

    payload = {
        "list": {
            "id": lst.id, "name": lst.name,
            "privacy": lst.privacy, "content_type": lst.content_type,
            "genres": lst.genres or [],
            "description": lst.description,
            "created_at": lst.created_at.isoformat() if lst.created_at else None,
        },
        "items": [
            {
                "tmdb_id": row.tmdb_id,
                "media_type": row.media_type,
                "added_at": row.added_at.isoformat() if row.added_at else None,
            }
            for row in items
        ],
    }
    return {
        "content": json.dumps(payload, ensure_ascii=False, indent=2),
        "mime": "application/json",
        "filename": f"{_safe_filename(lst.name) or f'list-{list_id}'}.json",
    }


# ── Admin moderation ──

async def admin_undelete(
    db: AsyncSession, list_id: int, admin_id: int,
) -> dict:
    lst = await db.get(UserList, list_id)
    if not lst or not lst.is_deleted:
        return {"error": "not_found"}
    lst.is_deleted = False
    lst.deleted_at = None
    await _log(db, list_id, admin_id, "admin_undeleted")
    await db.commit()
    return {"success": True}


async def admin_hard_delete(
    db: AsyncSession, list_id: int, admin_id: int,
) -> dict:
    lst = await db.get(UserList, list_id)
    if not lst:
        return {"error": "not_found"}
    await db.execute(delete(UserList).where(UserList.id == list_id))
    await db.commit()
    logger.info("[LIST] Admin hard-deleted list %s (by user %s)", list_id, admin_id)
    return {"success": True}


async def admin_mute_owner(
    db: AsyncSession, list_id: int, admin_id: int, muted: bool,
) -> dict:
    lst = await lock_list(db, list_id)
    if not lst:
        return {"error": "not_found"}
    lst.owner_muted = muted
    await _log(db, list_id, admin_id, "owner_muted" if muted else "owner_unmuted")
    await db.commit()
    return {"success": True, "muted": muted}


async def admin_mute_contributor(
    db: AsyncSession, list_id: int, target_user_id: int,
    admin_id: int, muted: bool,
) -> dict:
    await lock_list(db, list_id)
    row = await _contributor_row(db, list_id, target_user_id)
    if not row:
        return {"error": "not_found"}
    row.muted = muted
    await _log(
        db, list_id, admin_id,
        "contributor_muted" if muted else "contributor_unmuted",
        extra={"target_user_id": target_user_id},
    )
    await db.commit()
    return {"success": True, "muted": muted}
