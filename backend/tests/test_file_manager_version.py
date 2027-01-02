"""Which version of the media manager an account opens, kept with its other preferences."""
import pytest

pytestmark = pytest.mark.asyncio
ROUTE = "/api/auth/preferences"


async def test_the_choice_is_kept_beside_the_others(authed_client):
    await authed_client.post(ROUTE, json={"particles": False})
    assert (await authed_client.post(ROUTE, json={"file_manager": "new"})).status_code == 200
    await authed_client.post(ROUTE, json={"glow": 0.5})

    kept = (await authed_client.get(ROUTE)).json()
    assert (kept["file_manager"], kept["particles"], kept["glow"]) == ("new", False, 0.5)


async def test_an_account_that_chose_nothing_has_no_version(authed_client):
    await authed_client.post(ROUTE, json={"glow": 0.5})
    assert "file_manager" not in (await authed_client.get(ROUTE)).json()


async def test_a_version_that_does_not_exist_is_refused(authed_client):
    assert (await authed_client.post(ROUTE, json={"file_manager": "later"})).status_code == 422


async def test_the_page_is_shown_around_once_whatever_the_browser(authed_client):
    assert "file_manager_tour" not in (await authed_client.get(ROUTE)).json()
    assert (await authed_client.post(ROUTE, json={"file_manager": "new"})).status_code == 200
    assert (await authed_client.post(ROUTE, json={"file_manager_tour": True})).status_code == 200
    kept = (await authed_client.get(ROUTE)).json()
    assert (kept["file_manager"], kept["file_manager_tour"]) == ("new", True)
