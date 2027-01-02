"""User lists core — access control, rate limiting, audit log, list CRUD.

Items, bulk operations, copy, export, contributors and admin moderation
live in ``lists_items`` and ``lists_admin`` — this module keeps the
primitives the other two layers build on.

Privacy model:
- ``private``          — only the owner sees and edits.
- ``public_readonly``  — anyone can view and copy, only the owner edits.
- ``collaborative``    — anyone can view, copy and add. Adding a first title
                         makes them a contributor, who takes out their own
                         titles only; the owner takes out any, and shuts a
                         contributor out or lets them back in.
Once the account of the owner is closed, only the contributors still see it.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.social import (
    UserList, UserListContributor, UserListHistory, UserListItem,
    VALID_PRIVACY, VALID_CONTENT_TYPES,
    PRIVACY_PRIVATE, PRIVACY_PUBLIC_READONLY, PRIVACY_COLLABORATIVE,
)
from services.portal import strip_tags_and_trim
from services.portal.account_state import is_open

logger = logging.getLogger("mediakeeper.portal.lists")

MAX_NAME_LEN = 200
MAX_DESCRIPTION_LEN = 1000
MAX_ITEMS_PER_LIST = 5000
# Of one person in the list of somebody else, and as much always left to its owner.
MAX_ITEMS_PER_CONTRIBUTOR = 500
# At once in the list of somebody else: TMDB is asked for each.
MAX_ITEMS_PER_GESTURE = 20
MAX_CONTRIBUTORS_SHOWN = 100
MAX_GENRES = 20
MAX_GENRE_CHARS = 60
DEFAULT_PAGE_SIZE = 100
MAX_PAGE_SIZE = 500
COLLAB_EDIT_WINDOW_SECONDS = 60
COLLAB_EDIT_MAX_PER_WINDOW = 30


# ── Validation helpers ──

def _normalize_privacy(raw: str | None) -> str:
    if raw in VALID_PRIVACY:
        return raw
    return PRIVACY_PRIVATE


def _normalize_content_type(raw: str | None) -> str:
    if raw in VALID_CONTENT_TYPES:
        return raw
    return "mixed"


def _normalize_genres(raw: Any) -> list[str] | None:
    if not raw or not isinstance(raw, list):
        return None
    cleaned = [str(g).strip().lower()[:MAX_GENRE_CHARS] for g in raw[:MAX_GENRES] if str(g).strip()]
    return cleaned or None


# ── Access control ──

async def _contributor_row(
    db: AsyncSession, list_id: int, user_id: int,
) -> UserListContributor | None:
    result = await db.execute(
        select(UserListContributor).where(
            UserListContributor.list_id == list_id,
            UserListContributor.user_id == user_id,
        )
    )
    return result.scalar_one_or_none()


async def lock_list(db: AsyncSession, list_id: int) -> UserList | None:
    """The list, held until the commit: what several people write to it goes one after the other."""
    return await db.get(UserList, list_id, with_for_update=True, populate_existing=True)


async def can_view(db: AsyncSession, lst: UserList, user_id: int) -> bool:
    if lst.is_deleted:
        return False
    if lst.user_id == user_id:
        return True
    if lst.privacy not in (PRIVACY_PUBLIC_READONLY, PRIVACY_COLLABORATIVE):
        return False
    if await db.scalar(select(is_open(lst.user_id))):
        return True
    contributor = await _contributor_row(db, lst.id, user_id)
    return contributor is not None and not contributor.muted


def refusal(lst: UserList, user_id: int, *, shut_out: bool) -> str | None:
    """Why this person may not add to a list they can open; ``None`` when they may."""
    if lst.is_deleted:
        return "list_deleted"
    if lst.user_id != user_id and lst.privacy != PRIVACY_COLLABORATIVE:
        return "forbidden"
    # Its owner can no longer look after it: nobody adds to it meanwhile.
    if lst.owner_muted:
        return "owner_muted"
    return "contributor_muted" if shut_out else None


async def can_edit_items(
    db: AsyncSession, lst: UserList, user_id: int,
) -> tuple[bool, str | None]:
    contributor = await _contributor_row(db, lst.id, user_id)
    reason = refusal(lst, user_id, shut_out=contributor is not None and contributor.muted)
    if reason is None and not await can_view(db, lst, user_id):
        reason = "not_found"
    return reason is None, reason


def may_remove(lst: UserList, item: UserListItem, user_id: int) -> bool:
    """Of those who may edit the list: its owner takes out any title, the others their own."""
    return user_id in (lst.user_id, item.added_by_user_id)


async def can_manage(lst: UserList, user_id: int) -> bool:
    """Only the owner (un-muted, not soft-deleted) can rename / change privacy / delete."""
    return lst.user_id == user_id and not lst.owner_muted and not lst.is_deleted


# ── Rate limiting (in-memory, per-process) ──

_rl_bucket: dict[int, list[datetime]] = {}


def _rate_limited(user_id: int) -> bool:
    """Counted for all the lists of the others together: one by one, there would be no end to it."""
    now = datetime.now(timezone.utc)
    key = user_id
    cutoff = now - timedelta(seconds=COLLAB_EDIT_WINDOW_SECONDS)
    bucket = [t for t in _rl_bucket.get(key, []) if t > cutoff]
    if len(bucket) >= COLLAB_EDIT_MAX_PER_WINDOW:
        _rl_bucket[key] = bucket
        return True
    bucket.append(now)
    _rl_bucket[key] = bucket
    return False


# ── Audit log ──

async def _log(
    db: AsyncSession, list_id: int, user_id: int | None, action: str,
    *, tmdb_id: int | None = None, media_type: str | None = None,
    title: str | None = None, extra: dict | None = None,
) -> None:
    db.add(UserListHistory(
        list_id=list_id, user_id=user_id, action=action,
        tmdb_id=tmdb_id, media_type=media_type, title=title, extra=extra,
    ))


# ── CRUD ──

async def create_list(db: AsyncSession, user_id: int, data: dict) -> dict:
    name = strip_tags_and_trim(data.get("name", ""), MAX_NAME_LEN)
    if not name:
        return {"error": "name_required"}
    lst = UserList(
        user_id=user_id,
        name=name,
        description=strip_tags_and_trim(data.get("description", ""), MAX_DESCRIPTION_LEN) or None,
        privacy=_normalize_privacy(data.get("privacy")),
        content_type=_normalize_content_type(data.get("content_type")),
        genres=_normalize_genres(data.get("genres")),
    )
    db.add(lst)
    await db.flush()
    await _log(db, lst.id, user_id, "created",
               extra={"privacy": lst.privacy, "content_type": lst.content_type})
    await db.commit()
    await db.refresh(lst)
    list_id = lst.id  # a failed check below expires ``lst``
    # Curator family is gated on the count of public lists; trigger so the
    # Bronze tier unlocks immediately on the first eligible list.
    from services.portal.achievements import (
        BESIDE_WATCHING,
        safe_check_all_achievements,
    )
    await safe_check_all_achievements(db, user_id, source="list_created", only=BESIDE_WATCHING)
    return {"success": True, "id": list_id}


async def update_list(
    db: AsyncSession, list_id: int, user_id: int, data: dict,
) -> dict:
    lst = await lock_list(db, list_id)
    if not lst:
        return {"error": "not_found"}
    if not await can_manage(lst, user_id):
        return {"error": "forbidden"}

    changes: dict[str, Any] = {}
    if "name" in data:
        new_name = strip_tags_and_trim(data["name"], MAX_NAME_LEN)
        if new_name and new_name != lst.name:
            changes["name"] = {"from": lst.name, "to": new_name}
            lst.name = new_name
    if "description" in data:
        new_desc = strip_tags_and_trim(data["description"], MAX_DESCRIPTION_LEN) or None
        if new_desc != lst.description:
            changes["description"] = True
            lst.description = new_desc
    if "privacy" in data:
        new_privacy = _normalize_privacy(data["privacy"])
        if new_privacy != lst.privacy:
            changes["privacy"] = {"from": lst.privacy, "to": new_privacy}
            if lst.privacy == PRIVACY_PRIVATE:
                # What was done while nobody else saw it is not read by those who come back.
                await db.execute(
                    update(UserListContributor).where(UserListContributor.list_id == lst.id)
                    .values(added_at=datetime.now(timezone.utc))
                )
            lst.privacy = new_privacy
    if "content_type" in data:
        new_ct = _normalize_content_type(data["content_type"])
        if new_ct != lst.content_type:
            changes["content_type"] = {"from": lst.content_type, "to": new_ct}
            lst.content_type = new_ct
    if "genres" in data:
        new_genres = _normalize_genres(data["genres"])
        if new_genres != lst.genres:
            changes["genres"] = True
            lst.genres = new_genres

    if changes:
        await _log(db, lst.id, user_id, "updated", extra=changes)
        await db.commit()
        # A privacy flip can promote a private list into the curator count
        # (or demote it back). Re-run the check so the count stays in sync
        # with what the family actually rewards.
        if "privacy" in changes:
            from services.portal.achievements import (
                BESIDE_WATCHING,
                safe_check_all_achievements,
            )
            await safe_check_all_achievements(
                db, user_id, source="list_privacy_changed", only=BESIDE_WATCHING,
            )
    return {"success": True, "id": list_id, "changes": list(changes.keys())}


async def delete_list(db: AsyncSession, list_id: int, user_id: int) -> dict:
    """Soft-delete (admin can undo via lists_admin.admin_undelete)."""
    lst = await db.get(UserList, list_id)
    if not lst or lst.is_deleted:
        return {"error": "not_found"}
    if not await can_manage(lst, user_id):
        return {"error": "forbidden"}
    lst.is_deleted = True
    lst.deleted_at = datetime.now(timezone.utc)
    await _log(db, lst.id, user_id, "deleted")
    await db.commit()
    return {"success": True}


# Read-path helpers live in ``lists_query`` to keep this module under the
# 300-line ceiling; see ``get_list``, ``get_user_lists``, ``get_public_lists``.
