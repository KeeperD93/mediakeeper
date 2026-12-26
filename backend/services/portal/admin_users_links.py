"""The Emby user each member is linked to, as an administrator sees it and changes it.

Whoever signs in as the linked Emby user opens the account: two members in service never
share one, and a link leaves an account only on an administrator's say.
"""
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import or_
from sqlalchemy.ext.asyncio import AsyncSession

from core.account_names import fold_account_name
from models.portal.profile import UserProfile
from services.emby.users import emby_avatar_url, list_emby_users
from services.portal import daily_digest_cache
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
from services.portal.erased_plays import note_plays_left
from services.portal.gdpr_erased import is_erased, load_erased_identities
from services.portal.playback_owner import load_bearers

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
    """Who would lose this Emby user to this account: the members in service who keep it
    (``holders``) until an administrator takes it from them by name, and the others
    (``releases``). An account already linked to it may have it for itself."""
    others = others_on(accounts, emby_user_id, account)
    shared = _is_linked(account, emby_user_id)
    holders = [] if shared else [other for other in others if other.keeps_its_link]
    return {
        "holders": [other.described() for other in holders],
        "releases": [other.described() for other in others if other not in holders],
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
    db: AsyncSession, accounts: list[Account], emby_users: dict[str, dict[str, Any]], profile_id: int,
    emby_user_id: str, taken_from: frozenset[int], erased: frozenset[str], trace: dict[str, Any],
) -> str | None:
    """Make one link an administrator chose, or say why it may not be."""
    emby_user = emby_users.get(emby_user_id)
    if emby_user is None:
        return ERR_EMBY_USER_NOT_FOUND
    account = next((each for each in accounts if each.profile.id == profile_id), None)
    if account is None:
        return ERR_PROFILE_NOT_FOUND
    if refusal := link_refusal(account.profile, account.user, erased, emby_user_id, emby_user["Name"]):
        return refusal
    holders = _in_the_way(accounts, emby_user_id, account)["holders"]
    if any(holder["profile_id"] not in taken_from for holder in holders):
        return ERR_LINK_HELD
    await free_emby_user(db, accounts, emby_user, account, trace)
    if _is_linked(account, emby_user_id):
        mirror(account.profile, emby_user)
    else:
        await give_link(db, account, emby_user, trace, emby_users.get(account.profile.emby_user_id))
    return None


async def link_emby_accounts(
    db: AsyncSession, links: list[tuple[int, str]], *, taken_from: Iterable[int] = (),
    admin_user_id: int | None, ip: str | None = None, user_agent: str | None = None,
) -> dict[str, Any]:
    """Link each account to the Emby user chosen for it. One refused leaves the others.

    ``taken_from``: the profiles in service the administrator was told would lose theirs, and
    be signed out. Held by anybody else by now, an Emby user stays where it is."""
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
    borne = await load_bearers(db)
    refused = []
    for profile_id, emby_user_id in links:
        error = await _link_chosen(
            db, accounts, emby_users, profile_id, emby_user_id, frozenset(taken_from), erased, trace,
        )
        if error:
            refused.append({"profile_id": profile_id, "error": error})
    await note_plays_left(db, borne, admin_user_id=admin_user_id)
    await db.commit()
    daily_digest_cache.clear_cache()  # the podiums show the pictures
    return {"ok": True, "linked": len(links) - len(refused), "refused": refused}


@dataclass(frozen=True, slots=True)
class _Namesake:
    """The Emby user who bears an account's name. ``certain``: neither side has another whose
    name is the same but for its capitals."""
    emby_user: dict[str, Any]
    certain: bool


def _namesakes(accounts: list[Account], offered: dict[str, dict[str, Any]]) -> dict[int, _Namesake]:
    """By profile id. Of several Emby users alike, the one spelled like the account."""
    alike = defaultdict(list)
    for emby_user in offered.values():
        alike[fold_account_name(emby_user["Name"])].append(emby_user)
    bearers = Counter(fold_account_name(account.user.username) for account in accounts)
    found = {}
    for account in accounts:
        username = account.user.username
        name = fold_account_name(username)
        if candidates := alike.get(name):
            spelled_alike = next((each for each in candidates if each["Name"] == username), candidates[0])
            found[account.profile.id] = _Namesake(spelled_alike, len(candidates) == bearers[name] == 1)
    return found


def _was_reinstalled(
    accounts: list[Account], emby_users: dict[str, dict[str, Any]], namesakes: dict[int, _Namesake],
) -> bool:
    """Whether every link died at once and Emby knows the members again, under other ids: a
    single one may as well have left, a newcomer bearing their name since. An account the
    collector or the import made since does not count."""
    if any(
        account.profile.emby_user_id in emby_users and account.state != ACCOUNT_NEVER_ACTIVATED
        for account in accounts
    ):
        return False
    known_again = {
        account.profile.emby_user_id for account in accounts
        if account.keeps_its_link and (namesake := namesakes.get(account.profile.id)) and namesake.certain
    }
    return len(known_again) > 1


def _belongs_to_another(accounts: list[Account], account: Account, emby_user_id: str) -> bool:
    """Whether the Emby user of an account nobody enters is the one a member in service comes in
    as. Copied to it, "not blocked on Emby" would have the end of its access block that member."""
    return not account.keeps_its_link and any(
        other.keeps_its_link for other in others_on(accounts, emby_user_id, account)
    )


def _in_doubt(
    accounts: list[Account], account: Account, linked: dict[str, Any], namesake: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Why a link that opens the account today is brought up all the same: its Emby user, when
    another account shares them, or whoever bears the account's name now that they no longer do."""
    if not account.keeps_its_link:
        return None
    if others_on(accounts, linked["Id"], account):
        return linked
    renamed = fold_account_name(linked["Name"]) != fold_account_name(account.user.username)
    if namesake and renamed and not _in_the_way(accounts, namesake["Id"], account)["holders"]:
        return namesake
    return None


def _to_settle(
    accounts: list[Account], account: Account, emby_user: dict[str, Any], linked: dict[str, Any] | None,
    preselectable: bool,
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
            preselectable and gone and in_service(account.profile, account.user)
            and not met["holders"] and not met["releases"]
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
    accounts = await load_accounts(db)
    namesakes = _namesakes(accounts, offered)
    seen_changing = await links_seen_changing(db)
    reinstalled = _was_reinstalled(accounts, emby_users, namesakes)
    trace = {"admin_user_id": admin_user_id, "ip": ip, "user_agent": user_agent}
    borne = await load_bearers(db)
    counts: Counter = Counter()
    changes = []
    for account in accounts:
        profile, user = account.profile, account.user
        if profile.deleted_at or has_its_own_password(profile, user.username):
            continue
        linked = emby_users.get(profile.emby_user_id) if opens_by_link(profile, user.username) else None
        found = namesakes.get(profile.id)
        namesake, certain = (found.emby_user, found.certain) if found else (None, False)
        if linked:
            mirrored = {} if _belongs_to_another(accounts, account, linked["Id"]) else mirror(profile, linked)
            counts.update(mirrored)
            counts["updated" if mirrored else "already_linked"] += 1
            if doubtful := _in_doubt(accounts, account, linked, namesake):
                changes.append(_to_settle(accounts, account, doubtful, linked, preselectable=False))
            continue
        # On a local administrator, an id from an older version waits for a confirmation too.
        emby_user = offered.get(profile.emby_user_id) or namesake
        if not emby_user:
            counts["unmatched"] += 1
            continue
        met = _in_the_way(accounts, emby_user["Id"], account)
        if met["holders"] and not in_service(profile, user):
            counts["unmatched"] += 1
        elif certain and not met["holders"] and not met["releases"] and name_is_enough(
            profile, user, seen_changing, erased, emby_user["Id"], emby_user["Name"],
        ):
            counts.update(await give_link(db, account, emby_user, trace))
            counts["updated"] += 1
        else:
            changes.append(_to_settle(accounts, account, emby_user, None, reinstalled and certain))
    await note_plays_left(db, borne, admin_user_id=admin_user_id)
    await db.commit()
    daily_digest_cache.clear_cache()  # the podiums show the pictures
    return {
        "ok": True,
        **{key: counts[key] for key in ("updated", "already_linked", "unmatched", "disabled_synced", "emails_synced")},
        "total_emby": len(emby_users),
        "changes": changes,
    }
