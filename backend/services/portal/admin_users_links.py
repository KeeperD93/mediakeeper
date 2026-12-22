"""The Emby user each member is linked to, as an administrator sees it and changes it.

Whoever signs in as the linked Emby user opens the account: two members in service never
share one, and a link leaves an account only on an administrator's say.
"""
from collections import Counter
from typing import Any

from sqlalchemy import or_
from sqlalchemy.ext.asyncio import AsyncSession

from core.account_names import fold_account_name
from models.portal.profile import UserProfile
from services.emby.users import emby_avatar_url, list_emby_users
from services.portal.account_state import (
    has_its_own_password,
    in_service,
    opens_by_link,
)
from services.portal.emby_links import (
    link_refusal,
    links_seen_changing,
    name_is_enough,
)
from services.portal.gdpr_erased import is_erased, load_erased_identities

from .admin_users_constants import (
    ACCOUNT_NEVER_ACTIVATED,
    ERR_EMBY_USER_NOT_FOUND,
    ERR_LINK_HELD,
    ERR_NO_EMBY_USERS,
    ERR_PROFILE_NOT_FOUND,
)
from .emby_link_holders import (
    Account,
    free_emby_user,
    give_link,
    is_disabled,
    load_accounts,
    lock_links_of,
    mirror,
    others_on,
)


async def _emby_users(db: AsyncSession) -> dict[str, dict[str, Any]]:
    """The media server's users by id, empty when it gives none."""
    return {user["Id"]: user for user in await list_emby_users(db) if user.get("Id") and user.get("Name")}


def _is_linked(account: Account | None, emby_user_id: str) -> bool:
    return (
        account is not None
        and account.profile.emby_user_id == emby_user_id
        and opens_by_link(account.profile, account.user.username)
    )


def _in_the_way(accounts: list[Account], emby_user_id: str, account: Account | None) -> dict[str, Any]:
    """What linking this account to this Emby user meets: the member who keeps it (``holder``),
    or the accounts that would lose it. An account already linked to it may have it for itself."""
    others = others_on(accounts, emby_user_id, account)
    shared = _is_linked(account, emby_user_id)
    holder = None if shared else next((other for other in others if other.keeps_its_link), None)
    return {
        "holder": holder and holder.described(),
        "releases": [] if holder else [other.described() for other in others],
    }


async def list_emby_accounts(db: AsyncSession, profile_id: int | None = None) -> dict[str, Any]:
    """The Emby users this account can be linked to, and who stands in the way. Someone erased
    at their request is left out, as from the import."""
    emby_users = await _emby_users(db)
    if not emby_users:
        return {"error": ERR_NO_EMBY_USERS}
    erased = await load_erased_identities(db)
    accounts = await load_accounts(db)
    account = next((each for each in accounts if each.profile.id == profile_id), None)
    items = [
        {
            "emby_user_id": emby_id,
            "username": user["Name"],
            "is_disabled": is_disabled(user),
            "avatar_url": emby_avatar_url(emby_id),
            "current": _is_linked(account, emby_id),
            **_in_the_way(accounts, emby_id, account),
        }
        for emby_id, user in emby_users.items()
        if not is_erased(erased, emby_id, user["Name"])
    ]
    return {"items": sorted(items, key=lambda item: item["username"].lower())}


async def _link_chosen(
    db: AsyncSession, accounts: list[Account], profile_id: int, emby_user: dict[str, Any] | None,
    erased: frozenset[str], trace: dict[str, Any],
) -> str | None:
    """Make one link an administrator chose, or say why it may not be."""
    if emby_user is None:
        return ERR_EMBY_USER_NOT_FOUND
    account = next((each for each in accounts if each.profile.id == profile_id), None)
    if account is None:
        return ERR_PROFILE_NOT_FOUND
    emby_user_id = emby_user["Id"]
    if refusal := link_refusal(account.profile, account.user, erased, emby_user_id, emby_user["Name"]):
        return refusal
    if _in_the_way(accounts, emby_user_id, account)["holder"]:
        return ERR_LINK_HELD
    await free_emby_user(db, accounts, emby_user_id, account, trace)
    if _is_linked(account, emby_user_id):
        mirror(account.profile, emby_user)
    else:
        await give_link(db, account, emby_user, trace)
    return None


async def link_emby_accounts(
    db: AsyncSession, links: list[tuple[int, str]], *, admin_user_id: int | None,
    ip: str | None = None, user_agent: str | None = None,
) -> dict[str, Any]:
    """Link each account to the Emby user chosen for it. One refused leaves the others."""
    emby_users = await _emby_users(db)
    if not emby_users:
        return {"error": ERR_NO_EMBY_USERS}
    await lock_links_of(db, or_(
        UserProfile.id.in_({profile_id for profile_id, _ in links}),
        UserProfile.emby_user_id.in_({emby_user_id for _, emby_user_id in links}),
    ))
    erased = await load_erased_identities(db)
    accounts = await load_accounts(db)
    trace = {"admin_user_id": admin_user_id, "ip": ip, "user_agent": user_agent}
    refused = []
    for profile_id, emby_user_id in links:
        error = await _link_chosen(db, accounts, profile_id, emby_users.get(emby_user_id), erased, trace)
        if error:
            refused.append({"profile_id": profile_id, "error": error})
    await db.commit()
    return {"ok": True, "linked": len(links) - len(refused), "refused": refused}


def _was_reinstalled(accounts: list[Account], emby_users: dict[str, dict[str, Any]]) -> bool:
    """Whether every link died at once, as when Emby is reinstalled: a single one tells
    nothing. An account the collector or the import made since does not count."""
    linked = [account for account in accounts if account.profile.emby_user_id]
    if any(
        account.profile.emby_user_id in emby_users and account.state != ACCOUNT_NEVER_ACTIVATED
        for account in linked
    ):
        return False
    return sum(in_service(account.profile, account.user) for account in linked) > 1


def _to_settle(
    accounts: list[Account], account: Account, emby_user: dict[str, Any], linked: dict[str, Any] | None,
    reinstalled: bool,
) -> dict[str, Any]:
    """A link the sync leaves to the administrator, with what they need to judge it. ``linked``
    is the Emby user who opens the account today."""
    met = _in_the_way(accounts, emby_user["Id"], account)
    gone = bool(account.profile.emby_user_id) and not linked and account.profile.emby_user_id != emby_user["Id"]
    return {
        **account.described(),
        "emby_user_id": emby_user["Id"],
        "emby_username": emby_user["Name"],
        "gone": gone,
        "linked_to": linked["Name"] if linked else None,
        "shared": linked is emby_user,
        **met,
        # Ticked from the start: anything else than a reinstall may be a namesake.
        "preselected": (
            reinstalled and gone and in_service(account.profile, account.user)
            and not met["holder"] and not met["releases"]
        ),
    }


async def sync_emby_links(
    db: AsyncSession, *, admin_user_id: int | None, ip: str | None = None, user_agent: str | None = None,
) -> dict[str, Any]:
    """Match every member with their Emby user. A local account of the backoffice has its own
    password: it is left out even when an Emby user bears its name.

    An empty link is filled by name (``name_is_enough``). One already there never changes
    here. ``changes`` lists what waits for the administrator, ``link_emby_accounts`` making the
    ones chosen: a link that leads nowhere any more, one whose Emby user no longer bears the
    member's name while another does, one that several accounts share."""
    emby_users = await _emby_users(db)
    if not emby_users:
        return {"error": ERR_NO_EMBY_USERS}
    await lock_links_of(db)
    erased = await load_erased_identities(db)
    offered = {
        emby_id: emby_user for emby_id, emby_user in emby_users.items()
        if not is_erased(erased, emby_id, emby_user["Name"])
    }
    by_name = {fold_account_name(emby_user["Name"]): emby_user for emby_user in offered.values()}
    accounts = await load_accounts(db)
    seen_changing = await links_seen_changing(db)
    reinstalled = _was_reinstalled(accounts, emby_users)
    trace = {"admin_user_id": admin_user_id, "ip": ip, "user_agent": user_agent}
    counts: Counter = Counter()
    changes = []
    for account in accounts:
        profile, user = account.profile, account.user
        if profile.deleted_at or has_its_own_password(profile, user.username):
            continue
        linked = emby_users.get(profile.emby_user_id) if opens_by_link(profile, user.username) else None
        namesake = by_name.get(fold_account_name(user.username))
        if linked:
            mirrored = mirror(profile, linked)
            counts.update(mirrored)
            counts["updated" if mirrored else "already_linked"] += 1
            shared = others_on(accounts, linked["Id"], account)
            emby_user = linked if shared else namesake
            if account.keeps_its_link and (shared or (
                namesake and namesake is not linked
                and not _in_the_way(accounts, namesake["Id"], account)["holder"]
            )):
                changes.append(_to_settle(accounts, account, emby_user, linked, reinstalled))
            continue
        # On a local administrator, an id from an older version waits for a confirmation too.
        emby_user = offered.get(profile.emby_user_id) or namesake
        met = emby_user and _in_the_way(accounts, emby_user["Id"], account)
        if not emby_user or (met["holder"] and not in_service(profile, user)):
            counts["unmatched"] += 1
        elif not met["holder"] and not met["releases"] and name_is_enough(
            profile, user, seen_changing, erased, emby_user["Id"], emby_user["Name"],
        ):
            counts.update(await give_link(db, account, emby_user, trace))
            counts["updated"] += 1
        else:
            changes.append(_to_settle(accounts, account, emby_user, None, reinstalled))
    await db.commit()
    return {
        "ok": True,
        **{key: counts[key] for key in ("updated", "already_linked", "unmatched", "disabled_synced", "emails_synced")},
        "total_emby": len(emby_users),
        "changes": changes,
    }
