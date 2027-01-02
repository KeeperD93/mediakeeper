"""The names of files the page already knows the title and the number of: the settings saved for everyone do the rest."""
import pytest

pytestmark = pytest.mark.asyncio
NAMING, ROUTE = "/api/media/naming", "/api/media/naming/write"
EPISODE = {"is_series": True, "title": "Test Show", "year": 2005, "season": 1, "episode": 2, "name": "Pilot", "current": "a.mkv"}
FILM = {"is_series": False, "title": "Test Movie", "year": 2019, "current": "tm.mkv"}


async def _save(client, **changes):
    shown = (await client.get(NAMING)).json()
    assert (await client.put(NAMING, json={"settings": {**shown, **changes}, "replaces": shown})).status_code == 200


async def _names(client, *files, locale="fr"):
    answer = await client.post(ROUTE, json={"files": files}, headers={"x-mk-locale": locale})
    assert answer.status_code == 200
    return answer.json()["names"]


async def test_the_usual_names_when_nothing_was_saved(authed_client):
    without_a_year = {"is_series": False, "title": "Test Movie", "current": "tm.avi"}
    assert await _names(authed_client, EPISODE, FILM, without_a_year) == [
        "Test Show - S01E02 - Pilot.mkv", "Test Movie (2019).mkv", "Test Movie.avi",
    ]


async def test_the_saved_models_and_replacements_make_the_names(authed_client):
    await _save(
        authed_client, series="{title} {season}x{episode} {name} [{quality} {audio}]", movie="{year} - {title}", digits=3,
        rules=[
            {"find": "Pilot", "replace": "First"}, {"find": r"^(\d+) - (.*)$", "replace": r"\2, \1", "is_expression": True},
            {"find": "Test", "replace": "Never", "is_on": False},
        ],
    )
    episode = {**EPISODE, "current": "Test.Show.S01E02.VOSTFR.1080p.mkv"}
    assert await _names(authed_client, episode, FILM) == ["Test Show 01x002 First [1080p VOSTFR].mkv", "Test Movie, 2019.mkv"]


async def test_the_date_of_an_episode(authed_client):
    await _save(authed_client, series="{title} - {date}")
    assert await _names(authed_client, {**EPISODE, "date": "2005-03-08"}) == ["Test Show - 2005-03-08.mkv"]


@pytest.mark.parametrize(("locale", "label"), [("fr", "Version longue"), ("en", "Extended Cut")])
async def test_a_film_keeps_its_cut_unless_it_is_its_title(authed_client, locale, label):
    extended = {**FILM, "current": "Test.Movie.2019.EXTENDED.mkv"}
    titled = {**FILM, "title": "Le Montage", "original": "The Final Cut", "current": "The.Final.Cut.2019.mkv"}
    assert await _names(authed_client, extended, titled, locale=locale) == [
        f"Test Movie (2019) - {label}.mkv", "Le Montage (2019).mkv",
    ]


async def test_nothing_left_of_a_name(authed_client):
    await _save(authed_client, rules=[{"find": ".*", "replace": "", "is_expression": True}])
    assert await _names(authed_client, EPISODE) == [None]


@pytest.mark.parametrize("files", [[], [{**EPISODE, "title": ""}], [{**EPISODE, "other": 1}], [{**EPISODE, "season": -1}]])
async def test_what_the_page_cannot_send_is_refused(authed_client, files):
    assert (await authed_client.post(ROUTE, json={"files": files})).status_code == 422


async def test_only_an_administrator_asks_for_names(client):
    assert (await client.post(ROUTE, json={"files": [EPISODE]})).status_code == 401
