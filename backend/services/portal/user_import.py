"""
Lazily provision MediaKeeper accounts for Emby users.

``authenticate_emby_user`` refuses any login whose ``User`` row doesn't
already exist, so accounts must be created up front. The playback
collector calls ``ensure_user_for_emby_session`` when it observes an
Emby user watching content, creating an inactive profile so XP and
trophies accumulate before that user ever signs in.

Provisioned profiles default to:
- ``account_active = False``  — admin must activate them explicitly
- ``role = "viewer"``          — no privilege by default
- avatar mirrored from Emby    — for the admin UI
"""
import logging

from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from core.account_names import fold_account_name
from core.security import external_auth_password_hash
from models.portal.profile import UserProfile
from models.user import User
from models.user_preferences import UserPreference
from services.account_lookup import account_named, names_taken
from services.emby.users import emby_avatar_url
from services.portal._pseudo_words import generate_pseudo
from services.portal.admin_users_constants import ROLE_VIEWER, SOURCE_EMBY
from services.portal.emby_links import (
    hold_link,
    links_seen_changing,
    lock_emby_links,
    name_is_enough,
)
from services.portal.gdpr_erased import is_erased, load_erased_identities
from services.portal.playback_owner import Holding, holding_of
from services.portal.profiles import resolve_unique_display_name
from services.portal.xp import EARNING_ACCOUNT

logger = logging.getLogger("mediakeeper.portal.user_import")


async def find_account_for_emby_user(
    db: AsyncSession, *, emby_username: str, emby_user_id: str | None,
) -> User | None:
    """Resolve the account whose own plays include a row of this Emby identity, or
    ``None`` when the row belongs to no account at all.

    Case for case the mirror of :func:`playback_owner.played_by`, so the watch time is
    credited to the account whose trophies read the play — and to nobody when the play
    is nobody's:

    - one holder for the id: it takes the row, whatever name is on it;
    - two live profiles sharing the id: only the holder whose own login is the name on
      the row, and nobody when neither of them carries it — the clause then reads that
      row for neither, so paying either would credit a play it cannot see;
    - an id no profile holds, as after the media server was reinstalled, or no id at
      all: the login decides, each one claiming the rows that bear its name.

    Several accounts can hold one GUID without splitting it (an old deactivated one and
    a newer one, say): the account that may earn comes first, so the watch time is
    credited to the account the player actually uses. Logins that differ only by case
    are ordered too, never counted: this answers with one account or with none, never
    with an error."""
    # Trimmed here, where every caller passes: the collector, which provisions the name,
    # and the watch-XP recalculation, which must answer the same account for the same
    # play — a name the media server spells with spaces belongs to the account without.
    emby_username = (emby_username or "").strip()
    named = func.lower(User.username) == func.lower(emby_username)
    holding = await holding_of(db, emby_user_id) if emby_user_id else Holding.NOBODY
    if holding is not Holding.NOBODY:
        held = (
            select(User)
            .join(UserProfile, UserProfile.user_id == User.id)
            .where(UserProfile.emby_user_id == emby_user_id)
        )
        if holding is Holding.SEVERAL:
            held = held.where(named)
        return (await db.execute(
            held.order_by(
                case((EARNING_ACCOUNT, 0), else_=1),
                UserProfile.account_active.desc(),
                User.id.asc(),
            ).limit(1)
        )).scalars().first()
    return (await db.execute(
        select(User).where(named).order_by(User.id.asc()).limit(1)
    )).scalars().first()


async def _stands_beside_another(db: AsyncSession, emby_username: str, emby_user_id: str | None) -> bool:
    """Whether a new account would share its Emby id or its name with one already there, once
    ``find_account_for_emby_user`` found none for the play.

    By id, that lookup answered for every account ``playback_owner.played_by`` lets read such a
    play, so a new one would earn from plays it can never see; and it would hand back an
    identity erased under another Emby name, which ``gdpr_erased._remember_identity`` records
    by id only while no live profile still holds it. Locked: an administrator may be linking
    this very user to a member.

    By name, that lookup leaves the capitals and the accents to the database, and the two would
    be twins. The very same name can only have come meanwhile: the unique key settles it."""
    if emby_user_id:
        await lock_emby_links(db)
        if await holding_of(db, emby_user_id) is not Holding.NOBODY:
            return True
    very_same = select(User.id).where(User.username == emby_username)
    return fold_account_name(emby_username) in await names_taken(db) and not await db.scalar(very_same)


async def ensure_user_for_emby_session(
    db: AsyncSession,
    *,
    emby_username: str,
    emby_user_id: str | None = None,
) -> User | None:
    """Lazily provision a MediaKeeper account for an Emby user we observe
    watching content. Used by the playback collector so XP and trophies
    accumulate even if the admin never ran the manual import — the user
    can sign in later and find their progress already stamped.

    Created users land with ``account_active=False`` (the admin still has
    to flip the switch to allow portal login) and ``must_set=True`` so
    the first-login modal asks them for a real display name. Returns the
    user row, or ``None`` when the input is malformed, when the person was
    erased at their request, or when another account already has the Emby id or
    a twin of the name — such a play is nobody's and pays nobody.
    """
    # The name arrives as the media server spells it. Its surrounding spaces never become
    # an account's own: such a name cannot be typed at sign-in, and it would read as free
    # to the import, which would then open a second account for the same person.
    emby_username = (emby_username or "").strip()
    if not emby_username:
        return None

    existing = await find_account_for_emby_user(
        db, emby_username=emby_username, emby_user_id=emby_user_id,
    )
    if existing:
        if emby_user_id:
            profile = (await db.execute(
                select(UserProfile).where(UserProfile.user_id == existing.id)
            )).scalar_one_or_none()
            # The link opens the account: an empty one is filled by the rule sign-in follows.
            # The play itself stays where ``played_by`` reads it.
            if (
                profile and not profile.emby_user_id and not profile.deleted_at
                and await account_named(db, emby_username) is existing
                and name_is_enough(
                    profile, existing, await links_seen_changing(db, existing.id),
                    await load_erased_identities(db), emby_user_id, emby_username,
                )
            ):
                if await hold_link(db, profile, existing, emby_user_id, emby_username):
                    profile.avatar_url = profile.avatar_url or emby_avatar_url(emby_user_id)
                await db.commit()
        return existing

    if is_erased(await load_erased_identities(db), emby_user_id, emby_username):
        logger.info("[USER_IMPORT] no account for an identity erased at its request")
        return None

    hashed_password = external_auth_password_hash()  # slow: before the lock every sign-in waits for

    if await _stands_beside_another(db, emby_username, emby_user_id):
        await db.commit()  # gives the lock back
        logger.info(
            "[USER_IMPORT] no account beside the one that has this Emby id or a twin of this name: "
            "username=%s emby_id=%s",
            emby_username, emby_user_id,
        )
        return None

    # First sighting: create the account. The unique-username INSERT runs
    # inside a SAVEPOINT so a concurrent observation that won the race trips
    # a clean IntegrityError (recovered below) instead of poisoning the session.
    try:
        async with db.begin_nested():
            user = User(
                username=emby_username,
                hashed_password=hashed_password,
                is_active=True,
                must_change_password=False,
            )
            db.add(user)
            await db.flush()
    except IntegrityError:
        # The racing observation already created the row; hand it back.
        logger.debug(
            "[USER_IMPORT] concurrent lazy-provision blocked: username=%s",
            emby_username,
        )
        existing = await db.scalar(select(User).where(User.username == emby_username))
        await db.commit()  # gives the lock back
        return existing

    # Anonymized pseudo as display name — never the Emby login (kept on
    # ``User.username``). Public surfaces must not derive the identifier.
    unique_name = await resolve_unique_display_name(
        db, generate_pseudo(user.id, "fr"), exclude_user_id=user.id,
    )
    profile = UserProfile(
        user_id=user.id,
        display_name=unique_name,
        avatar_url=emby_avatar_url(emby_user_id),
        role=ROLE_VIEWER,
        source=SOURCE_EMBY,
        emby_user_id=emby_user_id or None,
        account_active=False,
        display_name_must_set=True,
    )
    db.add(profile)
    db.add(UserPreference(user_id=user.id))
    await db.commit()
    await db.refresh(user)
    logger.info(
        "[USER_IMPORT] lazy-provisioned user from Emby playback: "
        "username=%s emby_id=%s",
        emby_username, emby_user_id,
    )
    return user
