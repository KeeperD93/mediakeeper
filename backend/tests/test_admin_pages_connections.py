"""The pages of the administration wait for Emby, TMDB, OpenSubtitles and GitHub without a database
connection, as those of the portal do."""
import pytest

from services.portal import admin_users_emby, admin_users_links
from tests._slow_services import alice, forget, services, site  # noqa: F401 -- fixtures

PAGES = [
    "emby/sessions", "emby/streams", "emby/logs", "emby/alerts", "health?full=true", "system/update-check",
    "settings/tools", "settings/tools/emby/ping", "settings/tools/tmdb/ping", "settings/tools/opensubtitles/ping",
    "media/tmdb/search/movie?q=test", "media/tmdb/search/tv?q=test", "media/tmdb/tv/12/seasons",
    "media/tmdb/tv/12/season/1", "media/tmdb/detail/movie/11",
    "watchlist/libraries", "watchlist/scan", "watchlist/calendar?year=2026&month=12", "watchlist/tracked", "watchlist/upcoming",
    "watchlist/search?q=test", "watchlist/tmdb/tv/12",
    "subtitles/libraries", "subtitles/library", "subtitles/existing/i1", "subtitles/series-matrix/s1", "subtitles/quota",
    "subtitles/search-streams?query=fre", "stats/series/image/Test Show",
    "portal/admin/users/emby/unimported", "portal/admin/users/emby/accounts", "portal/requests/admin",
]
# These say that a service is down, instead of an empty page.
SAY_SO = {"health?full=true", "watchlist/libraries", "watchlist/calendar?year=2026&month=12"}
ACTIONS = {
    "emby/refresh": {},
    "watchlist/calendar/refresh?year=2026&month=12": {},
    "subtitles/search": {"query": "Test Movie"},
    "subtitles/scan-missing": {"languages": ["fre"]},
    "subtitles/available-count": {"items": [{"imdb_id": "tt1"}, {"tmdb_id": "11"}]},
}


@pytest.mark.parametrize("answer", [200, 500, None], ids=["they answer", "they refuse", "they say nothing"])
async def test_a_page_waits_without_a_connection(services, alice, forget, answer):
    services.status = answer
    for page in PAGES:
        expected = 503 if answer != 200 and page in SAY_SO else 200
        forget()
        for _ in ("cold", "warm"):
            assert (await services.open_at_once(alice, f"/api/{page}")).status_code == expected, page

    assert services.asked == {f"/api/{page}" for page in PAGES}
    assert services.held == set()


async def test_an_action_waits_without_a_connection(services, alice, forget):
    for action, body in ACTIONS.items():
        forget()
        assert (await services.open_at_once(alice, f"/api/{action}", json=body)).status_code == 200, action

    assert services.asked == {f"/api/{action}" for action in ACTIONS}
    assert services.held == set()


@pytest.mark.parametrize("action, body", [
    ("sync-ids", None),
    ("links", {"links": [{"profile_id": 1, "emby_user_id": "u2"}]}),
    ("import", {"emby_user_ids": ["u2"]}),
])
async def test_the_accounts_of_emby_are_listed_before_the_links_are_held(services, alice, forget, monkeypatch, action, body):
    """Asking commits, which would let go of them."""
    order = []

    def noted(what, do):
        async def noting(*args, **options):
            order.append(what)
            return await do(*args, **options)
        return noting

    monkeypatch.setattr(services, "get", noted("asked", services.get))
    for module in (admin_users_emby, admin_users_links):
        monkeypatch.setattr(module, "lock_links_of", noted("held", module.lock_links_of))

    answer = await services.open_at_once(alice, f"/api/portal/admin/users/emby/{action}", visitors=1, json=body)

    assert answer.json()["ok"] is True, answer.text
    assert order == ["asked", "held"]


async def test_what_was_read_before_waiting_is_still_shown(services, alice, forget):
    queue = (await services.open_at_once(alice, "/api/portal/requests/admin")).json()["items"]
    offered = (await services.open_at_once(alice, "/api/portal/admin/users/emby/accounts?profile_id=1")).json()["items"]

    assert [(asked["tmdb_id"], asked["requester"]["display_name"]) for asked in queue] == [(13, "Alice"), (11, "Alice")]
    assert all(asked["poster_url"].endswith("/a.jpg") for asked in queue)  # TMDB gave them
    assert {user["username"]: user["current"] for user in offered} == {"alice": True, "bob": False}
