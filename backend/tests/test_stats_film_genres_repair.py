"""The genres of the imported films: from the media server that holds them, from TMDB for those that left it."""
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest

from models.playback_stats import PlaybackSession
from models.portal.removed_title import RemovedTitle
from services.portal.trophy_rules import RULES, load_player
from services.stats_aggregator import _media_server, film_genres, repair_film_genres
from tests._play_titles_helpers import (
    EMBY,
    HOUR,
    a_known_film,
    a_server,
    an_import,
    by_key,
)
from tests._portal_profile_helpers import make_portal_user

pytestmark = pytest.mark.asyncio
ENDED = datetime(2024, 5, 4, 22, tzinfo=UTC)
ACTION, COMEDY, DRAMA, THRILLER = 28, 35, 18, 53


def _film(key: str, item_id: str = "MOVIE-1", name: str = "Test Movie", **fields) -> PlaybackSession:
    """An imported one, watched to its end."""
    return an_import(key, item_id, item_name=name, **{
        "user_id": "emby-alice", "user_name": "alice", "runtime_ticks": HOUR, "ended_at": ENDED, **fields,
    })


def _played(key: str, genres: str | None, **fields) -> PlaybackSession:
    """One MediaKeeper recorded, under the words of the media server."""
    return _film(key, f"played-{key}", session_key=key, genres=genres, **fields)


def _held(item_id: str, *genres: str, name: str = "Test Movie", kind: str = "Movie") -> dict:
    return {"Id": item_id, "Type": kind, "Name": name, "Genres": list(genres)}


def _gone(item_id: str, *genre_ids: int, name: str = "Test Movie", tmdb_id: int = 1, **fields) -> RemovedTitle:
    return RemovedTitle(**{
        "emby_item_id": item_id, "tmdb_id": tmdb_id, "media_type": "movie", "title": name, "production_year": 1999,
        "genre_ids": list(genre_ids), **fields,
    })


async def _repair(db, server=None) -> dict:
    with patch.object(film_genres, "get_active_media_source", AsyncMock(return_value=EMBY if server else None)), \
         patch.object(_media_server, "get_internal_client", return_value=server):
        return await repair_film_genres(db)


async def _genres(db) -> dict[str, str | None]:
    return {key.removeprefix("js_"): genres for key, genres in (await by_key(db, PlaybackSession.genres)).items()}


async def test_imported_films_count_for_the_trophies_of_genres(db_session):
    """One still in the library, one that left it. Both were seen to the end, and counted for no genre."""
    alice = (await make_portal_user(db_session, username="alice"))[0].id
    db_session.add_all([
        a_known_film("MOVIE-1", "Test Movie"), _film("here"),
        _gone("MOVIE-2", DRAMA, COMEDY, name="Another Movie", tmdb_id=2), _film("gone", "MOVIE-2", "Another Movie"),
        _played("words", "Drame", completed_at=None, user_id="emby-bob", user_name="bob"),
    ])
    await db_session.commit()

    async def counted() -> list[int]:
        player = await load_player(db_session, alice, RULES)
        return [RULES[rule].read(player).value for rule in ("watch_movies", "genre_diversity")]
    assert await counted() == [2, 0]

    result = await _repair(db_session, a_server([_held("MOVIE-1", "Action", "Comédie")]))

    assert result == {"here": 1, "gone": 1}
    assert await _genres(db_session) == {"here": "Action,Comédie", "gone": "Drame,Comédie", "words": "Drame"}
    assert await counted() == [2, 3]


@pytest.mark.parametrize("told", [
    "another name", "another film of that name", "a series", "not in the index", "no genre", "gone", "given to another since",
])
async def test_a_film_in_doubt_keeps_none(db_session, told):
    """The id can be that of another title, on a server installed again."""
    if told != "not in the index":
        db_session.add(a_known_film("MOVIE-1", "Renamed" if told == "another name" else "Test Movie"))
    if told == "another film of that name":
        db_session.add(a_known_film("MOVIE-9", "Test Movie", 9))
    db_session.add(_film("play"))
    await db_session.commit()
    genres = [] if told == "no genre" else ["Action"]
    server = a_server([] if told == "gone" else [_held(
        "MOVIE-1", *genres, name="Renamed" if told in ("another name", "given to another since") else "Test Movie", kind="Series" if told == "a series" else "Movie",
    )])
    assert await _repair(db_session, server) == {"here": 0, "gone": 0}
    assert await _genres(db_session) == {"play": None}


async def test_only_imported_films_are_asked_about(db_session):
    """And one the media server has no genre of, less and less often."""
    db_session.add_all([a_known_film("MOVIE-1", "Test Movie"), a_known_film("MOVIE-2", "Another Movie", 2)])
    db_session.add_all([
        _film("known", genres="Horreur"), _film("collected", session_key="collected"), _film("empty", genres=""),
        _film("episode", item_type="Episode"), _film("without", "MOVIE-2", "Another Movie"),
    ])
    await db_session.commit()
    server = a_server([_held("MOVIE-1", "Action"), _held("MOVIE-2", name="Another Movie")])
    for _ in range(2):
        await _repair(db_session, server)
    assert await _genres(db_session) == {"known": "Horreur", "collected": None, "empty": "Action", "episode": None, "without": None}
    assert len(server.asked) == 1


@pytest.mark.parametrize(("borne", "given"), [
    ({"Comédie": 1, "Drame": 1}, "Drame,Comédie"),
    ({"Comedy": 1, "Drama": 1}, "Drama,Comedy"),
    # The media server changed its language: the word of most films.
    ({"Comédie,Drame": 1, "Comedy": 2}, "Drame,Comedy"),
    # No play bears the other: written in one language, it could be one more genre than there are.
    ({"comédie": 1, "Komödie": 5}, "comédie"),
    ({"Komödie,Horreur": 1}, None),
    ({}, None),
])
async def test_the_genres_of_a_film_that_left_take_the_words_already_borne(db_session, borne, given):
    db_session.add_all([_gone("MOVIE-1", DRAMA, COMEDY), _film("gone")])
    db_session.add_all(_played(f"{words}-{n}", words) for words, times in borne.items() for n in range(times))
    await db_session.commit()
    await _repair(db_session)
    assert (await _genres(db_session))["gone"] == given


async def test_the_words_are_those_of_the_films(db_session):
    """The series can bear those of another service, in another language: neither the word of most plays, nor any for
    a genre no film bears."""
    db_session.add_all([_gone("MOVIE-1", DRAMA, COMEDY), _film("gone"), _played("film", "Drame")])
    db_session.add_all(_played(f"episode-{n}", "Drama,Comedy", item_type="Episode") for n in range(5))
    await db_session.commit()
    await _repair(db_session)
    assert (await _genres(db_session))["gone"] == "Drame"


async def test_one_genre_in_two_languages_is_one_for_the_trophies(db_session):
    """Two films of the same three genres on one day. The media server names those of the film it holds in the language it
    speaks now, and most films were played when it spoke another."""
    alice = (await make_portal_user(db_session, username="alice"))[0].id
    db_session.add_all([
        a_known_film("MOVIE-1", "Test Movie"), _film("here"),
        _gone("MOVIE-2", ACTION, DRAMA, COMEDY, name="Another Movie", tmdb_id=2), _film("gone", "MOVIE-2", "Another Movie"),
    ])
    db_session.add_all(_played(f"words-{n}", "Action,Drama,Comedy", user_id="emby-bob", user_name="bob") for n in range(3))
    await db_session.commit()

    await _repair(db_session, a_server([_held("MOVIE-1", "Action", "Drame", "Comédie")]))

    genres = await _genres(db_session)
    assert (genres["here"], genres["gone"]) == ("Action,Drame,Comédie", "Action,Drama,Comedy")
    player = await load_player(db_session, alice, RULES)
    assert [RULES[rule].read(player).value for rule in ("genre_diversity", "secret_butterfly")] == [3, 0]


async def test_a_genre_whose_word_comes_later_is_added(db_session):
    """A history imported on the first day: hardly a film was played yet. In the meantime, the media server can have changed
    its language."""
    db_session.add_all([_gone("MOVIE-1", DRAMA, COMEDY), _film("gone"), _played("first", "Drame")])
    await db_session.commit()
    assert await _repair(db_session) == {"here": 0, "gone": 1}
    assert (await _genres(db_session))["gone"] == "Drame"

    db_session.add_all(_played(f"second-{n}", "Drama,Comedy") for n in range(3))
    await db_session.commit()
    assert await _repair(db_session) == {"here": 0, "gone": 1}
    assert (await _genres(db_session))["gone"] == "Drama,Comedy"
    assert await _repair(db_session) == {"here": 0, "gone": 0}


async def test_what_the_media_server_said_of_a_film_stays_once_it_left(db_session):
    """Its words can be those somebody chose."""
    db_session.add_all([
        _gone("MOVIE-1", DRAMA), _film("chosen", genres="Halloween,Drame"), _film("other", genres="Halloween"),
        _gone("MOVIE-2", DRAMA, name="Another Movie", tmdb_id=2), _film("collected", "MOVIE-2", "Another Movie", session_key="collected"),
    ])
    await db_session.commit()
    assert await _repair(db_session) == {"here": 0, "gone": 0}
    assert await _genres(db_session) == {"chosen": "Halloween,Drame", "other": "Halloween", "collected": None}


@pytest.mark.parametrize("told", ["another name", "another film of that name", "a series", "TMDB was not asked", "found by its name alone"])
async def test_a_film_that_left_and_is_in_doubt_keeps_none(db_session, told):
    db_session.add_all([_film("gone"), _played("words", "Drame"), _gone(
        "MOVIE-1", DRAMA, name="Renamed" if told == "another name" else "Test Movie",
        **{
            "a series": {"media_type": "tv"}, "TMDB was not asked": {"genre_ids": None}, "found by its name alone": {"production_year": None},
        }.get(told, {}),
    )])
    if told == "another film of that name":
        db_session.add(_gone("MOVIE-9", ACTION, tmdb_id=9))
    await db_session.commit()
    assert await _repair(db_session) == {"here": 0, "gone": 0}
    assert (await _genres(db_session))["gone"] is None


async def test_a_silent_media_server_leaves_the_films_that_left_their_turn(db_session):
    db_session.add_all([
        a_known_film("MOVIE-1", "Test Movie"), _film("here"), _played("words", "Thriller", started_at=ENDED - timedelta(days=1)),
        _gone("MOVIE-2", THRILLER, name="Another Movie", tmdb_id=2), _film("gone", "MOVIE-2", "Another Movie"),
    ])
    await db_session.commit()
    assert await _repair(db_session, a_server(fail_from=1)) == {"here": 0, "gone": 1}
    assert await _genres(db_session) == {"here": None, "gone": "Thriller", "words": "Thriller"}
