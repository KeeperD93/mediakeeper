"""The Scheduler page asks whether Emby can be used: one that is away was told of by no page."""
import pytest

from tests._admin_emby_links_helpers import admin_client  # noqa: F401 -- fixture
from tests._answering_services import SILENT, services  # noqa: F401 -- fixture

URL = "/api/scheduler/media-server"


@pytest.mark.parametrize("given, said", [
    (200, {"away": False, "status": "ok"}),
    (401, {"away": True, "status": "http_401"}),
    (500, {"away": True, "status": "http_500"}),
    (SILENT, {"away": True, "status": "error"}),
])
async def test_the_page_learns_whether_emby_can_be_used(admin_client, services, given, said):  # noqa: F811
    services.gives["/System/Info"] = services.gives["/Items"] = given
    answer = await admin_client.get(URL)
    assert (answer.status_code, answer.json()) == (200, said)


async def test_an_emby_that_gives_the_library_is_not_away(admin_client, services):  # noqa: F811
    """A proxy in front of it hides the other address, and the tasks need the library alone."""
    services.gives |= {"/System/Info": 403, "/Items": {"Items": []}}
    assert (await admin_client.get(URL)).json() == {"away": False, "status": "ok"}


async def test_without_a_media_server_nothing_is_away(admin_client):  # noqa: F811
    assert (await admin_client.get(URL)).json() == {"away": False, "status": "not_configured"}


async def test_only_an_administrator_is_answered(client):
    assert (await client.get(URL)).status_code == 401
