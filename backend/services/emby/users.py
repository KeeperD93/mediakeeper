"""Emby user management — enable/disable accounts and revoke sessions.

Used by the Portal admin "Users" page to keep MediaKeeper as a single
pane of glass: when an admin flips the Emby toggle, the upstream policy
is patched and any in-flight session is logged out so the change is
felt immediately on the streaming side.
"""
import logging
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import release_connection
from core.http_client import get_internal_client

from .config import _get_emby_config

logger = logging.getLogger("mediakeeper.emby.users")


_AVATAR_PATH = "/api/emby/user-image/"


def emby_avatar_url(emby_user_id: str | None) -> str | None:
    """Where the app serves the picture of an Emby user (``core_routes``), which answers
    204 when there is none: harmless for an account without one."""
    return f"{_AVATAR_PATH}{emby_user_id}" if emby_user_id else None


def is_emby_avatar(avatar_url: str | None) -> bool:
    """Whether this picture is an Emby user's, whoever they are."""
    return bool(avatar_url) and avatar_url.startswith(_AVATAR_PATH)


def _looks_like_email(value: str) -> bool:
    """Minimal sanity gate (not RFC validation): exactly one ``@``, a
    dotted domain, no whitespace, within the column width."""
    if not value or len(value) > 254 or value.count("@") != 1:
        return False
    if any(ch.isspace() for ch in value):
        return False
    local, _, domain = value.partition("@")
    return bool(local) and "." in domain and not domain.startswith(".") and not domain.endswith(".")


def email_from_emby_user(emby_user: dict[str, Any]) -> str | None:
    """Best-effort email for an Emby account.

    Emby has no standalone email field — an address only exists once the
    account is linked to Emby Connect, where it surfaces as
    ``ConnectUserName``. That field historically also carried a plain
    Connect username, so we keep the value only when it actually looks
    like an email."""
    raw = (emby_user.get("ConnectUserName") or "").strip()
    return raw if _looks_like_email(raw) else None


async def list_emby_users(db: AsyncSession) -> list[dict[str, Any]]:
    """Return the raw Emby ``/Users`` payload, or ``[]`` if not configured.

    Commits what the caller has pending and lets go of its locks (``release_connection``):
    to be called before taking any."""
    cfg = await _get_emby_config(db)
    await release_connection(db)
    if not cfg:
        return []
    url, api_key = cfg
    try:
        client = get_internal_client()
        res = await client.get(f"{url}/Users", headers={"X-Emby-Token": api_key})
        if res.status_code != 200:
            logger.warning("list_emby_users: HTTP %s", res.status_code)
            return []
        users = res.json()
    except Exception as e:
        logger.error("list_emby_users error: %s", e)
        return []
    if not isinstance(users, list):  # a proxy's page, or Emby still starting
        logger.warning("list_emby_users: a 200 answer listed no user")
        return []
    return [user for user in users if isinstance(user, dict)]


async def _ask_for_user(db: AsyncSession, emby_user_id: str) -> httpx.Response | None:
    """What the media server answers about this user, ``None`` when it says nothing."""
    cfg = await _get_emby_config(db)
    if not cfg or not emby_user_id:
        return None
    url, api_key = cfg
    try:
        return await get_internal_client().get(
            f"{url}/Users/{emby_user_id}",
            headers={"X-Emby-Token": api_key},
        )
    except Exception as e:
        logger.error("Emby user request error: %s", e)
        return None


async def get_emby_user(db: AsyncSession, emby_user_id: str) -> dict[str, Any] | None:
    """Fetch a single Emby user (full payload incl. ``Policy``)."""
    res = await _ask_for_user(db, emby_user_id)
    if res is None or res.status_code != 200:
        return None
    try:
        user = res.json()
    except ValueError as e:
        logger.error("get_emby_user error: %s", e)
        return None
    return user if isinstance(user, dict) else None  # a proxy's page, or Emby still starting


async def is_emby_user_gone(db: AsyncSession, emby_user_id: str) -> bool:
    """Whether the media server says it does not know this user. A failure, a refusal or
    any other answer says nothing of the kind."""
    res = await _ask_for_user(db, emby_user_id)
    return res is not None and res.status_code == 404


async def set_emby_user_enabled(
    db: AsyncSession, emby_user_id: str, *, enabled: bool
) -> dict[str, Any]:
    """Toggle ``Policy.IsDisabled`` on the Emby account.

    Returns ``{"ok": True}`` on success, with ``already`` when nothing had to change, and
    ``{"error": "..."}`` otherwise.
    When ``enabled=False`` we also try to log out every active session
    so the change is enforced instantly on the user's clients.

    Commits what the caller has pending: up to four calls follow, and none
    of them may hold a connection (``release_connection``).
    """
    cfg = await _get_emby_config(db)
    if not cfg:
        logger.warning("set_emby_user_enabled: no Emby source configured")
        return {"error": "no_source"}
    if not emby_user_id:
        logger.warning("set_emby_user_enabled: empty emby_user_id")
        return {"error": "no_emby_id"}

    url, api_key = cfg
    headers = {"X-Emby-Token": api_key, "Content-Type": "application/json"}

    await release_connection(db)
    user = await get_emby_user(db, emby_user_id)
    if not user:
        logger.warning(
            "set_emby_user_enabled: GET /Users/%s returned no payload (404 or network)",
            emby_user_id,
        )
        return {"error": "user_not_found"}

    policy = user.get("Policy")
    if not policy or not isinstance(policy, dict):
        logger.warning(
            "set_emby_user_enabled: Emby returned a user without Policy "
            "(api key may lack admin rights) — id=%s",
            emby_user_id,
        )
        return {"error": "no_policy"}
    already = policy.get("IsDisabled") is (not enabled)
    policy = {**policy, "IsDisabled": not enabled}

    try:
        client = get_internal_client()
        res = await client.post(
            f"{url}/Users/{emby_user_id}/Policy",
            headers=headers,
            json=policy,
        )
        if res.status_code not in (200, 204):
            # Emby usually returns 401/403 when the api_key isn't admin,
            # 400 when the payload is malformed, 500 on internal issues.
            body_preview = ""
            try:
                body_preview = (res.text or "")[:300]
            except Exception:
                body_preview = ""
            logger.warning(
                "set_emby_user_enabled: HTTP %s — emby_id=%s, body=%s",
                res.status_code, emby_user_id, body_preview,
            )
            return {"error": f"http_{res.status_code}"}
    except Exception as e:
        logger.error(
            "set_emby_user_enabled network error: emby_id=%s err=%s",
            emby_user_id, e,
        )
        return {"error": "network"}

    if not enabled:
        await _kill_sessions_for_user(url, api_key, emby_user_id)

    return {"ok": True, "already": True} if already else {"ok": True}


async def _kill_sessions_for_user(url: str, api_key: str, emby_user_id: str) -> None:
    """Best-effort logout of every active session for the given Emby user.

    Emby returns sessions through ``/Sessions``; we filter by ``UserId``
    and POST ``/Sessions/{id}/Logout`` for each. Failures are swallowed
    because the policy update already enforces the disable on the next
    auth check — the logout is just a faster cut-off.
    """
    client = get_internal_client()
    headers = {"X-Emby-Token": api_key}
    try:
        res = await client.get(f"{url}/Sessions", headers=headers)
        if res.status_code != 200:
            return
        sessions = res.json()
    except Exception:
        return
    if not isinstance(sessions, list):
        logger.warning("[EMBY] No list of sessions to sign out of: %s", type(sessions).__name__)
        return

    for session in sessions:
        if not isinstance(session, dict) or session.get("UserId") != emby_user_id:
            continue
        session_id = session.get("Id")
        if not session_id:
            continue
        try:
            await client.post(
                f"{url}/Sessions/{session_id}/Logout",
                headers=headers,
            )
        except Exception:  # noqa: S112 -- intentional best-effort iteration, skip individual failure
            continue
