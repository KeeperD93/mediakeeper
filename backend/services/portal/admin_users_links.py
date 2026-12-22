"""The Emby user each member is linked to, as an administrator sees it and changes it.

Whoever signs in as the linked Emby user opens the account: two live members never share
one, and a link leaves an account only on an administrator's say.
"""
from collections import Counter
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.account_names import fold_account_name
from models.portal.profile import UserProfile
from models.portal.push_subscription import PushSubscription
from models.user import User
from services.emby.users import email_from_emby_user, emby_avatar_url, list_emby_users
from services.portal.emby_links import link_refusal, lock_emby_links
from services.portal.gdpr_erased import is_erased, load_erased_identities

from .admin_users_audit import record_audit
from .admin_users_constants import (
    ACTION_USER_EMBY_LINK_CHANGED,
    ERR_EMBY_USER_NOT_FOUND,
    ERR_LINK_HELD,
    ERR_NO_EMBY_USERS,
    ERR_PROFILE_NOT_FOUND,
    SOURCE_LOCAL,
)
from .admin_users_serialize import now_utc


async def _emby_users(db: AsyncSession) -> dict[str, dict[str, Any]]:
    """The media server's users by id, empty when it gives none."""
    return {user["Id"]: user for user in await list_emby_users(db) if user.get("Id") and user.get("Name")}


def _is_disabled(emby_user: dict[str, Any]) -> bool:
    return bool((emby_user.get("Policy") or {}).get("IsDisabled"))


async def _holders(db: AsyncSession, emby_user_id: str | None = None) -> dict[str, dict[str, Any]]:
    """The account each Emby id leads to, or this one alone. ``live``: a member, who keeps it
    to themselves. An account switched off, or a local one an older version linked, gives it
    up."""
    held = UserProfile.emby_user_id == emby_user_id if emby_user_id else UserProfile.emby_user_id.is_not(None)
    rows = await db.execute(
        select(
            UserProfile.id, UserProfile.emby_user_id, UserProfile.source, User.username, User.is_active,
        )
        .join(User, User.id == UserProfile.user_id)
        .where(held)
        .order_by(UserProfile.id)
    )
    holders: dict[str, dict[str, Any]] = {}
    for row in rows:
        live = row.is_active and row.source != SOURCE_LOCAL
        if live or row.emby_user_id not in holders:
            holders[row.emby_user_id] = {"profile_id": row.id, "username": row.username, "live": live}
    return holders


async def list_emby_accounts(db: AsyncSession) -> dict[str, Any]:
    """The Emby users an account can be linked to, and who holds each. Someone erased at
    their request is left out, as from the import."""
    emby_users = await _emby_users(db)
    if not emby_users:
        return {"error": ERR_NO_EMBY_USERS}
    erased = await load_erased_identities(db)
    holders = await _holders(db)
    items = [
        {
            "emby_user_id": emby_id,
            "username": user["Name"],
            "is_disabled": _is_disabled(user),
            "avatar_url": emby_avatar_url(emby_id),
            "holder": holders.get(emby_id),
        }
        for emby_id, user in emby_users.items()
        if not is_erased(erased, emby_id, user["Name"])
    ]
    return {"items": sorted(items, key=lambda item: item["username"].lower())}


async def release_emby_id(db: AsyncSession, emby_user_id: str, trace: dict[str, Any]) -> None:
    """Take an Emby id off the accounts that hold it, before it goes to another: left on one
    switched off, it would still refuse that person at sign-in."""
    held = await db.scalars(select(UserProfile).where(UserProfile.emby_user_id == emby_user_id))
    for profile in held.all():
        profile.emby_user_id = None
        await record_audit(
            db, target_user_id=profile.user_id, action=ACTION_USER_EMBY_LINK_CHANGED, commit=False, **trace,
        )


def _mirror(profile: UserProfile, emby_user: dict[str, Any]) -> Counter:
    """Bring the account in line with the Emby user it is linked to: whether they are blocked
    there, and their email when it has none. Counts what changed."""
    changed = Counter()
    if profile.emby_is_disabled != _is_disabled(emby_user):
        profile.emby_is_disabled = _is_disabled(emby_user)
        changed["disabled_synced"] += 1
    if not profile.email and (email := email_from_emby_user(emby_user)):
        profile.email = email
        changed["emails_synced"] += 1
    return changed


async def _give(
    db: AsyncSession, profile: UserProfile, user: User, emby_user: dict[str, Any], trace: dict[str, Any],
) -> Counter:
    """Link the account to this Emby user. It may change hands: whoever came in as the
    former one is signed out, and their devices stop getting its notifications."""
    emby_user_id, previous = emby_user["Id"], profile.emby_user_id
    if not profile.avatar_url or profile.avatar_url == emby_avatar_url(previous):
        profile.avatar_url = emby_avatar_url(emby_user_id)
    profile.emby_user_id = emby_user_id
    changed = _mirror(profile, emby_user)
    if previous:
        await db.execute(delete(PushSubscription).where(PushSubscription.user_id == user.id))
        # Only on an account in use: on one never let in, the date would have the sign-in
        # page confirm its password (``emby_auth``).
        if user.is_active and profile.account_active:
            profile.tokens_invalidated_at = user.tokens_invalidated_at = now_utc()
    await record_audit(
        db, target_user_id=user.id, action=ACTION_USER_EMBY_LINK_CHANGED,
        payload={
            "emby_user_id": emby_user_id, "emby_username": emby_user["Name"], "replaced": bool(previous),
        },
        commit=False, **trace,
    )
    return changed


async def _link_chosen(
    db: AsyncSession, profile_id: int, emby_user: dict[str, Any] | None, erased: frozenset[str],
    trace: dict[str, Any],
) -> str | None:
    """Make one link an administrator chose, or say why it may not be."""
    if emby_user is None:
        return ERR_EMBY_USER_NOT_FOUND
    row = (await db.execute(
        select(UserProfile, User).join(User, User.id == UserProfile.user_id).where(UserProfile.id == profile_id)
    )).first()
    if row is None:
        return ERR_PROFILE_NOT_FOUND
    profile, user = row
    emby_user_id = emby_user["Id"]
    if refusal := link_refusal(profile, erased, emby_user_id, emby_user["Name"]):
        return refusal
    if profile.emby_user_id == emby_user_id:
        return None
    holder = (await _holders(db, emby_user_id)).get(emby_user_id)
    if holder and holder["live"]:
        return ERR_LINK_HELD
    await release_emby_id(db, emby_user_id, trace)
    await _give(db, profile, user, emby_user, trace)
    return None


async def link_emby_accounts(
    db: AsyncSession, links: list[tuple[int, str]], *, admin_user_id: int | None,
    ip: str | None = None, user_agent: str | None = None,
) -> dict[str, Any]:
    """Link each account to the Emby user chosen for it. One refused leaves the others."""
    emby_users = await _emby_users(db)
    if not emby_users:
        return {"error": ERR_NO_EMBY_USERS}
    await lock_emby_links(db)
    erased = await load_erased_identities(db)
    trace = {"admin_user_id": admin_user_id, "ip": ip, "user_agent": user_agent}
    refused = []
    for profile_id, emby_user_id in links:
        error = await _link_chosen(db, profile_id, emby_users.get(emby_user_id), erased, trace)
        if error:
            refused.append({"profile_id": profile_id, "error": error})
    await db.commit()
    return {"ok": True, "linked": len(links) - len(refused), "refused": refused}


def _to_settle(
    profile: UserProfile, user: User, namesake: dict[str, Any], linked: dict[str, Any] | None,
    holder: dict[str, Any] | None,
) -> dict[str, Any]:
    """A link the sync leaves to the administrator, with what they need to judge it."""
    return {
        "profile_id": profile.id,
        "username": user.username,
        "emby_user_id": namesake["Id"],
        "emby_username": namesake["Name"],
        # Today's link: gone from the media server, or leading to this other user.
        "gone": bool(profile.emby_user_id and not linked),
        "linked_to": linked["Name"] if linked else None,
        "holder": holder,
    }


async def sync_emby_links(
    db: AsyncSession, *, admin_user_id: int | None, ip: str | None = None, user_agent: str | None = None,
) -> dict[str, Any]:
    """Match every member with their Emby user. A local account serves administration only: it
    is left out even when an Emby user bears its name.

    An empty link is filled by name. One already there never changes here: when it leads
    nowhere any more, or to someone who no longer bears the member's name, the Emby user who
    does is reported under ``changes`` (``link_emby_accounts`` makes the ones chosen)."""
    emby_users = await _emby_users(db)
    if not emby_users:
        return {"error": ERR_NO_EMBY_USERS}
    await lock_emby_links(db)
    erased = await load_erased_identities(db)
    by_name = {
        fold_account_name(emby_user["Name"]): emby_user for emby_user in emby_users.values()
        if not is_erased(erased, emby_user["Id"], emby_user["Name"])
    }
    holders = await _holders(db)
    trace = {"admin_user_id": admin_user_id, "ip": ip, "user_agent": user_agent}
    counts: Counter = Counter()
    changes = []
    members = await db.execute(
        select(UserProfile, User)
        .join(User, User.id == UserProfile.user_id)
        .where(UserProfile.source != SOURCE_LOCAL, UserProfile.deleted_at.is_(None))
        .order_by(User.username)
    )
    for profile, user in members.all():
        linked = emby_users.get(profile.emby_user_id)
        namesake = by_name.get(fold_account_name(user.username))
        holder = holders.get(namesake["Id"]) if namesake else None
        if linked:
            mirrored = _mirror(profile, linked)
            counts.update(mirrored)
            counts["updated" if mirrored else "already_linked"] += 1
            if namesake and namesake is not linked and not (holder and holder["live"]):
                changes.append(_to_settle(profile, user, namesake, linked, holder))
        elif not namesake:
            counts["unmatched"] += 1
        elif profile.emby_user_id or holder:
            changes.append(_to_settle(profile, user, namesake, linked, holder))
        else:
            counts.update(await _give(db, profile, user, namesake, trace))
            counts["updated"] += 1
            holders[namesake["Id"]] = {"profile_id": profile.id, "username": user.username, "live": user.is_active}
    await db.commit()
    return {
        "ok": True,
        **{key: counts[key] for key in ("updated", "already_linked", "unmatched", "disabled_synced", "emails_synced")},
        "total_emby": len(emby_users),
        "changes": changes,
    }
