"""The general limit: 120 calls a minute for each address and each URL, on every route.

A route may carry its own limit instead (sign-in, chat, images…), covered by its own
test file: the general one then counts the calls refused before that limit runs. It
once covered ``/api/health`` alone for weeks while these tests stayed green: they now
go through every declared route.
"""
from __future__ import annotations

import ast
import logging
import re
from collections import Counter

import pytest
from fastapi import FastAPI, Response
from fastapi.routing import iter_route_contexts
from httpx import ASGITransport, AsyncClient
from slowapi.errors import RateLimitExceeded
from starlette.requests import Request

import core.rate_limit as rate_limit
from core.app_spa import register_spa
from core.rate_limit import GeneralRateLimitMiddleware, limiter
from main import app
from tests.conftest import BACKEND_ROOT

_CLIENT_IP = "192.0.2.10"
_HTTP_VERBS = {"get", "post", "put", "patch", "delete"}

# Handlers no limit covers, each with its reason.
_UNLIMITED = {
    "api.portal.chat.websocket_chat": "a WebSocket: the socket has its own caps on connections and messages",
}


def _name(endpoint) -> str:
    return f"{endpoint.__module__}.{endpoint.__name__}"


def _declared_in_source() -> set[str]:
    """Every handler the API files decorate, read as text: the check below must not
    trust the framework alone for the list of what it has to find."""
    names = set()
    for file in (BACKEND_ROOT / "api").rglob("*.py"):
        module = ".".join(file.relative_to(BACKEND_ROOT).with_suffix("").parts)
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(
                isinstance(mark, ast.Call)
                and isinstance(mark.func, ast.Attribute)
                and mark.func.attr in _HTTP_VERBS | {"websocket"}
                for mark in node.decorator_list
            ):
                names.add(f"{module}.{node.name}")
    return names


def _scope(method: str, path: str) -> dict:
    return {
        "type": "http", "method": method, "path": path, "root_path": "", "query_string": b"",
        "headers": [], "scheme": "http", "server": ("test", 80), "client": (_CLIENT_IP, 1), "app": app,
    }


def _calls_counted() -> int:
    """All that the limiter holds, whatever it counted by."""
    return sum(limiter._storage.storage.values())


def _routes_with_own_limit():
    return [route for route in iter_route_contexts(app.routes) if _name(route.endpoint) in limiter._route_limits]


def test_general_limit_is_120_per_minute():
    """Tightening it without surveying the callers would refuse ordinary screens."""
    rate = next(iter(limiter._default_limits[0])).limit
    assert (rate.amount, rate.GRANULARITY.seconds) == (120, 60)


@pytest.mark.asyncio
async def test_every_declared_route_is_limited():
    """One call to each route leaves one count, even when it stops before the handler."""
    async def answer(scope, receive, send):
        await Response()(scope, receive, send)

    async def ignore(_message=None):
        return {"type": "http.request"}

    middleware = GeneralRateLimitMiddleware(answer)
    seen, uncovered = set(), []
    for route in iter_route_contexts(app.routes):
        name = _name(route.endpoint)
        seen.add(name)
        path = re.sub(r"\{[^}]*\}", "1", route.path)
        for method in route.methods or ():
            limiter.reset()
            await middleware(_scope(method, path), ignore, ignore)
            if _calls_counted() != (0 if name in _UNLIMITED else 1):
                uncovered.append(f"{method} {route.path}")
        # The wrapper is what counts a route's own limit: declared above the route
        # decorator instead of under it, the limit would never run.
        if name in limiter._route_limits and not hasattr(route.endpoint, "__wrapped__"):
            uncovered.append(f"own limit of {route.path}")
        if route.methods is None and name not in _UNLIMITED:
            uncovered.append(route.path)

    assert not uncovered
    assert _declared_in_source() <= seen
    assert set(_UNLIMITED) <= seen


@pytest.mark.asyncio
@pytest.mark.parametrize("route", _routes_with_own_limit(), ids=lambda route: _name(route.endpoint))
async def test_own_limit_refuses_the_call_after_its_last(route):
    """Whatever number the path carries, and however it is written: ``1``, ``01``, ``001``…"""
    allowed = limiter._route_limits[_name(route.endpoint)][0].limit.amount
    spelling = 0

    async def is_refused() -> bool:
        nonlocal spelling
        spelling += 1
        path = re.sub(r"\{[^}]*\}", "0" * (spelling % 50) + "1", route.path)
        try:
            await route.endpoint(request=Request(_scope("POST", path)))
        except RateLimitExceeded:
            return True
        except Exception:  # noqa: S110 — counted first, then the handler misses its other arguments
            pass
        return False

    assert not any([await is_refused() for _ in range(allowed)])
    assert await is_refused()


@pytest.mark.asyncio
@pytest.mark.parametrize("path", [
    "/api/changelog/current",
    "/api/media/categories",
    "/api/portal/changelog/",
    "/api/portal/profiles/me",  # a router inside the portal's router
    "/api/portal/events/rooms/1",  # one level deeper, with a parameter
])
async def test_the_121st_call_is_refused(client, path):
    codes = [(await client.get(path)).status_code for _ in range(120)]
    refused = await client.get(path)

    assert 429 not in codes
    assert refused.status_code == 429
    # No code and no wait: only the sign-in routes have their own message.
    assert "detail" not in refused.json()
    assert "Retry-After" not in refused.headers
    assert refused.headers["X-Frame-Options"] == "DENY"
    assert refused.headers["X-Content-Type-Options"] == "nosniff"


@pytest.mark.asyncio
@pytest.mark.parametrize(("method", "path", "allowed"), [
    ("GET", "/api/media/categories", 120),
    ("POST", "/api/csp-violation-report", 60),  # its own limit
])
async def test_another_spelling_of_the_path_does_not_start_a_new_count(client, method, path, allowed):
    for _ in range(allowed):
        assert (await client.request(method, path)).status_code != 429
    for spelling in (path + "%0A", path + "%0A%0A", path.replace("api", "%61pi"), path + "?again=1"):
        assert (await client.request(method, spelling)).status_code == 429


@pytest.mark.asyncio
async def test_a_call_refused_before_the_own_limit_counts_too(client):
    """Without a session, or with a body that does not fit, that limit never runs."""
    uncounted = []
    for route in _routes_with_own_limit():
        limiter.reset()
        [method] = route.methods
        await client.request(method, re.sub(r"\{[^}]*\}", "1", route.path))
        if _calls_counted() != 1:
            uncounted.append(route.path)
    assert not uncounted

    limiter.reset()
    codes = Counter([(await client.post("/api/media/move", json={})).status_code for _ in range(130)])
    assert codes == {401: 120, 429: 10}


@pytest.mark.asyncio
async def test_a_path_too_long_for_any_route_is_refused_uncounted(client):
    assert (await client.get("/api/" + "a" * 1995)).status_code == 404
    limiter.reset()
    refused = await client.get("/api/" + "a" * 1996)
    assert (refused.status_code, refused.json()) == (414, {"detail": "uri_too_long"})
    assert refused.headers["X-Frame-Options"] == "DENY"
    assert _calls_counted() == 0


@pytest.mark.asyncio
async def test_a_refused_path_is_logged_on_one_short_line(client, caplog):
    token = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ4In0.sigsigsig"
    path = f"/api/x%0A2099-01-01 [INFO] forged%1B[31m/{'a' * 150}/{token}/{'a' * 500}"
    with caplog.at_level(logging.WARNING):
        for _ in range(121):
            await client.get(path)
    [line] = [record.getMessage() for record in caplog.records if record.name == "slowapi"]
    assert "/api/x 2099-01-01" in line
    assert line.isprintable()
    assert len(line) <= 300
    assert "eyJ" not in line


@pytest.mark.asyncio
async def test_a_forged_address_does_not_start_a_new_count(client):
    codes = [
        (await client.get("/api/media/categories", headers={"X-Forwarded-For": f"192.0.2.{i}"})).status_code
        for i in range(121)
    ]
    assert codes.index(429) == 120


@pytest.mark.asyncio
async def test_the_limit_survives_a_lookup_that_finds_nothing(client, monkeypatch):
    """What an upgrade of the framework did once: every call then looked unknown."""
    monkeypatch.setattr(rate_limit, "_find_endpoint", lambda _request: None)
    codes = [(await client.get("/api/media/categories")).status_code for _ in range(121)]
    assert codes.index(429) == 120


@pytest.mark.asyncio
@pytest.mark.parametrize(("method", "path"), [
    ("GET", "/api/no-such-route"),
    ("HEAD", "/api/media/categories"),
    ("OPTIONS", "/api/media/categories"),
    ("DELETE", "/api/media/categories"),
])
async def test_calls_no_handler_answers_are_limited_too(client, method, path):
    codes = [(await client.request(method, path)).status_code for _ in range(121)]
    assert codes.index(429) == 120


@pytest.mark.asyncio
async def test_the_pages_and_their_files_are_not_limited(workspace_tmp_path):
    (workspace_tmp_path / "assets").mkdir()
    (workspace_tmp_path / "assets" / "app-1a2b.js").write_text("1")
    (workspace_tmp_path / "index.html").write_text("page")
    site = FastAPI()
    site.state.limiter = limiter
    site.add_middleware(GeneralRateLimitMiddleware)
    register_spa(site, workspace_tmp_path)

    async with AsyncClient(transport=ASGITransport(app=site), base_url="http://test") as browser:
        for path in ("/", "/portal/home", "/assets/app-1a2b.js"):
            assert {(await browser.get(path)).status_code for _ in range(130)} == {200}
