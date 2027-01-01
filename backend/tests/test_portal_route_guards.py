"""Who may go through each route of the portal: written down for all of them, and refused to the others."""
import inspect
import json
import re
from collections import defaultdict
from pathlib import Path

import pytest
from fastapi.routing import iter_route_contexts

import main
from api.auth import get_current_user
from api.portal.deps import (
    get_current_profile,
    get_profile_even_closed,
    require_admin,
    require_permission,
)
from services.portal.admin_users_constants import PERMISSION_KEYS, ROLE_MODERATOR
from tests._session_tokens import session_token
from tests._signin_media_server_helpers import add_member

# "anyone", no session asked; "member", anybody signed in to the portal; "admin", one of the portal;
# "backoffice", a session of the backoffice; else the right asked for, or the name of a check of its own.
ROUTES: dict[str, list[str]] = json.loads(
    (Path(__file__).parent / "data" / "portal_route_guards.json").read_text(encoding="utf-8")
)
_NAMED = {
    get_current_user: "backoffice", require_admin: "admin", get_current_profile: "member",
    get_profile_even_closed: "member, maintenance included",
}


def _guards(dependant):
    for sub in dependant.dependencies:
        if sub.call in _NAMED:
            yield _NAMED[sub.call]
        elif getattr(sub.call, "__qualname__", "").startswith(f"{require_permission.__name__}."):
            yield inspect.getclosurevars(sub.call).nonlocals["key"]
        elif any(below.call in _NAMED for below in sub.dependencies):
            yield sub.call.__name__
        yield from _guards(sub)


def _guard(route) -> str:
    found = set(_guards(route.dependant))
    return " + ".join(sorted(found - {"member"} or found)) or "anyone"


def _routes_by_guard() -> dict[str, list[str]]:
    found = defaultdict(set)
    for route in iter_route_contexts(main.app.routes):
        if getattr(route, "dependant", None) is not None and route.path.startswith("/api/portal"):
            # A websocket has no method.
            found[_guard(route)] |= {f"{method} {route.path}" for method in route.methods or ("WS",)}
    return {guard: sorted(routes) for guard, routes in sorted(found.items())}


def test_every_route_says_who_may_use_it():
    """A guard taken away, or a new route: say in ``portal_route_guards.json`` who it is for."""
    assert _routes_by_guard() == ROUTES


@pytest.mark.asyncio
@pytest.mark.parametrize("guard", ["backoffice", "admin", *PERMISSION_KEYS])
async def test_the_guard_refuses_who_has_everything_else(client, db_session, guard):
    """A moderator with every right, the one asked for excepted."""
    await add_member(db_session, "alice", role=ROLE_MODERATOR, **{key: key != guard for key in PERMISSION_KEYS})
    client.cookies.set("rq_token", session_token("alice", "portal"))
    refusal = {
        "backoffice": (401, "not_authenticated"), "admin": (403, "admin_required"),
    }.get(guard, (403, f"permission_denied:{guard}"))

    asked = [route.split(" ") for held, routes in ROUTES.items() if guard in held.split(" + ") for route in routes]
    assert asked
    let_in = []
    for method, path in asked:
        answer = await client.request(method, re.sub(r"\{[^}]*\}", "1", path), json=None if method == "GET" else {})
        if (answer.status_code, answer.json().get("detail")) != refusal:
            let_in.append(f"{method} {path}: {answer.status_code} {answer.text[:80]}")
    assert let_in == []
