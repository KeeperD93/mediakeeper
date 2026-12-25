"""No page holds a database connection while it waits for Emby, TMDB or any other service: the pool
has fifteen, and a few visitors would leave every other page without one.

Every GET of the API is opened here, a new one as well: it fails until it calls
``release_connection`` between what it reads and what it asks."""
import re
from collections.abc import Iterator

import main
from core.rate_limit import limiter
from tests._slow_services import alice, forget, services, site  # noqa: F401 -- fixtures

# Where the description of the API would lead nowhere: a name it cannot guess, one of several branches.
ADDRESSES = {
    "/api/img": ["/api/img?u=https://image.tmdb.org/t/p/w300/a.jpg"],
    "/api/health": ["/api/health?full=true"],
    "/api/settings/tools/{tool_key}/ping": [f"/api/settings/tools/{tool}/ping" for tool in ("emby", "tmdb", "opensubtitles")],
    "/api/portal/catalog/category/{category}": [
        f"/api/portal/catalog/category/{category}" for category in ("movies", "recently-added", "watch-history", "my-requests")
    ],
    "/api/portal/catalog/browse-platform/{platform}": ["/api/portal/catalog/browse-platform/netflix"],
    "/api/portal/availability/tv/{tmdb_id}/episodes": ["/api/portal/availability/tv/12/episodes"],
}
# They look at the computer, folder by folder or for a whole second, and ask nobody.
LEFT_OUT = ("/api/backup/", "/api/stats/system")
# Its keys are made as it opens the first time: twice at once is a race of its own, known to ``ensure_keys``.
OPENED_ALONE = {"/api/portal/push/key"}

# Only administrators open them. One that is given back is to be taken out: this test says when.
STILL_HOLDING = {
    "/api/stats/users": "the account list of Emby is read between two queries",
    "/api/stats/totals": "the same",
    "/api/stats/sessions/detailed": "the sessions of Emby are read between two queries",
}


def _value(parameter: dict) -> str:
    schema = parameter["schema"]
    if schema.get("type") == "integer":
        return "11"
    if choice := re.match(r"\^\((\w+)\|", schema.get("pattern", "")):
        return choice[1]
    return "movie" if parameter["name"].endswith("type") else "i1"


def _pages() -> Iterator[str]:
    for path, methods in main.app.openapi()["paths"].items():
        if "get" not in methods or path.startswith(LEFT_OUT):
            continue
        if path in ADDRESSES:
            yield from ADDRESSES[path]
            continue
        parameters = methods["get"].get("parameters", [])
        for parameter in parameters:
            if parameter["in"] == "path":
                path = path.replace(f"{{{parameter['name']}}}", _value(parameter))
        asked = [f"{each['name']}={_value(each)}" for each in parameters if each["in"] == "query" and each["required"]]
        yield f"{path}?{'&'.join(asked)}" if asked else path


async def test_no_page_waits_with_a_connection_in_hand(services, alice, forget, monkeypatch):
    monkeypatch.setattr(limiter, "enabled", False)  # one page takes a single request an hour

    for page in _pages():
        forget()
        services.patience_s = 0.1 if page in STILL_HOLDING else 1.0
        await services.open_at_once(alice, page, visitors=1 if page in OPENED_ALONE else 2)

    assert services.held == STILL_HOLDING.keys()
    assert len(services.asked) >= 85  # or the pages no longer reach what they ask, and nothing is proved
