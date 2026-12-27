"""Authenticate portal users via Emby API."""
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.security import MEDIA_SERVER_NOT_CONFIGURED, MEDIA_SERVER_UNREACHABLE
from core.account_names import fold_account_name
from core.database import release_connection
from core.http_client import get_internal_client
from models.user import User
from models.user_preferences import UserPreference
from models.portal.profile import UserProfile
from services.account_lookup import account_named, the_one_spelled
from services.auth_sessions import issue_session
from services.emby.users import email_from_emby_user, emby_avatar_url
from services.portal.account_state import in_service, never_let_in, opens_by_link
from services.portal.admin_users_constants import SOURCE_EMBY
from services.portal.emby_links import (
    hold_link,
    links_seen_changing,
    name_is_enough,
)
from services.portal.gdpr_erased import load_erased_identities
from services.settings import get_active_media_source

logger = logging.getLogger("mediakeeper.portal.emby_auth")

# Only these say the server itself is down. Any other refusal counts as a wrong
# password: a status left uncounted would let a guesser try passwords without limit.
_SERVER_DOWN_STATUSES = frozenset({502, 503, 504})


class MediaServerUnavailable(Exception):
    """The media server could not judge the password: there is no guess to count."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class AccountInactive(Exception):
    """The media server accepted the password of an account disabled or expired here."""


class AccountNotLinked(Exception):
    """The media server accepted the password, but the account of that name is not theirs."""


def _authenticated_user(res: httpx.Response) -> dict | None:
    """The user named by a 200 answer. Without one, this is not the media server
    talking (a proxy's page, say), and nobody has been authenticated."""
    try:
        body = res.json()
    except ValueError:
        return None
    emby_user = body.get("User") if isinstance(body, dict) else None
    if not isinstance(emby_user, dict):
        return None
    emby_user_id = emby_user.get("Id")
    return emby_user if emby_user_id and isinstance(emby_user_id, str) else None


async def _imported_account(
    db: AsyncSession, emby_user_id: str, emby_name: str
) -> tuple[User, UserProfile] | None:
    """The MediaKeeper account of this media-server user, by the server's own id
    first: a name can change there. An account never linked only has the name
    (``name_is_enough``). ``emby_name`` is the one the server gives them, never the one
    typed. Raises AccountNotLinked for the name of an account that is not theirs."""
    rows = await db.execute(
        select(User, UserProfile)
        .join(UserProfile, UserProfile.user_id == User.id)
        .where(UserProfile.emby_user_id == emby_user_id)
        .execution_options(populate_existing=True)
    )
    by_id = [(user, profile) for user, profile in rows if opens_by_link(profile, user.username)]
    if len(by_id) == 1:
        return by_id[0]
    if by_id:
        # A rename followed by the id sync of older versions left two profiles on one
        # server account: only their name there can tell which, never a guess.
        folded = fold_account_name(emby_name)
        alike = {user: profile for user, profile in by_id if fold_account_name(user.username) == folded}
        if named := the_one_spelled(list(alike), emby_name):
            return named, alike[named]
        logger.warning("[EMBY_AUTH] Login refused: %r matches none of a shared id's profiles", emby_name)
        return None

    user = await account_named(db, emby_name)
    if not user:
        logger.warning("[EMBY_AUTH] Login refused: %r not imported", emby_name)
        return None

    prof_result = await db.execute(
        select(UserProfile).where(UserProfile.user_id == user.id)
    )
    profile = prof_result.scalar_one_or_none()
    if not profile:
        logger.warning("[EMBY_AUTH] Login refused: %r has no profile", emby_name)
        return None

    if name_is_enough(
        profile, user, await links_seen_changing(db, user.id), await load_erased_identities(db),
        emby_user_id, emby_name,
    ):
        return user, profile
    # Read again before refusing: another of their devices, or a play, may have made this very
    # link since the first read, and the trail then tells of theirs.
    linked = await db.scalar(
        select(UserProfile)
        .where(UserProfile.user_id == user.id, UserProfile.emby_user_id == emby_user_id)
        .execution_options(populate_existing=True)
    )
    if linked and opens_by_link(linked, user.username):
        return user, linked
    logger.warning("[EMBY_AUTH] Login refused: %r is not linked to this media-server user", emby_name)
    # Told apart from a wrong password, an account never let in would confirm the
    # password of anyone on the media server.
    if never_let_in(profile, user):
        return None
    raise AccountNotLinked


async def _complete_account(db: AsyncSession, user: User, profile: UserProfile, emby_user: dict) -> None:
    """Fill in what the account still lacks, from the media-server user who signs in."""
    # A member's account made by hand in an older version says "local".
    profile.source = SOURCE_EMBY
    if not profile.avatar_url:
        profile.avatar_url = emby_avatar_url(emby_user["Id"])
    # Never clobber an address an admin typed in manually.
    if not profile.email and (emby_email := email_from_emby_user(emby_user)):
        profile.email = emby_email
    # It has just let them in. An administrator may have done so there, by hand.
    if profile.emby_is_disabled:
        profile.emby_is_disabled = False

    # Rows created before every account came with its preferences.
    pref_exists = (await db.execute(
        select(UserPreference.id).where(UserPreference.user_id == user.id)
    )).scalar_one_or_none()
    if not pref_exists:
        db.add(UserPreference(user_id=user.id))


async def _ask_media_server(db: AsyncSession, username: str, password: str) -> dict | None:
    """The media-server user this password opens, None if it is refused. Raises
    MediaServerUnavailable."""
    source = await get_active_media_source(db) or {}
    url = source.get("url", "").rstrip("/")
    api_key = source.get("api_key", "")
    if source.get("source") not in ("emby", "jellyfin") or not url or not api_key:
        logger.warning("[EMBY_AUTH] No media server configured")
        raise MediaServerUnavailable(MEDIA_SERVER_NOT_CONFIGURED)

    await release_connection(db)  # it may take fifteen seconds to answer
    client = get_internal_client()
    try:
        res = await client.post(
            f"{url}/Users/AuthenticateByName",
            json={"Username": username, "Pw": password},
            headers={
                "X-Emby-Token": api_key,
                "Content-Type": "application/json",
            },
        )
    except Exception as e:
        # Whatever stopped the call (network, a bad address or key), nothing judged the password.
        logger.error("[EMBY_AUTH] Connection error: %s", e)
        raise MediaServerUnavailable(MEDIA_SERVER_UNREACHABLE) from e

    if res.status_code in _SERVER_DOWN_STATUSES:
        logger.error("[EMBY_AUTH] Media server down (HTTP %s)", res.status_code)
        raise MediaServerUnavailable(MEDIA_SERVER_UNREACHABLE)
    if res.status_code != 200:
        logger.warning("[EMBY_AUTH] Failed for user=%r (HTTP %s)", username, res.status_code)
        return None

    emby_user = _authenticated_user(res)
    if emby_user is None:
        logger.error("[EMBY_AUTH] A 200 answer named no user")
        raise MediaServerUnavailable(MEDIA_SERVER_UNREACHABLE)
    return emby_user


async def authenticate_emby_user(
    db: AsyncSession, username: str, password: str, *, remember: bool = False,
    ask_again: Callable[[], Awaitable[None]] | None = None,
) -> dict | None:
    """
    Authenticate against Emby API.
    Returns {"session": claims, "user": User, "profile": UserProfile}, or None for a
    refused password or an account never imported or never activated, which must
    read the same. Raises MediaServerUnavailable, AccountInactive or AccountNotLinked
    for the cases told apart.

    The media server may be long: the account is read after it answered, and ``ask_again``
    then refuses whoever was blocked meanwhile, before anything is said of the password.
    """
    signed_in_at = datetime.now(UTC)
    emby_user = await _ask_media_server(db, username, password)
    if ask_again:
        await ask_again()
    if emby_user is None:
        return None
    emby_user_id = emby_user["Id"]
    emby_name = str(emby_user.get("Name") or "").strip()

    # --- Security gate --------------------------------------------------
    # Users MUST be pre-imported by an admin before they can log in.
    # We deliberately do NOT auto-create User / UserProfile rows here —
    # that was the old "just-in-time" provisioning flow and it let
    # any Emby user self-provision a Portal account, which is not what
    # we want. Import first, activate, then login.
    account = await _imported_account(db, emby_user_id, emby_name)
    if account is None:
        return None
    user, profile = account

    # Emby may still accept the password of an account disabled here.
    if not in_service(profile, user):
        if never_let_in(profile, user):
            logger.warning("[EMBY_AUTH] Login refused: %r never activated", username)
            return None
        logger.warning("[EMBY_AUTH] Disabled account: %r", username)
        raise AccountInactive

    # Catch profiles whose access window has elapsed but that the
    # scheduler hasn't processed yet (cold start, paused task, etc.).
    # Deactivates Emby + MK in-place so the very next login is rejected
    # by the ``account_active`` gate above.
    from .admin_users_expiration import expire_profile_if_due
    if await expire_profile_if_due(db, profile, user):
        logger.warning("[EMBY_AUTH] Expired account: %r", username)
        raise AccountInactive

    if not await hold_link(db, profile, user, emby_user_id, emby_name):
        logger.warning("[EMBY_AUTH] Login refused: %r changed hands meanwhile", username)
        await db.commit()  # nothing to write: gives the lock back before the refusal goes out
        raise AccountNotLinked
    await _complete_account(db, user, profile, emby_user)
    # The link cannot change before the commit: whoever changes it next closes this session too.
    session = await issue_session(db, user, signed_in_at, remember=remember)
    await db.commit()
    # Authenticated path: log the numeric user id instead of the
    # PII-bearing username. Failure branches above keep the username
    # clear on purpose for enumeration / brute-force diagnostics.
    logger.info("[EMBY_AUTH] Success for user_id=%s", user.id)

    return {"session": session, "user": user, "profile": profile}
