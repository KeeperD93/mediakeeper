"""Selective Emby import + creation of an administrator's local account.

The import UI is a two-step flow:

1. ``list_unimported_emby_users`` powers the import overlay (admin
   ticks the users they want).
2. ``import_selected_emby_users`` materialises only the selection.

Local account creation lands here too because both flows ultimately
produce a ``User`` + ``UserProfile`` pair with the right ``source`` flag.
"""
from __future__ import annotations

import unicodedata
from typing import Any, Iterable

from sqlalchemy import func, literal, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from core.account_names import fold_account_name
from core.security import (
    EXTERNAL_AUTH_PASSWORD_SENTINEL,
    hash_password,
    is_backoffice_admin,
)
from models.portal.profile import UserProfile
from models.user import User
from models.user_preferences import UserPreference
from services.emby.users import email_from_emby_user, emby_avatar_url, list_emby_users
from services.portal._pseudo_words import generate_pseudo
from services.portal.gdpr_erased import is_erased, load_erased_identities
from services.portal.profiles import resolve_unique_display_name

from .admin_users_audit import record_audit
from .admin_users_constants import (
    ACTION_USER_CREATED,
    ACTION_USER_IMPORTED,
    ROLE_ADMIN,
    ROLE_PRESETS,
    ROLE_VIEWER,
    SOURCE_EMBY,
    SOURCE_LOCAL,
)
from .admin_users_links import release_emby_id


async def _insert_user_or_fetch(db: AsyncSession, username: str) -> User | None:
    """Idempotent ``users`` insert that survives a parallel import.

    Returns the row owning the username after the call, whether it
    already existed or was just created. ``None`` is only returned when
    the row is genuinely missing on a backend that does not support
    ``ON CONFLICT`` (defensive — should never happen in practice).
    """
    dialect_name = db.bind.dialect.name if db.bind is not None else ""
    values = {
        "username": username,
        "hashed_password": hash_password(EXTERNAL_AUTH_PASSWORD_SENTINEL),
        "is_active": True,
        "must_change_password": False,
    }
    if dialect_name == "postgresql":
        await db.execute(
            pg_insert(User).values(**values).on_conflict_do_nothing(
                index_elements=["username"]
            )
        )
    elif dialect_name == "sqlite":
        await db.execute(
            sqlite_insert(User).values(**values).on_conflict_do_nothing(
                index_elements=["username"]
            )
        )
    else:
        try:
            await db.execute(User.__table__.insert().values(**values))
        except IntegrityError:
            await db.rollback()
    return (
        await db.execute(select(User).where(User.username == username))
    ).scalar_one_or_none()


async def _names_already_held(db: AsyncSession) -> set[str]:
    """Every account name, folded the way the import compares names."""
    return {
        fold_account_name(name)
        for name in (await db.execute(select(User.username))).scalars().all()
    }


async def _emby_ids_of_members(db: AsyncSession) -> set[str]:
    """The Emby ids that already have an account. One an older version left on a local
    account does not count: it opens nothing there."""
    return set(await db.scalars(
        select(UserProfile.emby_user_id)
        .where(UserProfile.emby_user_id.is_not(None), UserProfile.source != SOURCE_LOCAL)
    ))


async def _insert_profile_or_skip(db: AsyncSession, **values: Any) -> bool:
    """Idempotent insert that swallows the duplicate ``user_id`` race.

    Returns ``True`` when a new row was inserted, ``False`` when the
    profile already existed (concurrent admin won the race).
    """
    dialect_name = db.bind.dialect.name if db.bind is not None else ""
    if dialect_name == "postgresql":
        result = await db.execute(
            pg_insert(UserProfile).values(**values).on_conflict_do_nothing(
                index_elements=["user_id"]
            )
        )
        return (result.rowcount or 0) > 0
    if dialect_name == "sqlite":
        result = await db.execute(
            sqlite_insert(UserProfile).values(**values).on_conflict_do_nothing(
                index_elements=["user_id"]
            )
        )
        return (result.rowcount or 0) > 0
    try:
        await db.execute(UserProfile.__table__.insert().values(**values))
        return True
    except IntegrityError:
        await db.rollback()
        return False


async def backfill_emby_user_ids(db: AsyncSession) -> dict[str, Any]:
    """Reconcile every Emby profile with its Emby counterpart in one pass:
    stamp ``emby_user_id`` (was empty pre-035) and mirror
    ``Policy.IsDisabled`` into ``emby_is_disabled`` so the list can flag
    upstream-blocked accounts without a per-row Emby round-trip. A local
    account is left out even when an Emby user bears its name: it serves
    administration only and must not be linked."""
    emby_users = await list_emby_users(db)
    if not emby_users:
        return {"error": "no_source"}

    rows = (await db.execute(
        select(UserProfile, User)
        .join(User, User.id == UserProfile.user_id)
        .where(UserProfile.source != SOURCE_LOCAL)
    )).all()

    # Build a lookup that carries the Emby id + the disabled flag.
    by_username: dict[str, dict[str, Any]] = {}
    for eu in emby_users:
        name = (eu.get("Name") or "").lower()
        eid = eu.get("Id") or ""
        if not name or not eid:
            continue
        by_username[name] = {
            "id": eid,
            "is_disabled": bool((eu.get("Policy") or {}).get("IsDisabled")),
            "email": email_from_emby_user(eu),
        }

    updated = 0
    already = 0
    unmatched = 0
    disabled_synced = 0
    emails_synced = 0
    for profile, user in rows:
        match = by_username.get((user.username or "").lower())
        if not match:
            unmatched += 1
            continue
        dirty = False
        if profile.emby_user_id != match["id"]:
            profile.emby_user_id = match["id"]
            dirty = True
        if profile.emby_is_disabled != match["is_disabled"]:
            profile.emby_is_disabled = match["is_disabled"]
            dirty = True
            disabled_synced += 1
        # Fill the email once; never overwrite an admin-entered address.
        if not profile.email and match["email"]:
            profile.email = match["email"]
            dirty = True
            emails_synced += 1
        if dirty:
            db.add(profile)
            updated += 1
        else:
            already += 1
    if updated:
        await db.commit()
    return {
        "ok": True,
        "updated": updated,
        "already_linked": already,
        "unmatched": unmatched,
        "disabled_synced": disabled_synced,
        "emails_synced": emails_synced,
        "total_emby": len(emby_users),
    }


async def list_unimported_emby_users(db: AsyncSession) -> dict[str, Any]:
    """Return the Emby users that have no MediaKeeper account yet and were not erased.

    Match is by lowercase ``Name`` against ``User.username`` and by Emby
    GUID against ``UserProfile.emby_user_id`` so a user that lost their
    account name doesn't get duplicated.
    """
    emby_users = await list_emby_users(db)
    if not emby_users:
        return {"items": [], "total_emby": 0}

    existing_usernames = await _names_already_held(db)
    existing_emby_ids = await _emby_ids_of_members(db)
    erased = await load_erased_identities(db)

    items = []
    for eu in emby_users:
        name = (eu.get("Name") or "").strip()
        emby_id = eu.get("Id") or ""
        if not name:
            continue
        if fold_account_name(name) in existing_usernames:
            continue
        if (emby_id and emby_id in existing_emby_ids) or is_erased(erased, emby_id, name):
            continue
        items.append({
            "emby_user_id": emby_id,
            "username": name,
            "is_administrator": bool((eu.get("Policy") or {}).get("IsAdministrator")),
            "is_disabled": bool((eu.get("Policy") or {}).get("IsDisabled")),
            "last_login_date": eu.get("LastLoginDate"),
            "last_activity_date": eu.get("LastActivityDate"),
            "avatar_url": emby_avatar_url(emby_id),
        })
    items.sort(key=lambda u: u["username"].lower())
    return {"items": items, "total_emby": len(emby_users)}


async def import_selected_emby_users(
    db: AsyncSession,
    *,
    emby_user_ids: Iterable[str],
    admin_user_id: int | None,
    ip: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    """Create MK accounts for the requested subset of Emby users."""
    wanted = {eid for eid in emby_user_ids if eid}
    if not wanted:
        return {"error": "no_target"}

    emby_users = await list_emby_users(db)
    selected = [eu for eu in emby_users if (eu.get("Id") or "") in wanted]
    if not selected:
        return {"error": "not_found"}

    created = 0
    skipped = 0
    skipped_name_taken = 0
    erased = await load_erased_identities(db)
    held = await _names_already_held(db)
    linked = await _emby_ids_of_members(db)
    trace = {"admin_user_id": admin_user_id, "ip": ip, "user_agent": user_agent}
    for eu in selected:
        emby_id = eu.get("Id") or ""
        emby_name = (eu.get("Name") or "").strip()
        if not emby_id or not emby_name or is_erased(erased, emby_id, emby_name):
            skipped += 1
            continue

        # A name an account already holds never gets a second one: two such rows split
        # one person's plays, XP and trophies. The listing hides the name and
        # ``create_local_user`` refuses it, but a listing left open, a parallel import
        # or a direct call still reaches here.
        if fold_account_name(emby_name) in held:
            skipped += 1
            skipped_name_taken += 1
            continue
        # Renamed on Emby, they have an account already.
        if emby_id in linked:
            skipped += 1
            continue
        await release_emby_id(db, emby_id, trace)

        # Idempotent insert — survives a parallel import on the same name.
        user = await _insert_user_or_fetch(db, emby_name)
        if user is None:
            skipped += 1
            continue

        # Store an anonymized pseudo, never the Emby login — public
        # surfaces must not be able to derive it. The raw login stays on
        # ``User.username`` for operators.
        unique_name = await resolve_unique_display_name(
            db, generate_pseudo(user.id, "fr"), exclude_user_id=user.id,
        )
        inserted = await _insert_profile_or_skip(
            db,
            user_id=user.id,
            display_name=unique_name,
            avatar_url=emby_avatar_url(emby_id),
            role=ROLE_VIEWER,
            source=SOURCE_EMBY,
            emby_user_id=emby_id,
            email=email_from_emby_user(eu),
            account_active=False,
            display_name_must_set=True,
        )
        if not inserted:
            # Concurrent admin already materialised the profile.
            skipped += 1
            continue
        # ``UserPreference`` rides the same idempotent contract — a race
        # would just leave a single row, never two.
        try:
            db.add(UserPreference(user_id=user.id))
            await db.flush()
        except IntegrityError:
            await db.rollback()
        await record_audit(
            db,
            target_user_id=user.id,
            action=ACTION_USER_IMPORTED,
            payload={"emby_user_id": emby_id, "username": emby_name},
            commit=False,
            **trace,
        )
        created += 1
        held.add(fold_account_name(emby_name))

    await db.commit()
    return {
        "ok": True,
        "created": created,
        "skipped": skipped,
        "skipped_name_taken": skipped_name_taken,
    }


async def create_local_user(
    db: AsyncSession,
    *,
    username: str,
    password: str,
    display_name: str | None = None,
    email: str | None = None,
    first_name: str | None = None,
    last_name: str | None = None,
    account_active: bool = True,
    admin_user_id: int | None,
    ip: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    """Provision the local account of a MediaKeeper administrator.

    Both sign-ins check a local password only for names listed in
    ``MK_ADMIN_USERS``: any other name would make an account that can never
    sign in. The creating admin knows the password, so it must be changed at
    first sign-in, as after a reset.
    """
    cleaned_username = (username or "").strip()
    if not cleaned_username or len(cleaned_username) < 3:
        return {"error": "invalid_username"}
    if not password or len(password) < 8:
        return {"error": "invalid_password"}
    lowered = cleaned_username.lower()
    # Such names could never sign in: a name pasted in decomposed form never
    # equals the same name typed, and sign-in matches names through the database
    # lower(), which may leave a capital outside A-Z as it is.
    if unicodedata.normalize("NFC", cleaned_username) != cleaned_username:
        return {"error": "username_unmatchable"}
    db_lower = (await db.execute(select(func.lower(literal(cleaned_username))))).scalar_one()
    if db_lower != lowered:
        return {"error": "username_unmatchable"}
    if not is_backoffice_admin(cleaned_username):
        return {"error": "not_admin_name"}

    # Case-insensitive uniqueness: prevent two rows like "Alice" and
    # "alice" that would later cause silent lookup failures during login.
    existing = (await db.execute(
        select(User).where(func.lower(User.username) == lowered)
    )).scalar_one_or_none()
    if existing:
        return {"error": "username_taken"}
    # An Emby password never opens a local account: an Emby user of the same name
    # could then neither sign in nor be imported. Also compared through capitals
    # then small letters, where look-alikes meet ("ſ" and "s", the Kelvin sign and
    # "k"), even mixed in one name. Not checked when Emby cannot be reached (the
    # listing is then empty).
    folded = cleaned_username.upper().lower()
    for emby_user in await list_emby_users(db):
        emby_name = (emby_user.get("Name") or "").strip()
        if emby_name.lower() == lowered or emby_name.upper().lower() == folded:
            return {"error": "username_on_emby"}

    user = User(
        username=cleaned_username,
        hashed_password=hash_password(password),
        is_active=account_active,
        must_change_password=True,
    )
    db.add(user)
    await db.flush()

    unique_name = await resolve_unique_display_name(  # never the login when no pseudo is given
        db, display_name or generate_pseudo(user.id, "fr"), exclude_user_id=user.id,
    )
    profile = UserProfile(
        user_id=user.id,
        display_name=unique_name,
        role=ROLE_ADMIN,
        source=SOURCE_LOCAL,
        account_active=account_active,
        display_name_must_set=not display_name,
        first_name=first_name or None,
        last_name=last_name or None,
        email=email or None,
        **ROLE_PRESETS[ROLE_ADMIN],
    )
    db.add(profile)
    db.add(UserPreference(user_id=user.id))
    await record_audit(
        db,
        admin_user_id=admin_user_id,
        target_user_id=user.id,
        action=ACTION_USER_CREATED,
        payload={"username": cleaned_username, "source": SOURCE_LOCAL, "role": ROLE_ADMIN},
        ip=ip,
        user_agent=user_agent,
        commit=False,
    )
    await db.commit()
    await db.refresh(profile)
    return {"ok": True, "profile_id": profile.id, "user_id": user.id}
