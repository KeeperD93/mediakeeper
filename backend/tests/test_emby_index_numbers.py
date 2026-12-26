"""The TMDB number of a title the media server gives none for: found by its IMDb number, then by its name."""
import unicodedata

import pytest
from sqlalchemy import select, update

from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.settings import Setting
from services.portal.emby_index import sync_emby_tmdb_index
from tests._answering_services import (  # noqa: F401 -- fixture
    each_failure,
    services,
    shelf,
)

FILMS, SHOWS = "/3/search/movie", "/3/search/tv"


def _film(number: int, name: str = "Test Movie", year: int | None = 2010, **numbers) -> dict:
    return {"Id": f"f{number}", "Type": "Movie", "Name": name, "ProductionYear": year, "ProviderIds": numbers}


def _show(number: int, name: str = "Test Show", year: int | None = 2010, **numbers) -> dict:
    return _film(number, name, year, **numbers) | {"Id": f"s{number}", "Type": "Series"}


def _hit(number: int, title: str = "Test Movie", date: str = "2010-05-01", original: str = "") -> dict:
    return {"id": number, "title": title, "original_title": original or title, "release_date": date}


def _apart(title: str) -> str:
    apart = unicodedata.normalize("NFD", title)
    assert apart != title
    return apart


async def _found(db) -> dict[str, int]:
    """What the pass of every few minutes finds: by item of the media server, its number."""
    await sync_emby_tmdb_index(db, recent_limit=50)
    return dict((await db.execute(select(EmbyTmdbIndex.emby_item_id, EmbyTmdbIndex.tmdb_id))).tuples().all())


def _asked_of_tmdb(services) -> list[str]:
    return [url.path for url in services.asked if url.host != "emby.test"]


async def test_the_number_the_media_server_gives_is_taken_as_it_is(services, db_session):
    services.gives["/Items"] = shelf([_film(1, Tmdb="11", Imdb="tt1"), _show(2, tmdb="12")])
    assert await _found(db_session) == {"f1": 11, "s2": 12}
    assert _asked_of_tmdb(services) == []


async def test_an_imdb_number_leads_to_the_title_of_its_kind(services, db_session):
    """TMDB numbers films and series apart."""
    both = {"movie_results": [{"id": 21}], "tv_results": [{"id": 22}]}
    services.gives |= {
        "/Items": shelf([_film(1, Imdb="tt1"), _show(2, imdb="tt2"), _film(3, Imdb="tt3", Tmdb="nonsense")]),
        "/3/find/tt1": both, "/3/find/tt2": both, "/3/find/tt3": both,
    }
    assert await _found(db_session) == {"f1": 21, "s2": 22, "f3": 21}


@pytest.mark.parametrize("answer", [{"movie_results": [], "tv_results": [{"id": 9}]}, 404, 503], ids=["of the other kind", "unknown", "refused"])
async def test_an_imdb_number_that_leads_nowhere_leaves_the_name(services, db_session, answer):
    services.gives |= {"/Items": shelf([_film(1, Imdb="tt1"), _film(2, Imdb="nm2")]), "/3/find/tt1": answer, FILMS: {"results": [_hit(31)]}}
    assert await _found(db_session) == {"f1": 31, "f2": 31}
    assert "/3/find/nm2" not in _asked_of_tmdb(services)  # the number of a person


@pytest.mark.parametrize(("name", "year", "hits", "number"), [
    ("Test Movie", 2010, [_hit(1, "Test Movie: The Return"), _hit(2)], 2),
    ("TEST  movie !", 2010, [_hit(1, "Test: Movie")], 1),
    ("Film d'essai", 2010, [_hit(1, "Test Movie", original="Film d’essai")], 1),
    ("Тест", 2010, [_hit(1, "Другой"), _hit(2, "тест")], 2),
    # A year apart: a film comes out later in another country.
    ("Test Movie", 2010, [_hit(1, date="2012-01-01"), _hit(2, date="2011-01-01")], 2),
    ("Test Movie", 2010, [_hit(1, date="2009-12-31")], 1),
    ("Test Movie", 2010, [_hit(1, date=""), _hit(2, date="2008-12-31")], None),
    ("Test Movie", 2010, [_hit(1, "Test Movies")], None),
    ("Test Movie", 2010, [*(_hit(number, "Other") for number in range(5)), _hit(9)], None),
    ("Test Movie", 2010, [], None),
    ("Test Movie", None, [_hit(1, date="1950-01-01")], 1),
    # As a Mac names a file: the accent comes after its letter.
    (_apart("Été à la mer"), 2010, [_hit(1, "Ete a la mer"), _hit(2, "ÉTÉ À LA MER")], 2),
    ("Été à la mer", 2010, [_hit(1, _apart("Été à la mer"))], 1),
    (_apart("바다"), 2010, [_hit(1, "바다")], 1),
    ("!!!", 2010, [_hit(1, "???"), _hit(2, "!!!")], 2),
    ("!!!", 2010, [_hit(1, "???", original="...")], None),
], ids=[
    "the whole name", "neither capitals nor signs", "the original name", "another alphabet", "the nearest year", "the year before",
    "no year near", "almost the name", "far in the list", "nothing", "a year nobody knows",
    "an accent apart", "an accent apart in TMDB", "syllables apart", "signs alone", "other signs",
])
async def test_a_name_leads_to_the_title_that_bears_it_that_year(services, db_session, name, year, hits, number):
    services.gives |= {"/Items": shelf([_film(1, name, year)]), FILMS: {"results": hits}}
    assert await _found(db_session) == ({"f1": number} if number else {})


async def test_tmdb_is_asked_for_the_accents_as_it_writes_them(services, db_session):
    services.gives |= {"/Items": shelf([_film(1, _apart("Été à la mer"))]), FILMS: {"results": []}}
    await _found(db_session)
    assert [url.params["query"] for url in services.asked if url.path == FILMS] == ["Été à la mer"]


async def test_a_name_is_looked_for_among_its_kind_and_its_year(services, db_session):
    held = {("Test Movie", "2010"): _hit(11), ("Test Show", "2015"): {"id": 12, "name": "Test Show", "first_air_date": "2015-01-01"}}
    services.gives |= {
        "/Items": shelf([_film(1), _show(2, year=2015)]),
        FILMS: lambda request: {"results": [held[request.url.params["query"], request.url.params["year"]]]},
        SHOWS: lambda request: {"results": [held[request.url.params["query"], request.url.params["first_air_date_year"]]]},
    }
    assert await _found(db_session) == {"f1": 11, "s2": 12}


@each_failure
async def test_a_title_tmdb_does_not_answer_for_waits_for_the_next_pass(services, db_session, failure):
    """The others are found, and it is once TMDB answers again."""
    services.gives |= {"/Items": shelf([_film(1, Imdb="tt1"), _film(2, Tmdb="12")]), "/3/find/tt1": failure, FILMS: failure}
    assert await _found(db_session) == {"f2": 12}
    services.gives["/3/find/tt1"] = {"movie_results": [{"id": 11}]}
    assert await _found(db_session) == {"f1": 11, "f2": 12}


async def test_without_a_key_only_the_numbers_given_are_known(services, db_session):
    await db_session.execute(update(Setting).where(Setting.key == "tmdb.api_key").values(value=""))
    await db_session.commit()
    services.gives["/Items"] = shelf([_film(1, Imdb="tt1"), _film(2), _film(3, Tmdb="13")])
    assert await _found(db_session) == {"f3": 13}
    assert _asked_of_tmdb(services) == []
