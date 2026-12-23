"""Current-account endpoints: profile, password change, session refresh and logout, preferences."""
import json
import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import NOTIF_PASSWORD_CHANGED
from constants.security import UNKNOWN_CLIENT_IP
from core.account_names import fold_account_name
from core.database import get_db
from core.proxy import get_client_ip
from core.rate_limit import admin_user_or_ip_key, limiter
from core.security import create_access_token, decode_access_token, hash_password, verify_password
from models.portal.profile import UserProfile
from models.user import User
from services.portal import notifications as notifs, push
from services.security import ensure_not_blocked, record_failure, record_success

from ._cookies import COOKIE_NAME, PORTAL_COOKIE_NAME, _clear_jwt_cookie, _set_jwt_cookie
from ._csrf import clear_csrf_cookie, ensure_csrf_cookie, require_csrf, rotate_csrf_cookie
from ._deps import get_current_user
from ._schemas import ChangePasswordRequest, LocaleRequest, LogoutRequest, PreferencesRequest, TableColumnsRequest

logger = logging.getLogger("mediakeeper.api.auth")
router = APIRouter()

# Scope name surfaced in the security dashboard alongside ``admin`` /
# ``portal``. Kept distinct so a series of failed change-password attempts
# does not auto-block the legitimate login flow on the same identity.
PASSWORD_CHANGE_SCOPE = "admin_password"  # noqa: S105 -- scope identifier, not a credential value

# Bound the per-user table-columns map so a client can't grow the row without limit.
MAX_TABLE_PREFS = 50


@router.get("/me")
# Per account, here and on ``/refresh``: refused because of a neighbour behind the
# same address, a signed-in admin would be sent to the sign-in page.
@limiter.limit("120/minute", key_func=admin_user_or_ip_key)
async def get_me(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ensure_csrf_cookie(response, request)
    # Avatar/level/tier come from the linked portal profile so the admin
    # topbar paints the matching rank ring. Shared with /portal-login via
    # ``resolve_admin_identity`` so both payloads stay in sync.
    from services.portal.profiles import resolve_admin_identity
    identity = await resolve_admin_identity(db, current_user.id)
    return {
        "username":             current_user.username,
        "must_change_password": current_user.must_change_password,
        **identity,
    }


@router.post("/change-password")
@limiter.limit("5/minute", key_func=admin_user_or_ip_key)
async def change_password(
    req:          ChangePasswordRequest,
    request:      Request,
    response:     Response,
    csrf_protected: None = Depends(require_csrf),
    current_user: User = Depends(get_current_user),
    db:           AsyncSession = Depends(get_db),
):
    client_ip = get_client_ip(request) or UNKNOWN_CLIENT_IP
    user_agent = request.headers.get("user-agent")
    # As the sign-in routes do, so blocks and attempts carry one form of the name.
    tracking_username = fold_account_name(current_user.username)
    await ensure_not_blocked(db, client_ip, tracking_username, PASSWORD_CHANGE_SCOPE)

    if req.new_password != req.confirm_password:
        raise HTTPException(status_code=400, detail="password_mismatch")

    if not verify_password(req.current_password, current_user.hashed_password):
        await record_failure(
            db, client_ip, tracking_username, PASSWORD_CHANGE_SCOPE, user_agent,
        )
        raise HTTPException(status_code=400, detail="current_password_invalid")

    if req.current_password == req.new_password:
        raise HTTPException(status_code=400, detail="new_password_must_differ")

    result = await db.execute(select(User).where(User.username == current_user.username))
    user   = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="user_not_found")

    user.hashed_password      = hash_password(req.new_password)
    user.must_change_password = False
    # Stamp the revocation pivot before issuing the new token so every JWT
    # already minted for this account on other devices is rejected on the
    # next request, while the new token (minted after the pivot) stays valid.
    revoked_at = datetime.now(timezone.utc)
    user.tokens_invalidated_at = revoked_at
    # The admin's portal sessions end too: rq_token is checked against the profile.
    await db.execute(
        update(UserProfile)
        .where(UserProfile.user_id == user.id)
        .values(tokens_invalidated_at=revoked_at)
        .execution_options(synchronize_session="fetch")
    )
    db.add(user)
    async with notifs.best_effort(db, "an account change"):
        await notifs.create(db, user.id, NOTIF_PASSWORD_CHANGED)
    await db.commit()
    await db.refresh(user)

    await record_success(db, client_ip, tracking_username, PASSWORD_CHANGE_SCOPE, user_agent)
    new_token = create_access_token({"sub": user.username, "scope": "admin"})
    _set_jwt_cookie(response, new_token, request)
    rotate_csrf_cookie(response, request)
    logger.info("[PASSWORD] Password changed for user_id=%s", user.id)
    return {"success": True}


@router.post("/refresh")
@limiter.limit("120/minute", key_func=admin_user_or_ip_key)
async def refresh_token(
    request: Request,
    response: Response,
    csrf_protected: None = Depends(require_csrf),
    current_user: User = Depends(get_current_user),
):
    """Renew the admin JWT cookie."""
    new_token = create_access_token({"sub": current_user.username, "scope": "admin"})
    _set_jwt_cookie(response, new_token, request)
    ensure_csrf_cookie(response, request)
    return {"success": True}


def _carries_a_session(request: Request) -> bool:
    """Whether somebody is signed in on this browser, on either side. A visitor who got
    hold of a device's address stops nothing with it."""
    tokens = (request.cookies.get(name, "") for name in (COOKIE_NAME, PORTAL_COOKIE_NAME))
    return any(decode_access_token(token) for token in tokens)


async def _stop_notifications(db: AsyncSession, endpoint: str) -> str | None:
    """The mark this browser may know the account by later. Best effort: a database that
    fails keeps nobody signed in, and the browser lets go of its own side anyway."""
    try:
        mark = await push.release_device(db, endpoint=endpoint)
        await db.commit()
    except Exception as exc:
        # Its text could hold the address. What was half done goes with the session.
        logger.error("[LOGOUT] Notifications not stopped on a browser: %s", type(exc).__name__)
        return None
    return mark


@router.post("/logout")
async def logout(
    request: Request,
    response: Response,
    data: LogoutRequest | None = None,
    csrf_protected: None = Depends(require_csrf),
    db: AsyncSession = Depends(get_db),
):
    """Delete the admin JWT cookie AND any Requests session.

    Not clearing ``rq_token`` here would leave an admin who logs out
    of MediaKeeper still connected to the Requests area in the same
    browser — a possible bypass of the intended separation.

    The notifications of this browser stop in the same request, a page closed right
    after the click sending no second one.
    """
    mark = None
    if data and data.endpoint and _carries_a_session(request):
        mark = await _stop_notifications(db, data.endpoint)
    _clear_jwt_cookie(response)
    response.delete_cookie(key=PORTAL_COOKIE_NAME, path="/")
    clear_csrf_cookie(response)
    return {"success": True, "mark": mark}


@router.get("/preferences")
async def get_preferences(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from services.settings import get_user_preferences
    row = await get_user_preferences(db, current_user.id)
    if not row or not row.preferences:
        return {"theme": "dark", "sidebar_collapsed": False}
    try:
        return json.loads(row.preferences)
    except Exception as exc:
        logger.warning(
            "[PREFERENCES] corrupt preferences JSON for user_id=%s: %s",
            current_user.id, exc,
        )
        return {"theme": "dark", "sidebar_collapsed": False}


async def _merge_preferences(db: AsyncSession, user_id: int, changes: dict) -> None:
    """Write ``changes`` over the account's preferences and leave the rest alone:
    the portal keeps its own in the same JSON. Locked, so that a save at the same
    moment is not lost."""
    from services.settings import get_user_preferences, upsert_user_preferences
    row = await get_user_preferences(db, user_id, lock_row=True)
    current = {}
    if row and row.preferences:
        try:
            parsed = json.loads(row.preferences)
            current = parsed if isinstance(parsed, dict) else {}
        except ValueError as exc:
            logger.warning(
                "[PREFERENCES] corrupt preferences JSON for user_id=%s: %s", user_id, exc,
            )
    await upsert_user_preferences(db, user_id, preferences=json.dumps(current | changes))


@router.post("/preferences")
async def save_preferences(
    req: PreferencesRequest,
    csrf_protected: None = Depends(require_csrf),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    # Only what was sent: a default would undo a choice this screen says nothing of,
    # such as the language.
    await _merge_preferences(db, current_user.id, req.model_dump(exclude_unset=True))
    return {"success": True}


@router.post("/locale")
async def save_locale(
    req: LocaleRequest,
    csrf_protected: None = Depends(require_csrf),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Persist just the locale field, merging with existing preferences."""
    await _merge_preferences(db, current_user.id, {"locale": req.locale})
    return {"success": True}


@router.get("/table-columns")
async def get_table_columns(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Per-user resizable table column widths, as a ``{table_id: [widths]}`` map."""
    from services.settings import get_user_preferences
    row = await get_user_preferences(db, current_user.id)
    if not row or not row.table_columns:
        return {}
    try:
        data = json.loads(row.table_columns)
        return data if isinstance(data, dict) else {}
    except Exception as exc:
        logger.warning(
            "[TABLE_COLUMNS] corrupt table-columns JSON for user_id=%s: %s",
            current_user.id, exc,
        )
        return {}


@router.put("/table-columns")
async def save_table_columns(
    req: TableColumnsRequest,
    csrf_protected: None = Depends(require_csrf),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Store one table's column widths, merging into the user's existing map."""
    from services.settings import get_user_preferences, upsert_user_preferences
    row = await get_user_preferences(db, current_user.id, lock_row=True)
    current = {}
    if row and row.table_columns:
        try:
            parsed = json.loads(row.table_columns)
            current = parsed if isinstance(parsed, dict) else {}
        except Exception as exc:
            logger.warning(
                "[TABLE_COLUMNS] corrupt table-columns JSON for user_id=%s: %s",
                current_user.id, exc,
            )
            current = {}
    # Re-insert at the end so the just-saved table is the most recent and can't
    # be evicted below in favour of a stale entry kept only by its old position.
    current.pop(req.table, None)
    current[req.table] = req.widths
    if len(current) > MAX_TABLE_PREFS:
        current = dict(list(current.items())[-MAX_TABLE_PREFS:])
    await upsert_user_preferences(db, current_user.id, table_columns=json.dumps(current))
    return {"success": True}
