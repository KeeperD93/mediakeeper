"""Mediakeeper FastAPI entry point — logging, middleware, routers, frontend."""
import json
import logging
import os
import secrets

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from slowapi.errors import RateLimitExceeded
from sqlalchemy.exc import DBAPIError
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse as _JSONResponse

from core.env_flags import env_truthy, is_production

# Models — required for Base.metadata.create_all
from models.portal.achievement import Achievement, UserAchievement  # noqa: F401
from models.portal.xp_boost import XpBoostEvent  # noqa: F401
from models.portal.xp_ledger import XpLedger  # noqa: F401
from models.duplicate_cleanup import DoublonCleanup  # noqa: F401
from models.healthcheck import HealthCheckResult  # noqa: F401
from models.ignored_duplicate import IgnoredDoublon  # noqa: F401
from models.notification_channels import NotificationChannel  # noqa: F401
from models.notification_log import NotificationLog  # noqa: F401
from models.playback_stats import PlaybackSession, PlaybackPauseEvent  # noqa: F401
from models.scheduler_task import SchedulerTask  # noqa: F401
from models.security import SecurityAttempt, SecurityBlock  # noqa: F401
from models.seen_alert import SeenAlert  # noqa: F401
from models.subtitle_history import SubtitleDownload  # noqa: F401
from models.subtitle_profile import SubtitleProfile  # noqa: F401
from models.user_preferences import UserPreference  # noqa: F401
from models.watchlist_scans import WatchlistScan  # noqa: F401

from api.alerts import router as alerts_router
from api.auth import router as auth_router
from api.backup import router as backup_router
from api.changelog import APP_VERSION, router as changelog_router
from api.core_routes import register_health_route, router as core_router
from api.csp_report import router as csp_report_router
from api.portal import router as portal_router
from api.portal_changelog import router as portal_changelog_router
from api.duplicates import router as duplicates_router
from api.duplicates_trash import router as duplicates_trash_router
from api.feedback import router as feedback_router
from api.healthcheck import router as healthcheck_router
from api.logs import router as logs_router
from api.media import router as media_router
from api.notifications import router as notifications_router
from api.onboarding import router as onboarding_router
from api.portal_admin_adult_marks import router as portal_admin_adult_marks_router
from api.portal_admin_requests import router as portal_admin_requests_router
from api.portal_admin_users import router as portal_admin_users_router
from api.portal_admin_users_actions import router as portal_admin_users_actions_router
from api.portal_admin_gdpr import router as portal_admin_gdpr_router
from api.portal_admin_users_emby import router as portal_admin_users_emby_router
from api.portal_admin_users_feed import router as portal_admin_users_feed_router
from api.portal_admin_users_gdpr import router as portal_admin_users_gdpr_router
from api.image_proxy import router as image_proxy_router
from api.scheduler import router as scheduler_router
from api.security import router as security_router
from api.settings import router as settings_router
from api.stats import router as stats_router
from api.subtitles import router as subtitles_router
from api.system import router as system_router
from api.watchlist import router as watchlist_router
from constants.uploads import MAX_BODY_BYTES
from core.app_spa import register_spa
from core.app_startup import is_db_ready, lifespan, setup_logging
from core.csrf_middleware import CsrfMiddleware
from core.large_uploads import LargeUploadMiddleware
from core.log_redaction import safe_request_url
from core.proxy import ProxyHeadersMiddleware
from core.rate_limit import (
    GeneralRateLimitMiddleware,
    limiter,
    rate_limit_exceeded_handler,
)
from core.refused_values import refused_value_handler
from core.security_headers import SecurityHeadersMiddleware
from services.path_config import BackupDirectoryMissing
from services.portal._html_tidy import HtmlRefused

setup_logging()
logger = logging.getLogger("mediakeeper")

MK_DEBUG = env_truthy("MK_DEBUG")
if MK_DEBUG and is_production():
    raise RuntimeError(
        "MK_DEBUG=true is refused in production (ENV/ENVIRONMENT=production|prod): "
        "it disables the CSP and relaxes CORS. Unset MK_DEBUG before starting in "
        "production."
    )

# /docs, /redoc and /openapi.json are developer tooling: expose them only in
# debug mode so a production instance does not publish its endpoint inventory
# and version number to unauthenticated callers.
app = FastAPI(
    title="Mediakeeper API",
    version=APP_VERSION,
    lifespan=lifespan,
    docs_url="/docs" if MK_DEBUG else None,
    redoc_url="/redoc" if MK_DEBUG else None,
    openapi_url="/openapi.json" if MK_DEBUG else None,
    # Read whole before the route knows who sends it. The routes that take a file say their own.
    max_body_size=MAX_BODY_BYTES,
)
# The routes keep that limit. Around the middlewares as well, it would answer "too large" in place
# of the reason they refuse a large file for: no session, too many calls, a server that starts.
app.max_body_size = None


class _StartupMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        if not is_db_ready() and request.url.path.startswith("/api/") and request.url.path != "/api/health":
            # A code, like every other error detail: the screens translate it.
            return _JSONResponse(status_code=503, content={"detail": "starting"})
        return await call_next(request)


app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)
app.add_exception_handler(DBAPIError, refused_value_handler)

app.add_middleware(LargeUploadMiddleware)
app.add_middleware(_StartupMiddleware)
app.add_middleware(CsrfMiddleware)
# The rate limit sits between CSRF and SecurityHeaders so 429 responses still
# carry the security headers (defence-in-depth on every response) while
# it kicks in before the inner application work runs.
app.add_middleware(GeneralRateLimitMiddleware)
app.add_middleware(SecurityHeadersMiddleware)

if MK_DEBUG:
    _debug_origin = os.getenv("FRONTEND_ORIGIN", "http://localhost:5173")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[_debug_origin],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Retry-After"],
    )
else:
    _cors_origin = os.getenv("FRONTEND_ORIGIN", "")
    if _cors_origin:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=[_cors_origin],
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
            allow_headers=["Content-Type", "X-CSRF-Token"],
            expose_headers=["Retry-After"],
        )

# Outermost: rewrite scope before any other middleware reads request.client
# or request.url.scheme. Stays a no-op when TRUSTED_PROXIES is empty.
app.add_middleware(ProxyHeadersMiddleware)

app.include_router(auth_router)
app.include_router(media_router)
app.include_router(settings_router)
app.include_router(alerts_router)
app.include_router(logs_router)
app.include_router(duplicates_router)
app.include_router(duplicates_trash_router)
app.include_router(feedback_router)
app.include_router(notifications_router)
app.include_router(watchlist_router)
app.include_router(stats_router)
app.include_router(scheduler_router)
app.include_router(image_proxy_router)
app.include_router(onboarding_router)
app.include_router(backup_router)
app.include_router(changelog_router)
app.include_router(healthcheck_router)
app.include_router(subtitles_router)
app.include_router(portal_router)
app.include_router(portal_changelog_router)
app.include_router(portal_admin_requests_router)
app.include_router(portal_admin_adult_marks_router)
app.include_router(portal_admin_users_router)
app.include_router(portal_admin_users_actions_router)
app.include_router(portal_admin_users_emby_router)
app.include_router(portal_admin_users_feed_router)
app.include_router(portal_admin_users_gdpr_router)
app.include_router(portal_admin_gdpr_router)
app.include_router(security_router)
app.include_router(system_router)
app.include_router(csp_report_router)
app.include_router(core_router)

register_health_route(app, APP_VERSION, is_db_ready)


# Enough to put a body right, and the answer stays short whatever was sent.
_MAX_REASONS = 20


@app.exception_handler(RequestValidationError)
async def request_validation_handler(_request: Request, exc: RequestValidationError) -> Response:
    """Refuse a request without repeating what it sent: that may be a password, and
    a value that cannot be encoded would turn the refusal into a 500 and a logged
    trace, on routes whose rate limit only runs once the request is valid."""
    errors = [{key: error[key] for key in ("type", "loc", "msg")} for error in exc.errors()[:_MAX_REASONS]]
    # json.dumps escapes a lone surrogate, which a field name in ``loc`` can still carry.
    return Response(json.dumps({"detail": errors}), status_code=422, media_type="application/json")


@app.exception_handler(HtmlRefused)
async def html_refused_handler(request: Request, exc: HtmlRefused):
    """One answer for every text of the editor: news, help, donation, privacy."""
    logger.warning("[HTML] %s %s refused: %s", request.method, safe_request_url(request), exc)
    return JSONResponse(status_code=400, content={"detail": exc.code})


@app.exception_handler(BackupDirectoryMissing)
async def backup_directory_missing_handler(_request: Request, exc: BackupDirectoryMissing):
    """One answer for every route of the backups: none works without their folder."""
    logger.warning("[backup] %s", exc)
    return JSONResponse(status_code=409, content={"detail": exc.code})


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Capture unhandled exceptions and return a clean JSON response.

    The URL we log is stripped of its query string via
    :func:`safe_request_url` so an unhandled error never echoes
    ``?token=...`` or any other secret-bearing parameter to disk. The
    full URL stays accessible to local developers via the ``request``
    object — production logs only see ``scheme://host/path``.

    The reference is drawn for this error alone: shown with the message, it
    finds this line among the others.
    """
    reference = secrets.token_hex(4)
    logger.error(
        "Unhandled error %s on %s %s: %s",
        reference, request.method, safe_request_url(request), exc,
        exc_info=True,
    )
    # No ``detail`` code: each screen then names the action that failed.
    return JSONResponse(status_code=500, content={"error": "internal_error", "reference": reference})


# SPA served via a 404 exception handler (see app_spa.register_spa): it leaves
# the route table clean so each /api route resolves to its own handler and keeps
# its per-route rate limit. Registration order vs the routers is not significant.
register_spa(app)
