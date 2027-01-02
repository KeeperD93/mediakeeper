"""
Pytest fixtures for MediaKeeper.
Uses an async in-memory SQLite DB for tests (no PostgreSQL required), or the
PostgreSQL server ``tests/_postgres_database.py`` is told about.
"""

import asyncio
import logging
import os
import shutil
import sys
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from tests._postgres_database import POSTGRES  # noqa: E402

# Set the environment BEFORE any application import.
os.environ["JWT_SECRET_KEY"] = "test-secret-key-for-pytest-only-012345"
os.environ["JWT_EXPIRE_MINUTES"] = "60"
os.environ["DATABASE_URL"] = POSTGRES.url if POSTGRES else "sqlite+aiosqlite:///:memory:"
# The code takes a ``/data`` folder for the volume of its container, and the machine may have one.
_WRITTEN = BACKEND_ROOT / ".pytest-temp"
for _name, _folder in (("LOG_DIR", "logs"), ("MK_IMAGE_CACHE_DIR", "images"), ("BACKUP_PATH", "backups")):
    os.environ[_name] = str(_WRITTEN / _folder)

from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import event as _sa_event  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

# Importing ``main`` at conftest load time guarantees that every top-level
# model file (security, healthcheck, scheduler…) is imported before
# ``empty_schema`` creates the tables. Without this, isolated
# test runs (``pytest -k single_test``) hit ``no such table`` errors
# because ``models/__init__.py`` only re-exports the portal submodule.
import main  # noqa: E402
from core.database import engine as _app_engine  # noqa: E402
from core.security import hash_password  # noqa: E402
from models.base import Base  # noqa: E402
from models.portal.profile import UserProfile  # noqa: E402
from models.user import User  # noqa: E402

# Collected from here: the cheap-hash fixtures of the suite.
from tests._bcrypt_fixtures import _cheap_bcrypt, real_gensalt  # noqa: E402,F401
from tests._closing import close_in_time  # noqa: E402
from tests._empty_schema import ConnectionWithTables  # noqa: E402
from tests._tmdb_titles import titles_known_to_tmdb  # noqa: E402,F401

if sys.platform == "win32":
    from tests._windows_loop import pytest_asyncio_loop_factories  # noqa: F401


def _without_lone_surrogates(value):
    if isinstance(value, str):
        return value.encode("utf-8", "backslashreplace").decode("utf-8")
    if isinstance(value, dict):
        return {_without_lone_surrogates(k): _without_lone_surrogates(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_without_lone_surrogates(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_without_lone_surrogates(item) for item in value)
    return value


@pytest.hookimpl(wrapper=True)
def pytest_report_to_serializable():
    """pytest-xdist sends each report as UTF-8: a lone surrogate in the captured
    logs of one test would otherwise abort the whole parallel run."""
    return _without_lone_surrogates((yield))


# SQLite ignores foreign-key constraints unless told otherwise. Enabling
# the pragma on every connection lets ``ON DELETE CASCADE`` /
# ``ON DELETE SET NULL`` behave like Postgres in production and exposes
# missing-FK bugs early.
def _sqlite_enable_foreign_keys(dbapi_conn, _record):
    cursor = dbapi_conn.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys = ON")
    finally:
        cursor.close()


if POSTGRES:
    _test_engine = create_async_engine(POSTGRES.url)
    # The code that opens its own sessions goes through the engine of the application.
    for _engine in (_test_engine, _app_engine):
        POSTGRES.watch(_engine)
else:
    _test_engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        echo=False,
        connect_args={"check_same_thread": False, "factory": ConnectionWithTables},
    )
    _sa_event.listen(_test_engine.sync_engine, "connect", _sqlite_enable_foreign_keys)


_TestSession = sessionmaker(
    bind=_test_engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


@pytest.fixture
def workspace_tmp_path():
    """Temporary directory inside the workspace to avoid system Temp issues under sandbox."""
    base = BACKEND_ROOT / ".pytest-temp"
    base.mkdir(exist_ok=True)
    tmp_dir = Path(tempfile.mkdtemp(prefix="mk-", dir=base))
    try:
        yield tmp_dir
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


@pytest_asyncio.fixture(autouse=True)
async def setup_db():
    """Leave each test a database of its own, gone with its connection
    (PostgreSQL: replaced before the next test).

    A new connection is needed anyway: SQLAlchemy's async adapter lock binds to
    the first event loop that waits on it, which breaks any later test with
    concurrent queries.
    """
    if POSTGRES:
        await POSTGRES.make_fresh(Base.metadata)
    yield
    await close_in_time(_test_engine.dispose())
    if POSTGRES:
        await close_in_time(_app_engine.dispose())


@pytest.fixture(autouse=True)
def _reset_rate_limiter():
    """Clear slowapi's in-memory buckets between tests so a noisy
    rate-limit test cannot starve an unrelated one. Cheap (memory-only
    reset) so applying it globally has no measurable cost."""
    from core.rate_limit import limiter
    limiter.reset()
    yield
    limiter.reset()


@pytest.fixture(autouse=True)
def _reset_log_level():
    """That of the application, whoever ran before. ``basicConfig`` leaves the one there is to a run
    that names no folder: pytest has put its handlers by then. A migration brings that of
    ``alembic.ini``, and restoring a backup sets the one of the settings."""
    logging.getLogger().setLevel(logging.INFO)
    logging.getLogger("mediakeeper").setLevel(logging.NOTSET)


@pytest.fixture(autouse=True)
def _reset_session_gate():
    """Forget the blocked addresses and the maintenance: those of one test would hold
    back the sessions of the next."""
    from services.session_gate import forget_gate
    forget_gate()


@pytest.fixture(autouse=True)
def _isolate_tmdb_key(monkeypatch):
    """No TMDB key unless a test sets one: a key in the environment, or one
    cached by an earlier test, would switch on the TMDB calls (and the adult
    filter of request creation) for every test."""
    monkeypatch.delenv("TMDB_API_KEY", raising=False)
    monkeypatch.setattr("services.tmdb._cached_key", "")


@pytest.fixture(autouse=True)
def _isolate_avatar_dir(monkeypatch):
    """A purge deletes every photo of a user id: never in a real folder."""
    monkeypatch.setattr("services.portal.avatars.AVATAR_DIR", BACKEND_ROOT / ".pytest-temp" / "no-avatars")


@pytest.fixture(autouse=True)
def _reset_sign_in_turns(monkeypatch):
    """A semaphore stays bound to the first event loop that waited on it."""
    from api.auth import _media_server
    monkeypatch.setattr(_media_server, "_turns", asyncio.Semaphore(_media_server.SIGN_INS_AT_ONCE))


@pytest.fixture(autouse=True)
def _reset_media_categories_cache():
    """Drop the module-level media-categories cache between tests.
    Without this, a test that triggers load_categories/save_categories
    leaks the populated list into unrelated tests that assume a fresh
    DB (and therefore zero configured folders)."""
    from services.media_manager import categories as _cat
    _cat._categories_cache.clear()
    yield
    _cat._categories_cache.clear()


@pytest.fixture(autouse=True)
def _reset_title_waits(monkeypatch):
    """Which titles the media server or TMDB did not answer for: the ids of one test are those of the next."""
    from services.portal.emby_index import _enrich
    from services.stats_aggregator import _waits
    monkeypatch.setattr(_waits, "_until", {})
    monkeypatch.setattr(_enrich, "_unanswered", type(_enrich._unanswered)())


@pytest.fixture(autouse=True)
def _reset_duplicates(monkeypatch):
    """An empty list of duplicates, and a deletion lock of this test's own:
    a lock stays bound to the first event loop that waited on it."""
    from services import duplicates
    monkeypatch.setattr(duplicates, "_cache", {"items": None, "at": 0.0})
    monkeypatch.setattr(duplicates, "_deletion_lock", asyncio.Lock())


@pytest.fixture(autouse=True)
def _reset_subtitle_listings(monkeypatch):
    """The titles found for a question to the media server, read on the event loop of one test."""
    monkeypatch.setattr("services.opensubtitles._listing._listings", {})


@pytest.fixture(autouse=True)
def _reset_top20_caches():
    """Drop the module-level Top 20 result cache + series-id memo between
    tests so a cached payload from one test never leaks into another that
    seeds a different playback fixture."""
    from api.portal import top20 as _top20
    def forget() -> None:
        _top20._series_id_cache.clear()
        _top20._rankings.invalidate()
        _top20._rankings._locks.clear()  # a lock two visitors waited for belongs to its test's loop

    forget()
    yield
    forget()


@pytest.fixture(autouse=True)
def _isolate_confirmed_marks(monkeypatch):
    """The titles confirmed as adult and the TMDB lists read the database on a session of
    their own: point it at the test one, and forget what an earlier test left in memory."""
    from core.ttl_cache import TTLCache
    from services.portal import adult_marks_cache as _marks
    from services.portal import discover_lists as _lists
    from services.portal import platforms as _platforms
    monkeypatch.setattr(_marks, "AsyncSessionLocal", _TestSession)
    monkeypatch.setattr(_marks, "_first_read", asyncio.Lock())
    monkeypatch.setattr(_lists, "AsyncSessionLocal", _TestSession)
    kept_lists = [
        fn._cache for fn in [*vars(_lists).values(), *vars(_platforms).values()]
        if isinstance(getattr(fn, "_cache", None), TTLCache)
    ]

    def forget() -> None:
        _marks.forget_confirmed_marks()
        for cache in kept_lists:
            cache.invalidate()
            cache._locks.clear()  # a lock two visitors waited for belongs to its test's loop

    forget()
    yield
    forget()


@pytest.fixture(autouse=True)
def _reset_update_check_cache():
    """Drop the module-level GitHub release cache between tests so one
    test's mocked release list never answers another test's lookup."""
    from services import update_check as _uc
    _uc._release_cache.update({"tags": None, "at": None})
    yield
    _uc._release_cache.update({"tags": None, "at": None})


@pytest.fixture(autouse=True)
def _reset_daily_digest_cache():
    """Drop the cached daily digest payloads between tests: user ids restart with
    each test database, so a payload one test leaves would answer the next."""
    from services.portal import daily_digest_cache as _dd_cache
    _dd_cache.clear_cache()
    yield
    _dd_cache.clear_cache()


@pytest.fixture(autouse=True)
def _reset_diagnostic_log_sentinels():
    """Restore the WARN-once cooldown sentinels to their module-init
    value (-inf) between tests. The CSRF middleware and the WS
    upgrade fallback mutate them on the first hostile request, and
    the regression guard test_diagnostic_log_sentinels_pass_cooldown_at_boot
    asserts the module-init state — without this reset it depends on
    the order in which any other test fires those code paths."""
    import api.portal.chat as _chat
    import core.csrf_middleware as _mw
    _mw._last_origin_mismatch_log = float("-inf")
    _chat._last_ws_upgrade_log = float("-inf")
    yield
    _mw._last_origin_mismatch_log = float("-inf")
    _chat._last_ws_upgrade_log = float("-inf")


@pytest.fixture(autouse=True)
def _nothing_runs_detached(monkeypatch):
    """Signing in schedules the owner's notices, and a commit the messages to the
    phones, on sessions of their own, outside the test database. Only the tests
    about them put the real ones back, or call what these would have run."""
    monkeypatch.setattr("api.auth._portal.announce_sign_in", lambda *_: None)
    monkeypatch.setattr("api.auth._portal.announce_refused_tries", lambda *_: None)
    monkeypatch.setattr(
        "services.portal.push._dispatch.safe_create_task", lambda coro, **_: coro.close(),
    )


@pytest.fixture(autouse=True)
def _reset_chat_ws_registries():
    """Empty the chat WebSocket registries between tests, so a socket test that
    fails midway never leaves connections or per-account counts behind."""
    import api.portal.chat as _chat
    _chat._ws_rooms.clear()
    _chat._ws_per_user.clear()
    yield
    _chat._ws_rooms.clear()
    _chat._ws_per_user.clear()


@pytest.fixture(autouse=True)
def _reset_watch_measurement_memory():
    """Forget the library resume settings, what the watch-time collector learned of
    the players and the hours it holds, so what a test sets never changes how another measures."""
    from services.stats_collector import _held_hours as _hh
    from services.stats_collector import _player_reports as _pr
    from services.stats_collector import _resume_zones as _rz

    def forget() -> None:
        _rz._zones.clear()
        _rz._read_at = None
        _pr._writers.clear()
        _pr._last_stored.clear()
        _pr._saving_devices.clear()
        _hh._held.clear()

    forget()
    yield
    forget()


@pytest_asyncio.fixture
async def db_session():
    """Test database session."""
    session = _TestSession()
    yield session
    await close_in_time(session.close())


@pytest_asyncio.fixture
async def admin_user(db_session: AsyncSession):
    """Create a test admin user."""
    user = User(
        username="admin",
        hashed_password=hash_password("TestPassword123!"),
        is_active=True,
        must_change_password=False,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest.fixture(scope="session")
def placeholder_password_hash() -> str:
    """Hashed once per run (bcrypt costs ~0.25 s): ``make_user`` users never log in with it."""
    return hash_password("Irrelevant123!")


@pytest.fixture
def make_user(db_session: AsyncSession, placeholder_password_hash: str):
    """Return an async factory for an active user; with ``role``, the user also
    gets a portal profile with that role."""
    async def _make(username: str, *, role: str | None = None) -> User:
        user = User(
            username=username,
            hashed_password=placeholder_password_hash,
            is_active=True,
            must_change_password=False,
        )
        db_session.add(user)
        await db_session.commit()
        if role is not None:
            db_session.add(UserProfile(
                user_id=user.id, display_name=username, role=role, account_active=True,
            ))
            await db_session.commit()
        return user
    return _make


@pytest.fixture
def portal_login():
    """Return an async helper that logs a user into the portal via the
    cascade login. Callers pass their own HTTP client (seeded ``client`` or
    bare ``raw_client``); credentials default to the ``admin_user`` fixture."""
    async def _login(http_client, *, username: str = "admin", password: str = "TestPassword123!"):
        r = await http_client.post("/api/auth/portal-login", json={
            "username": username,
            "password": password,
        })
        assert r.status_code == 200, r.text
        return r
    return _login


async def _build_client(seed_csrf: bool):
    """Shared factory for the test HTTP client — see the two fixtures below."""
    from core import app_startup
    from core.database import get_db
    app = main.app

    async def _override_get_db():
        async with _TestSession() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    previous_db_ready = app_startup._db_ready
    app_startup._db_ready = True

    with patch("core.http_client.init_clients", new_callable=AsyncMock), \
         patch("core.http_client.close_clients", new_callable=AsyncMock), \
         patch("services.stats.collect_active_sessions", new_callable=AsyncMock), \
         patch("services.stats.refresh_library_cache", new_callable=AsyncMock), \
         patch("services.watchlist.run_background_scan", new_callable=AsyncMock), \
         patch("services.notification_engine.check_and_send_notifications", new_callable=AsyncMock), \
         patch("services.logs.fetch_and_store_emby_logs", new_callable=AsyncMock):

        transport = ASGITransport(app=app)
        kwargs: dict = {"transport": transport, "base_url": "http://test"}
        if seed_csrf:
            # 42 chars in the [A-Za-z0-9_-] charset so the value passes the
            # production allowlist guard (api/auth/_csrf._CSRF_TOKEN_RE) and
            # is preserved by ensure_csrf_cookie on polls.
            csrf_token = "pytest-csrf-token-padded-to-pass-allowlist"
            kwargs["headers"] = {"X-CSRF-Token": csrf_token}
            kwargs["cookies"] = {"mk_csrf": csrf_token}

        async with AsyncClient(**kwargs) as ac:
            if seed_csrf:
                # Keep the X-CSRF-Token header in lockstep with whatever
                # mk_csrf value the server returns. Auth boundaries
                # (login, change-password) rotate the cookie on success;
                # without this hook the seeded header would go stale and
                # every subsequent mutation would 403 csrf_token_invalid.
                # A real SPA does the equivalent by reading document.cookie
                # before each mutation.
                async def _sync_csrf_header(response):
                    new_csrf = response.cookies.get("mk_csrf")
                    if new_csrf:
                        ac.headers["X-CSRF-Token"] = new_csrf

                ac.event_hooks.setdefault("response", []).append(_sync_csrf_header)
            yield ac

    app.dependency_overrides.clear()
    app_startup._db_ready = previous_db_ready


@pytest_asyncio.fixture
async def client(db_session):
    """Default test client — auto-seeds a CSRF cookie + header so mutation
    tests don't have to replay the full browser handshake on every call."""
    async for c in _build_client(seed_csrf=True):
        yield c


@pytest_asyncio.fixture
async def raw_client(db_session):
    """Test client without any CSRF seeding. Use this for tests that
    exercise the CSRF middleware itself (origin mismatch, missing header…)."""
    async for c in _build_client(seed_csrf=False):
        yield c


@pytest_asyncio.fixture
async def authed_client(client, admin_user):
    """``client`` logged in as the local backoffice admin.

    The default ``client`` fixture auto-seeds the CSRF cookie+header and
    re-syncs it across the auth-boundary rotation. Backoffice routes behind
    ``get_current_user`` (+ the CSRF middleware on mutations) need this."""
    r = await client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "TestPassword123!"},
    )
    assert r.status_code == 200, r.text
    return client
