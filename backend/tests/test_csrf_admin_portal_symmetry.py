"""CSRF middleware symmetry across the admin and portal cookies.

The double-submit guard must reject mutations that carry an auth
cookie but no matching ``X-CSRF-Token`` header — regardless of which
cookie (``mk_token`` admin / ``rq_token`` portal) opened the session.
The few admin routes that still depend on the legacy ``require_csrf``
exist for defence-in-depth; the global middleware is what enforces
the contract on portal routes.
"""
from __future__ import annotations

import pytest

from models.portal.profile import UserProfile


async def _admin_login(raw_client) -> None:
    """Open an admin session via the bare ``raw_client`` fixture so
    the resulting cookie state is the only thing carried into the
    follow-up mutation."""
    r = await raw_client.post("/api/auth/login", json={
        "username": "admin",
        "password": "TestPassword123!",
    })
    assert r.status_code == 200, r.text


@pytest.mark.asyncio
async def test_admin_mutation_without_csrf_header_returns_403(raw_client, admin_user):
    """An authenticated admin POST without the header is refused."""
    await _admin_login(raw_client)
    raw_client.cookies.delete("mk_csrf")

    r = await raw_client.post(
        "/api/auth/preferences",
        json={"theme": "dark"},
    )
    assert r.status_code == 403
    assert r.json()["detail"] == "csrf_token_invalid"


@pytest.mark.asyncio
async def test_admin_mutation_with_mismatched_csrf_token_returns_403(raw_client, admin_user):
    """Header value differs from the cookie value — refused even when
    both are present."""
    await _admin_login(raw_client)
    raw_client.cookies.set("mk_csrf", "cookie-side")

    r = await raw_client.post(
        "/api/auth/preferences",
        headers={"X-CSRF-Token": "header-side"},
        json={"theme": "dark"},
    )
    assert r.status_code == 403
    assert r.json()["detail"] == "csrf_token_invalid"


@pytest.mark.asyncio
async def test_admin_mutation_guarded_by_the_middleware_alone_returns_403(raw_client, admin_user):
    """Most admin routes have no ``require_csrf``: the middleware must spot
    the admin cookie by itself."""
    await _admin_login(raw_client)
    raw_client.cookies.delete("mk_csrf")

    r = await raw_client.post("/api/changelog/seen", json={"version": "0.0.0"})
    assert r.status_code == 403
    assert r.json()["detail"] == "csrf_token_invalid"


@pytest.mark.asyncio
async def test_portal_mutation_without_csrf_header_returns_403(raw_client, admin_user, db_session, portal_login):
    """Same shape on the portal cookie. Without the header the mutation
    is refused before the route handler runs — proving the global
    middleware enforces parity with the admin path."""
    await portal_login(raw_client)
    raw_client.cookies.delete("mk_csrf")

    # The admin profile was created on the fly by portal-login.
    profile = (
        await db_session.execute(
            UserProfile.__table__.select().where(UserProfile.user_id == admin_user.id)
        )
    ).first()
    assert profile is not None, "portal-login must auto-create the admin profile"

    r = await raw_client.put(
        "/api/portal/profiles/me",
        json={"display_name": "renamed"},
    )
    assert r.status_code == 403
    assert r.json()["detail"] == "csrf_token_invalid"


@pytest.mark.asyncio
async def test_portal_mutation_with_mismatched_csrf_token_returns_403(raw_client, admin_user, portal_login):
    await portal_login(raw_client)
    raw_client.cookies.set("mk_csrf", "cookie-side")

    r = await raw_client.put(
        "/api/portal/profiles/me",
        headers={"X-CSRF-Token": "header-side"},
        json={"display_name": "renamed"},
    )
    assert r.status_code == 403
    assert r.json()["detail"] == "csrf_token_invalid"


@pytest.mark.asyncio
@pytest.mark.parametrize("told_by", ["Origin", "Referer"])
@pytest.mark.parametrize("side", ["admin", "portal"])
async def test_a_mutation_sent_by_another_site_returns_403(raw_client, admin_user, portal_login, side, told_by):
    """The right token is not enough, on routes the middleware alone guards."""
    if side == "admin":
        await _admin_login(raw_client)
        method, path, body = "POST", "/api/changelog/seen", {"version": "0.0.0"}
    else:
        await portal_login(raw_client)
        method, path, body = "PUT", "/api/portal/profiles/me", {"display_name": "renamed"}
    token = {"X-CSRF-Token": raw_client.cookies["mk_csrf"]}

    r = await raw_client.request(method, path, headers={**token, told_by: "https://evil.example.com/page"}, json=body)
    assert (r.status_code, r.json()["detail"]) == (403, "csrf_origin_mismatch")
    r = await raw_client.request(method, path, headers={**token, told_by: "http://test/page"}, json=body)
    assert r.status_code == 200, r.text


@pytest.mark.asyncio
async def test_unauthenticated_mutation_passes_csrf_to_auth_layer(raw_client):
    """Without any auth cookie the CSRF guard steps aside — the
    request is rejected by the auth dependency instead, which
    returns 401. This proves the symmetric short-circuit on both
    cookie shapes (no auth → no CSRF check)."""
    r = await raw_client.put(
        "/api/portal/profiles/me",
        json={"display_name": "renamed"},
    )
    assert r.status_code == 401
