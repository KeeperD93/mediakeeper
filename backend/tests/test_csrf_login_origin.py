"""Origin / Referer guard on the login endpoints.

The login flow bootstraps the CSRF cookie itself, so the double-submit
token cannot be verified on the very first call. To still block
"login-CSRF" (cross-site forced login) we run the Origin / Referer
check on these paths even before any auth cookie exists.

A missing Origin header — typical of curl, mobile SDKs and tests — is
allowed through so legitimate non-browser clients keep working.
"""
from __future__ import annotations

import pytest

# Some browsers only say where a request comes from in the ``Referer``.
FOREIGN = [{"Origin": "https://evil.example.com"}, {"Referer": "https://evil.example.com/page"}]


@pytest.mark.asyncio
@pytest.mark.parametrize("headers", FOREIGN, ids=lambda h: next(iter(h)))
@pytest.mark.parametrize("path", ["/api/auth/login", "/api/auth/portal-login"])
async def test_a_login_sent_by_another_site_is_refused(raw_client, admin_user, path, headers):
    """403 ``csrf_origin_mismatch``, even without any existing cookie."""
    r = await raw_client.post(
        path,
        headers=headers,
        json={"username": "admin", "password": "TestPassword123!"},
    )
    assert r.status_code == 403
    assert r.json()["detail"] == "csrf_origin_mismatch"


@pytest.mark.asyncio
async def test_retired_portal_login_path_is_gone(raw_client):
    """Members sign in through /api/auth/portal-login only."""
    r = await raw_client.post(
        "/api/portal/auth/login",
        json={"username": "admin", "password": "TestPassword123!"},
    )
    assert r.status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize("headers", [{"Origin": "http://test"}, {"Referer": "http://test/login"}])
async def test_login_accepts_same_origin_request(raw_client, admin_user, headers):
    """Same-origin POST keeps working (the test client base_url is
    ``http://test``)."""
    r = await raw_client.post(
        "/api/auth/login",
        headers=headers,
        json={"username": "admin", "password": "TestPassword123!"},
    )
    assert r.status_code == 200, r.text


@pytest.mark.asyncio
async def test_login_accepts_request_without_origin_header(raw_client, admin_user):
    """Curl-style clients omit Origin altogether — must keep working
    so internal scripts that hit the API directly are not broken."""
    r = await raw_client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "TestPassword123!"},
    )
    assert r.status_code == 200, r.text


@pytest.mark.asyncio
async def test_backoffice_portal_login_accepts_request_without_origin(raw_client, admin_user):
    """Origin-less (curl-like) clients must still bootstrap a session."""
    r = await raw_client.post(
        "/api/auth/portal-login",
        json={"username": "admin", "password": "TestPassword123!"},
    )
    assert r.status_code == 200, r.text
