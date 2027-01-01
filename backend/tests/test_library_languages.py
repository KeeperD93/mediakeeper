"""Members read titles in their own language, whatever language the media server names them in,
and TMDB is not asked for those already in it."""
import json
from unittest.mock import AsyncMock

import pytest

from services.discord import payloads
from services.library_languages import LIBRARY_LANGUAGES_SETTING, named_in
from services.portal import available_localize, media_title_localize
from services.settings import get_setting, set_setting
from tests._library_inventory_helpers import MediaServer, episode, film, read

FILM = {"tmdb_id": 1, "media_type": "movie", "title": "From Emby", "overview": "From Emby", "emby_item_id": "f1"}


@pytest.fixture
def tmdb(monkeypatch):
    """TMDB naming any title in the language asked for."""
    async def detail(_kind, tmdb_id, _db=None, locale=None):
        return {"title": f"TMDB {tmdb_id} [{locale}]", "overview": f"TMDB [{locale}]"}

    asked = AsyncMock(side_effect=detail)
    for module in (available_localize, media_title_localize):
        monkeypatch.setattr(module, "get_media_detail", asked)
        monkeypatch.setattr(module, "_get_tmdb_key", AsyncMock(return_value="test-key"))
    monkeypatch.setattr(payloads, "get_media_detail", asked)
    monkeypatch.setattr(available_localize, "_meta_cache", {})
    monkeypatch.setattr(media_title_localize, "_title_cache", {})
    return asked


async def _media_server_in(db, *languages: str) -> None:
    await set_setting(db, LIBRARY_LANGUAGES_SETTING, json.dumps({f"lib{i}": lang for i, lang in enumerate(languages)}))


async def _two_libraries(db) -> None:
    """Films 1 and 2 and series s1 in French, film 3 and series s2 in English."""
    server = MediaServer(films=[film(1), film(2)], series=[episode(1)], films_en=[film(3)], shows=[episode(1, series="s2")])
    server.languages |= {"films_en": "en", "shows": "en"}
    await read(db, server)


async def _kept(db) -> dict:
    return json.loads(await get_setting(db, LIBRARY_LANGUAGES_SETTING))


async def test_the_hourly_pass_reads_the_language_of_each_library(db_session):
    server = MediaServer(films=[film(1)], series=[episode(1)], songs=[])
    server.types["songs"] = "music"
    server.languages = {"films": "pt-BR", "series": "", "songs": "de"}
    server.own_language = "EN"

    at = await read(db_session, server)
    # The one the server is set to stands in for the one a library has not.
    assert await _kept(db_session) == {"films": "pt-BR", "series": "EN"}

    server.languages["films"], server.own_language = "fr", None
    at = await read(db_session, server, at)
    # The server did not say: what was known is worth more than half an answer.
    assert await _kept(db_session) == {"films": "pt-BR", "series": "EN"}

    server.own_language = ""
    at = await read(db_session, server, at)
    assert await _kept(db_session) == {"films": "fr", "series": ""}

    server.titles = {}
    await read(db_session, server, at)
    # Still starting, it lists none: they are not gone for that.
    assert await _kept(db_session) == {"films": "fr", "series": ""}


@pytest.mark.parametrize(("languages", "locale", "asks"), [
    (["fr", "fr"], "fr", False), (["en"], "en", False), (["FR", "fr-CA"], "fr", False),
    # The titles of Emby in English, read by a French member, then the other way round.
    (["en"], "fr", True), (["fr"], "en", True),
    # Nobody told Emby a language: nothing says they are in that of the reader.
    ([""], "fr", True), ([""], "en", True), ([], "fr", True),
])
async def test_a_title_is_asked_to_tmdb_only_in_another_language(db_session, tmdb, languages, locale, asks):
    await _media_server_in(db_session, *languages)

    [shown] = await available_localize.localize_emby_items(db_session, [FILM], locale)
    [seen] = await media_title_localize.localize_titles(db_session, [FILM], locale, item_key="emby_item_id")

    named = f"TMDB 1 [{locale}]" if asks else "From Emby"
    assert (shown["title"], seen["title"]) == (named, named)
    assert shown["overview"] == (f"TMDB [{locale}]" if asks else "From Emby")
    assert tmdb.await_count == (2 if asks else 0)


@pytest.mark.parametrize(("locale", "asks"), [("fr", 0), ("en", 1)])
async def test_until_the_libraries_are_read_nothing_changes(db_session, tmdb, locale, asks):
    await available_localize.localize_emby_items(db_session, [FILM], locale)
    assert tmdb.await_count == asks


async def test_with_libraries_in_two_languages_each_title_goes_by_its_own(db_session, tmdb):
    await _two_libraries(db_session)
    items = [
        {**FILM, "tmdb_id": number, "media_type": kind, "emby_item_id": item}
        for number, kind, item in ((1, "movie", "f1"), (3, "movie", "f3"), (4, "tv", "s1"), (5, "tv", "s2"), (6, "movie", None))
    ]

    async def shown(locale: str) -> list[str]:
        return [item["title"] for item in await available_localize.localize_emby_items(db_session, items, locale)]

    # The last one is in no library read so far.
    assert await shown("fr") == ["From Emby", "TMDB 3 [fr]", "From Emby", "TMDB 5 [fr]", "TMDB 6 [fr]"]
    assert await shown("en") == ["TMDB 1 [en]", "From Emby", "TMDB 4 [en]", "From Emby", "TMDB 6 [en]"]
    assert await shown("de") == [f"TMDB {number} [de]" for number in (1, 3, 4, 5, 6)]


@pytest.mark.parametrize(("portal", "emby", "locale", "asks"), [
    ("fr", ["fr"], "fr", False),
    # One library in another language does not make those of the members foreign.
    ("fr", ["fr", "en"], "fr", False),
    # What arrives in the library is announced under the name Emby gives it.
    ("fr", ["en"], "fr", True),
    # The members of an English portal ask for titles in English.
    ("en", ["fr"], "fr", True), ("en", ["en"], "fr", True),
    ("fr", ["fr"], "en", True), ("en", ["en"], "en", True),
])
async def test_a_title_a_member_brought_is_in_the_language_of_the_portal(db_session, tmdb, portal, emby, locale, asks):
    await set_setting(db_session, "portal.default_language", portal)
    await _media_server_in(db_session, *emby)

    [shown] = await media_title_localize.localize_titles(db_session, [FILM], locale)

    assert shown["title"] == (f"TMDB 1 [{locale}]" if asks else "From Emby")
    assert tmdb.await_count == asks


@pytest.mark.parametrize(("emby", "lang", "name"), [
    ("en", "fr", "TMDB 1 [fr]"), ("fr", "fr", "From Emby"), ("en", "en", "From Emby"), ("fr", "en", "TMDB 1 [en]"),
])
async def test_an_announcement_is_in_the_language_of_its_channel(db_session, tmdb, emby, lang, name):
    await _media_server_in(db_session, emby)
    item = {"Id": "f1", "Name": "From Emby", "Overview": "From Emby"}

    text = await payloads._localized_media_text(item, "Movie", "1", "movie", lang, db_session)

    assert text["name"] == name


async def test_no_connection_is_held_while_tmdb_answers(db_session, tmdb, monkeypatch):
    held = []

    async def detail(*_args):
        held.append(db_session.in_transaction())
        return {"title": "Test Movie", "overview": ""}

    for module in (available_localize, media_title_localize):
        monkeypatch.setattr(module, "get_media_detail", detail)
    await available_localize.localize_emby_items(db_session, [FILM], "en")
    await media_title_localize.localize_titles(db_session, [FILM], "en")

    assert held == [False, False]


async def test_only_the_titles_asked_about_are_looked_for(db_session):
    await _two_libraries(db_session)

    named = await named_in(db_session, "fr", ["f1", "f3", "s1", None])
    assert (named.everywhere, named.somewhere, named.titles) == (False, True, {"f1", "s1"})
    assert (await named_in(db_session, "fr")).titles == frozenset()
