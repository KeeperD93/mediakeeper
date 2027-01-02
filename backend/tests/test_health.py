"""Tests for /api/health."""

import pytest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from api.changelog import APP_VERSION
from tests._session_tokens import session_token

# Default backoffice allowlist is {"admin"}, so this username passes
# is_backoffice_admin without touching MK_ADMIN_USERS.
_FAKE_ADMIN = SimpleNamespace(username="admin", is_active=True, tokens_invalidated_at=None)


@pytest.fixture(autouse=True)
def _no_address_blocked(monkeypatch):
    """The databases faked here only know the account."""
    monkeypatch.setattr("services.auth_sessions.is_address_blocked", AsyncMock(return_value=False))


class _FakeAsyncSessionContext:
    def __init__(self, admin_user=None):
        # Same mock backs the Setting probe (result ignored) and the admin
        # lookup of the full-health auth gate.
        result = SimpleNamespace(one_or_none=lambda: admin_user and (admin_user, False))
        self._session = SimpleNamespace(execute=AsyncMock(return_value=result), commit=AsyncMock())

    async def __aenter__(self):
        return self._session

    async def __aexit__(self, exc_type, exc, tb):
        return False


@pytest.mark.asyncio
async def test_health_returns_ok(client):
    """GET /api/health doit returnr status ok et la version."""
    resp = await client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] in ("ok", "degraded")
    assert "version" in data
    assert "database" in data


@pytest.mark.asyncio
async def test_health_contains_version(client):
    """The health response must contain the version number."""
    resp = await client.get("/api/health")
    data = resp.json()
    assert data["version"] == APP_VERSION


@pytest.mark.asyncio
async def test_health_full_checks_configured_media_source(client):
    """GET /api/health?full=1 should probe the configured media source
    when called by an authenticated admin."""
    client.cookies.set("mk_token", session_token("admin", "admin"))
    fake_client = SimpleNamespace(
        get=AsyncMock(return_value=SimpleNamespace(is_success=True, status_code=200)),
    )

    with (
        patch("api.core_routes.AsyncSession", side_effect=lambda *_args, **_kwargs: _FakeAsyncSessionContext(_FAKE_ADMIN)),
        patch(
            "api.core_routes.get_active_media_source",
            AsyncMock(return_value={"source": "emby", "url": "http://emby.local", "api_key": "abc"}),
        ),
        patch("services.media_server_status.get_internal_client", return_value=fake_client),
    ):
        resp = await client.get("/api/health?full=1")

    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["media_source"] == "emby"
    assert data["media_source_status"] == "ok"
    fake_client.get.assert_awaited_once()


@pytest.mark.asyncio
async def test_health_full_returns_503_when_configured_media_source_is_down(client):
    """GET /api/health?full=1 should surface media source outages."""
    client.cookies.set("mk_token", session_token("admin", "admin"))
    fake_client = SimpleNamespace(
        get=AsyncMock(return_value=SimpleNamespace(is_success=False, status_code=503)),
    )

    with (
        patch("api.core_routes.AsyncSession", side_effect=lambda *_args, **_kwargs: _FakeAsyncSessionContext(_FAKE_ADMIN)),
        patch(
            "api.core_routes.get_active_media_source",
            AsyncMock(return_value={"source": "emby", "url": "http://emby.local", "api_key": "abc"}),
        ),
        patch("services.media_server_status.get_internal_client", return_value=fake_client),
    ):
        resp = await client.get("/api/health?full=1")

    assert resp.status_code == 503
    data = resp.json()
    assert data["status"] == "degraded"
    assert data["media_source"] == "emby"
    assert data["media_source_status"] == "http_503"


@pytest.mark.asyncio
async def test_health_full_without_admin_falls_back_to_basic(client):
    """An unauthenticated ?full=1 must not expose media_source nor probe the
    upstream — it degrades to the public basic payload."""
    fake_client = SimpleNamespace(get=AsyncMock())

    with (
        patch("api.core_routes.AsyncSession", side_effect=lambda *_args, **_kwargs: _FakeAsyncSessionContext()),
        patch(
            "api.core_routes.get_active_media_source",
            AsyncMock(return_value={"source": "emby", "url": "http://emby.local", "api_key": "abc"}),
        ),
        patch("services.media_server_status.get_internal_client", return_value=fake_client),
    ):
        resp = await client.get("/api/health?full=1")

    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert "media_source" not in data
    fake_client.get.assert_not_awaited()


# ── resolve_valid_admin_session (shared soft admin-session resolver) ───────────


def _fake_request(token=None):
    return SimpleNamespace(cookies={"mk_token": token} if token else {}, scope={"client": ("127.0.0.1", 1)})


def _fake_db(user):
    result = SimpleNamespace(one_or_none=lambda: user and (user, False))
    return SimpleNamespace(execute=AsyncMock(return_value=result))


@pytest.mark.asyncio
async def test_resolve_valid_admin_session_returns_active_admin():
    from api.auth import resolve_valid_admin_session
    token = session_token("admin", "admin")
    user = await resolve_valid_admin_session(_fake_request(token), _fake_db(_FAKE_ADMIN))
    assert user is _FAKE_ADMIN


@pytest.mark.asyncio
async def test_resolve_valid_admin_session_rejects_missing_cookie():
    from api.auth import resolve_valid_admin_session
    assert await resolve_valid_admin_session(_fake_request(None), _fake_db(_FAKE_ADMIN)) is None


@pytest.mark.asyncio
async def test_resolve_valid_admin_session_rejects_non_admin_scope():
    from api.auth import resolve_valid_admin_session
    token = session_token("admin", "portal")
    assert await resolve_valid_admin_session(_fake_request(token), _fake_db(_FAKE_ADMIN)) is None


@pytest.mark.asyncio
async def test_resolve_valid_admin_session_rejects_inactive_user():
    from api.auth import resolve_valid_admin_session
    token = session_token("admin", "admin")
    inactive = SimpleNamespace(username="admin", is_active=False, tokens_invalidated_at=None)
    assert await resolve_valid_admin_session(_fake_request(token), _fake_db(inactive)) is None


@pytest.mark.asyncio
async def test_resolve_valid_admin_session_rejects_non_backoffice_user():
    from api.auth import resolve_valid_admin_session
    # "bob" is not in the default backoffice allowlist {"admin"}.
    token = session_token("bob", "admin")
    user = SimpleNamespace(username="bob", is_active=True, tokens_invalidated_at=None)
    assert await resolve_valid_admin_session(_fake_request(token), _fake_db(user)) is None


@pytest.mark.asyncio
async def test_resolve_valid_admin_session_rejects_revoked_session():
    from datetime import datetime, timezone
    from api.auth import resolve_valid_admin_session
    # A force-logout pivot in the future invalidates a token issued now.
    token = session_token("admin", "admin")
    revoked = SimpleNamespace(
        username="admin", is_active=True,
        tokens_invalidated_at=datetime(2999, 1, 1, tzinfo=timezone.utc),
    )
    assert await resolve_valid_admin_session(_fake_request(token), _fake_db(revoked)) is None


@pytest.mark.asyncio
async def test_resolve_valid_admin_session_ignores_must_change_password():
    from api.auth import resolve_valid_admin_session
    # The soft helper deliberately omits get_current_user's must-change-password
    # gate so the bootstrap admin reaches the wizard with the seed password
    # pending. A regression re-adding that gate must fail this test.
    token = session_token("admin", "admin")
    pending = SimpleNamespace(
        username="admin", is_active=True, tokens_invalidated_at=None,
        must_change_password=True,
    )
    assert await resolve_valid_admin_session(_fake_request(token), _fake_db(pending)) is pending


@pytest.mark.asyncio
async def test_resolve_valid_admin_session_rejects_malformed_token():
    from api.auth import resolve_valid_admin_session
    # A garbage/forged cookie fails to decode -> None payload -> rejected.
    assert await resolve_valid_admin_session(_fake_request("not-a-jwt"), _fake_db(_FAKE_ADMIN)) is None


@pytest.mark.asyncio
async def test_resolve_valid_admin_session_rejects_token_without_sub():
    from api.auth import resolve_valid_admin_session
    token = session_token("admin", "admin", without="sub")
    assert await resolve_valid_admin_session(_fake_request(token), _fake_db(_FAKE_ADMIN)) is None


@pytest.mark.asyncio
async def test_resolve_valid_admin_session_rejects_unknown_user():
    from api.auth import resolve_valid_admin_session
    # Valid admin token whose sub maps to no DB row (deleted/renamed account).
    token = session_token("ghost", "admin")
    assert await resolve_valid_admin_session(_fake_request(token), _fake_db(None)) is None
