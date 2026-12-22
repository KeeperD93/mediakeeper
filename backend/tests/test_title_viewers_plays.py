"""Which plays belong to a film: two clues that agree, or nobody."""
import pytest

from services.portal.title_viewers import get_title_viewers
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token
from tests._title_viewers_helpers import (
    FILM_ID,
    FILM_URL,
    film_viewers,
    index,
    play,
    serve_films,
)

pytestmark = pytest.mark.asyncio


async def _alice_played(db, **kw) -> list[str]:
    """Whether the page shows Alice after this one play."""
    await make_portal_user(db, username="alice")
    await play(db, "alice", **kw)
    return list(await film_viewers(db))


@pytest.mark.parametrize("play_of", [
    {"runtime": 6001},
    # Replaced by a longer cut: the year of the file played is that of the film.
    {"runtime": 5000, "file_name": "Test Movie (2021) 1080p.mkv"},
    {"imported": True, "file_name": "Test.Movie.2021.mkv"},
])
async def test_a_film_recreated_and_not_played_since_is_known_by_its_runtime_or_its_year(db_session, monkeypatch, play_of):
    await index(db_session, "film-new", year=2021)
    serve_films(monkeypatch, {"film-new": 6000})

    assert await _alice_played(db_session, item="film-dropped", **play_of) == ["alice"]


async def test_a_play_only_the_media_server_can_settle_says_when_it_is_silent(client, db_session, monkeypatch):
    """As for a series: an answer without them would pass for « nobody else »."""
    await index(db_session, "film-1")
    for name in ("alice", "boss"):
        await make_portal_user(db_session, username=name, role="admin")
    client.cookies.set(PORTAL_COOKIE, portal_token("boss"))
    serve_films(monkeypatch, 503)

    await play(db_session, "boss", item="film-1")
    assert [viewer["display_name"] for viewer in (await client.get(FILM_URL)).json()["viewers"]] == ["boss"]

    await play(db_session, "alice", item="film-dropped")
    refused = await client.get(FILM_URL)
    assert (refused.status_code, refused.json()) == (503, {"detail": "emby_unreachable"})


@pytest.mark.parametrize("play_of", [
    # The film it replaced, gone since; its file sometimes says so.
    {"item": "film-1984", "runtime": 8220},
    {"item": "film-1984", "runtime": 6002},
    {"item": "film-1984", "file_name": "Test Movie (1984).mkv"},
    # A recording the library holds, without a TMDB number.
    {"item": "gala", "runtime": 1800, "share": 0.3},
    # An id the server gave to another title once it was reinstalled.
    {"item": "film-1", "item_name": "Other Movie", "runtime": 6090},
    {"item": "film-1", "item_name": "Other Movie", "runtime": 6090, "file_name": "Other Movie (2021).mkv"},
    # A song, which an import files among the films.
    {"item": "song-7", "share": 0.04, "imported": True},
    {"item": "film-1", "item_name": "Other Movie", "imported": True},
])
async def test_whoever_watched_something_else_is_not_shown(db_session, monkeypatch, play_of):
    await index(db_session, "film-1", year=2021)
    serve_films(monkeypatch, {"film-1": 6000})

    assert await _alice_played(db_session, **play_of) == []


async def test_a_film_renamed_since_keeps_its_plays(db_session, monkeypatch):
    await index(db_session, "film-1")
    serve_films(monkeypatch, {"film-1": 6000})

    assert await _alice_played(db_session, item="film-1", item_name="Old Spelling") == ["alice"]


async def test_the_media_server_is_only_asked_when_a_play_is_in_doubt(db_session, monkeypatch):
    await index(db_session, "film-1")
    client = serve_films(monkeypatch, {"film-1": 6000})

    assert await _alice_played(db_session, item="film-1") == ["alice"]
    client.get.assert_not_awaited()


async def test_two_versions_and_a_recreated_film_are_one_title(db_session, monkeypatch):
    """The play on the id the server dropped has the runtime of the others."""
    await index(db_session, "film-new", "film-4k")
    serve_films(monkeypatch, {})
    await make_portal_user(db_session, username="alice")
    for days, item in enumerate(("film-dropped", "film-new", "film-4k")):
        await play(db_session, "alice", item=item, days=days)

    alice = (await film_viewers(db_session))["alice"]
    assert (alice["completions"], alice["launches"], alice["watched_seconds"]) == (3, 3, 18000)


async def test_a_namesake_keeps_its_own_plays(db_session):
    await index(db_session, "film-1")
    await index(db_session, "remake", tmdb_id=54321)
    await make_portal_user(db_session, username="alice")
    await play(db_session, "alice", item="film-1")
    await play(db_session, "alice", item="remake", days=1)
    await play(db_session, "alice", item="film-dropped", days=2)  # of either: nobody can tell

    assert (await film_viewers(db_session))["alice"]["launches"] == 1


async def test_a_film_once_mistaken_for_this_one_stays_out(db_session):
    """The media server named it wrongly at the time, and knows better since."""
    await index(db_session, "film-1")
    await index(db_session, "mistaken", tmdb_id=1, title="Other Movie")
    await make_portal_user(db_session, username="alice")
    await play(db_session, "alice", item="film-1")
    await play(db_session, "alice", item="mistaken", item_name="Test Movie", days=1)

    assert (await film_viewers(db_session))["alice"]["launches"] == 1


async def test_an_episode_of_a_series_bearing_the_name_stays_out(db_session):
    await index(db_session, "film-1")
    await index(db_session, "series-item", tmdb_id=1, media_type="tv", title="Test Movie")
    await make_portal_user(db_session, username="alice")
    await play(db_session, "alice", item="film-1")
    await play(db_session, "alice", item="episode-1", item_type="Episode", series_name="Test Movie", days=1)

    assert (await film_viewers(db_session))["alice"]["launches"] == 1


async def test_a_title_the_library_does_not_hold_has_no_viewer(db_session):
    assert await get_title_viewers(db_session, "movie", FILM_ID, "fr") == {"viewers": [], "episodes_available": None}
