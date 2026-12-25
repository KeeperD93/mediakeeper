"""The streaming platforms of the portal are those of the country of the instance, as TMDB knows them."""
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from constants.countries import COUNTRY_SETTING
from constants.platforms import PLATFORMS
from services.portal import discover_categories, discover_lists, platforms
from services.portal.adult_marks_cache import confirmed_marks
from services.settings import set_setting
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token

_CARDS = Path(__file__).resolve().parents[2] / "frontend/src/constants/portal-home.ts"
ALL = list(PLATFORMS)
FRENCH = {"adn", "canal", "arte", "tf1plus"}
# What TMDB lists for each country: Prime Video bears another number in Germany, the United
# States and Japan, and Hulu serves the last two.
FILMS = {
    "FR": [8, 119, 337, 1899, 350, 531, 283, 381, 234, 11, 999],
    "DE": [8, 9, 337, 350, 531, 11, 234, 415],
    "US": [8, 9, 337, 1899, 350, 1770, 11, 15],
    "JP": [8, 9, 337, 350, 15],
}
SERIES = {"FR": [8, 415, 1754], "DE": [283], "US": [283], "JP": [8]}


class Tmdb:
    def __init__(self):
        self.asked: list[tuple[str, dict]] = []
        self.status = 200

    async def get(self, url, *, params, **_request):
        address = url.split("/3/")[1]
        self.asked.append((address, params))
        listed = FILMS if address.endswith("movie") else SERIES
        results = [{"provider_id": number} for number in listed.get(params["watch_region"], [])]
        if address.startswith("discover"):
            results = []
        return SimpleNamespace(status_code=self.status, json=lambda: {"results": results, "total_pages": 1})


@pytest.fixture
def tmdb(monkeypatch):
    fake = Tmdb()

    async def key(_db=None):
        return "test-key"

    for module in (platforms, discover_categories):
        monkeypatch.setattr(module, "get_external_client", lambda: fake)
    for module in (discover_lists, discover_categories):
        monkeypatch.setattr(module, "_get_tmdb_key", key)
    return fake


@pytest.fixture
async def member(client, db_session):
    user, _ = await make_portal_user(db_session, username="alice")
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))
    await confirmed_marks(db_session)
    return client


async def _shown(member) -> list[str]:
    answer = await member.get("/api/portal/catalog/platforms")
    assert answer.status_code == 200, answer.text
    return answer.json()["items"]


async def test_nothing_changes_for_an_instance_in_french(member, tmdb):
    assert await _shown(member) == ALL


@pytest.mark.parametrize(("country", "shown"), [
    ("DE", {"netflix", "prime", "disney", "apple", "paramount", "crunchyroll", "mubi"}),
    ("US", {"netflix", "prime", "disney", "max", "apple", "paramount", "crunchyroll", "mubi", "hulu"}),
    ("JP", {"netflix", "prime", "disney", "apple", "hulu"}),
    # TMDB knows of nothing there.
    ("AQ", set()),
])
async def test_a_country_shows_its_own(member, db_session, tmdb, country, shown):
    await set_setting(db_session, COUNTRY_SETTING, country)

    assert set(await _shown(member)) == shown
    assert not shown & FRENCH


async def test_a_country_to_choose_shows_none_and_asks_nothing(member, db_session, tmdb):
    await set_setting(db_session, COUNTRY_SETTING, "")

    assert await _shown(member) == []
    assert (await member.get("/api/portal/catalog/browse-platform/netflix")).json()["items"] == []
    assert tmdb.asked == []


async def test_tmdb_is_asked_once_a_day_for_a_country(member, db_session, tmdb):
    for _ in range(3):
        await _shown(member)
    assert len(tmdb.asked) == 2

    await set_setting(db_session, COUNTRY_SETTING, "DE")
    assert "tf1plus" not in await _shown(member)


async def test_an_outage_shows_those_of_france_and_none_elsewhere(member, db_session, tmdb):
    """France always showed its own: an outage takes nothing from it. Of another country, nothing is known."""
    tmdb.status = 500
    assert "netflix" in await _shown(member)

    await set_setting(db_session, COUNTRY_SETTING, "DE")
    assert await _shown(member) == []


@pytest.mark.parametrize(("country", "platform", "watch_region"), [
    ("FR", "prime", "FR"), ("DE", "prime", "DE"), ("FR", "hulu", "US"), ("JP", "hulu", "JP"),
])
async def test_a_page_lists_the_titles_of_the_country(member, db_session, tmdb, country, platform, watch_region):
    await set_setting(db_session, COUNTRY_SETTING, country)

    answer = await member.get(f"/api/portal/catalog/browse-platform/{platform}")

    assert answer.status_code == 200, answer.text
    assert {address for address, _ in tmdb.asked} == {"discover/movie", "discover/tv"}
    for _, params in tmdb.asked:
        assert (params["watch_region"], params["region"]) == (watch_region, country)
        assert params["with_watch_providers"] == {"prime": "119|9", "hulu": "15"}[platform]


async def test_the_page_of_a_french_platform_is_empty_elsewhere(member, db_session, tmdb):
    await set_setting(db_session, COUNTRY_SETTING, "DE")

    page = (await member.get("/api/portal/catalog/browse-platform/tf1plus")).json()

    assert (page["items"], page["has_more"], tmdb.asked) == ([], False, [])


async def test_a_platform_nobody_knows_is_not_found(member, tmdb):
    assert (await member.get("/api/portal/catalog/browse-platform/119")).status_code == 404


@pytest.mark.parametrize(("country", "region"), [("FR", "FR"), ("DE", "DE"), ("", None)])
async def test_the_categories_go_by_the_country_whatever_the_reader_speaks(member, db_session, tmdb, country, region):
    await set_setting(db_session, COUNTRY_SETTING, country)

    await member.get("/api/portal/catalog/category/upcoming", headers={"X-MK-Locale": "en"})

    assert [params.get("region") for _, params in tmdb.asked] == [region]


def test_the_interface_has_a_card_for_each():
    cards = _CARDS.read_text(encoding="utf-8").split("PLATFORMS: readonly")[1]
    assert re.findall(r"key: '(\w+)'", cards) == ALL
