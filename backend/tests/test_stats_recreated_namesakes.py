"""Two titles can bear one name: the history of the one that left is not given to the other.

The name of a title is only where to look. What was played has to be what is there now, and
the history stays as it is whenever that is not certain.
"""
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from models.healthcheck import HealthCheckResult
from models.playback_stats import PlaybackSession
from tests._recreated_series_helpers import read, shelve_films
from tests._stats_recreated_helpers import (
    RUNTIME,
    _client,
    _episode,
    _movie,
    _run,
    _title,
)

pytestmark = pytest.mark.asyncio

SERIES = ({"Id": "series-new", "Name": "Test-Series", "ProductionYear": 2023},)
SECOND = 10_000_000


def _film(item_id="film-2021", *, file_name=None, **values):
    """The film the library holds now."""
    item = {"Id": item_id, "Name": "Test Movie", "ProductionYear": 2021, **values}
    return {**item, "MediaSources": [{"Path": f"/media/Movies/{item_id}/{file_name}"}]} if file_name else item


def _listed(item_id, number, *, file_name=None, **values):
    item = {"Id": item_id, "ParentIndexNumber": 1, "IndexNumber": number, **values}
    return {**item, "Path": f"/media/Series/Test Series/{file_name}"} if file_name else item


async def _relink(db, *plays, movies=(), episodes=()):
    db.add_all(plays)
    await db.commit()
    client = _client(series=SERIES, movies=movies, episodes=episodes, names={"series-new": "Test-Series"})
    return await _run(db, client, apply=True)


async def _history(db) -> dict[str, tuple[str, str | None]]:
    rows = await db.execute(select(PlaybackSession.session_key, PlaybackSession.item_id, PlaybackSession.series_name))
    return {key: (item_id, series_name) for key, item_id, series_name in rows}


@pytest.mark.parametrize(("play", "film"), [
    # A remake, however close its length.
    ({"runtime": RUNTIME * 88 // 100}, {}),
    ({"runtime": RUNTIME * 99 // 100}, {}),
    # As long, but the file played says which one it was.
    ({"file_name": "Test Movie (1984).mkv"}, {}),
    # Nothing to compare: imported from another tool, or a server that does not say.
    ({"runtime": 0}, {}),
    ({}, {"RunTimeTicks": None}),
    # A name many files bear.
    ({"file_name": "movie.mkv", "runtime": RUNTIME // 2}, {"file_name": "movie.mkv"}),
    ({"file_name": "movie.mkv"}, {"file_name": "movie.mkv", "RunTimeTicks": None}),
])
async def test_a_film_that_left_keeps_its_history(db_session, play, film):
    out = await _relink(db_session, _movie("k1", "film-1984", **play), movies=[_film(**film)])

    assert (out["paired"], out["applied"]) == (0, False)
    assert out["skipped_titles"] == [{"title": "Test Movie", "reason": "title_uncertain", "kind": "movie", "count": 1}]
    assert await _history(db_session) == {"k1": ("film-1984", None)}


@pytest.mark.parametrize(("play", "film"), [
    ({}, {}),
    ({"runtime": RUNTIME - SECOND}, {}),
    ({"file_name": "Test Movie (2021).mkv", "runtime": RUNTIME // 2}, {}),  # a longer cut now
    ({"file_name": "Test Movie (2021).mkv"}, {"RunTimeTicks": None}),
    ({"file_name": "Test.Movie.mkv"}, {"file_name": "Test.Movie.mkv"}),
])
async def test_a_film_recreated_takes_its_history_back(db_session, play, film):
    out = await _relink(db_session, _movie("k1", "old", **play), movies=[_film(**film)])

    assert out["applied"] is True
    assert await _history(db_session) == {"k1": ("film-2021", None)}


async def test_between_two_copies_of_a_film_only_the_file_decides(db_session):
    films = [_film("copy-hd", file_name="Test.Movie.HD.mkv"), _film("copy-4k", file_name="Test.Movie.4K.mkv")]
    out = await _relink(
        db_session, _movie("k1", "old-1", file_name="Test.Movie.4K.mkv"), _movie("k2", "old-2"), movies=films,
    )

    assert out["skipped_titles"][0]["reason"] == "several_movies"
    assert await _history(db_session) == {"k1": ("copy-4k", None), "k2": ("old-2", None)}


async def test_an_id_that_was_two_films_moves_to_neither(db_session):
    """A server installed again gave the id of one film to another."""
    out = await _relink(
        db_session,
        _movie("before", "4521", name="Other Movie", runtime=RUNTIME // 2), _movie("since", "4521"),
        movies=[_film()],
    )

    assert out["skipped_titles"][0]["reason"] == "title_uncertain"
    assert {item_id for item_id, _ in (await _history(db_session)).values()} == {"4521"}


@pytest.mark.parametrize("before", [
    lambda: _movie("before", "4521"),
    lambda: _episode("before", "4521", 1, 1, series_name=None),
    lambda: _episode("before", "4521", 1, 1, series_name="Other Series"),
    lambda: _episode("before", "4521", 2, 1),
], ids=["a film", "an unknown series", "another series", "another number"])
async def test_an_id_that_was_two_titles_moves_to_neither(db_session, before):
    out = await _relink(
        db_session, before(), _episode("since", "4521", 1, 1), _episode("next", "old-2", 1, 2),
        movies=[_film()],
        episodes=[_listed("new-1", 1), _listed("new-2", 2), {**_listed("new-s2", 1), "ParentIndexNumber": 2}],
    )

    assert [title["reason"] for title in out["skipped_titles"]] == ["title_uncertain"]
    history = await _history(db_session)
    assert (history["before"][0], history["since"][0], history["next"][0]) == ("4521", "4521", "new-2")


async def test_a_series_that_left_keeps_its_history_and_its_name(db_session):
    """The remake holds to the same length: its stories are not the same."""
    db_session.add(HealthCheckResult(
        item_id="gone", item_name="Episode 1", item_type="Episode",
        series_id="series-old", series_name="Test Series", severity="warning",
    ))
    plays = [_episode(f"k{n}", f"old-{n}", 1, n) for n in range(1, 25)]
    out = await _relink(
        db_session, *plays,
        episodes=[_listed(f"new-{n}", n, Name=_title(n) if n < 5 else f"Another Story {n}") for n in range(1, 25)],
    )

    assert (out["paired"], out["applied"], out["renamed_series"]) == (0, False, [])
    assert {title["reason"] for title in out["skipped_titles"]} == {"title_uncertain"}
    assert await _history(db_session) == {f"k{n}": (f"old-{n}", "Test Series") for n in range(1, 25)}
    assert (await db_session.execute(select(HealthCheckResult.series_id))).scalar_one() == "series-old"


async def test_an_episode_that_differs_neither_holds_nor_splits_its_series(db_session):
    """Its number was given to another: it stays on its id, under the name of the others."""
    plays = [_episode(f"k{n}", f"old-{n}", 1, n) for n in range(1, 13)]
    out = await _relink(
        db_session, *plays,
        episodes=[_listed(f"new-{n}", n, **({"Name": "Another Story"} if n == 3 else {})) for n in range(1, 13)],
    )

    assert (out["paired"], out["skipped"]) == (11, 1)
    assert await _history(db_session) == {
        f"k{n}": ("old-3" if n == 3 else f"new-{n}", "Test-Series") for n in range(1, 13)
    }


async def test_an_episode_whose_file_was_replaced_follows_with_all_its_plays(db_session):
    """Two runtimes under one id, whichever the library holds now."""
    out = await _relink(
        db_session,
        _episode("first", "old-1", 1, 1, title="Episode 1", runtime=RUNTIME),
        _episode("again", "old-1", 1, 1, title="Episode 1", runtime=RUNTIME // 2),
        _episode("next", "old-2", 1, 2),
        episodes=[_listed("new-1", 1, RunTimeTicks=RUNTIME // 2), _listed("new-2", 2)],
    )

    assert out["paired"] == 2
    assert {item_id for item_id, _ in (await _history(db_session)).values()} == {"new-1", "new-2"}


async def test_a_series_without_titles_is_known_by_the_runtimes_of_its_files(db_session):
    def listing(gap):
        return [_listed(f"new-{n}", n, Name=f"Épisode {n}", RunTimeTicks=RUNTIME + (30 * n + gap) * SECOND) for n in (1, 2, 3)]

    plays = [_episode(f"k{n}", f"old-{n}", 1, n, title=f"Episode {n}", runtime=RUNTIME + 30 * n * SECOND) for n in (1, 2, 3)]
    out = await _relink(db_session, *plays, episodes=listing(gap=5))
    assert (out["paired"], {title["reason"] for title in out["skipped_titles"]}) == (0, {"title_uncertain"})

    out = await _relink(db_session, episodes=listing(gap=0))
    assert out["paired"] == 3


@pytest.mark.parametrize("play", [
    {"file_name": "S01E01.mkv", "runtime": RUNTIME // 2},  # a name many files bear
    {"file_name": "Test Series - S01E01.mkv"},
    {"runtime": 0},
])
async def test_an_episode_nothing_speaks_for_stays(db_session, play):
    out = await _relink(
        db_session, _episode("k1", "old-1", 1, 1, title="Episode 1", **play),
        episodes=[_listed("new-1", 1, file_name="S01E01.mkv")],
    )

    assert out["skipped_titles"][0]["reason"] == "title_uncertain"
    assert await _history(db_session) == {"k1": ("old-1", "Test Series")}


async def test_a_series_of_more_than_five_hundred_episodes_is_read_whole(db_session):
    out = await _relink(
        db_session, _episode("k1", "old-600", 1, 600), episodes=[_listed(f"new-{n}", n) for n in range(1, 601)],
    )

    assert out["applied"] is True
    assert await _history(db_session) == {"k1": ("new-600", "Test-Series")}


async def test_a_title_the_server_fails_on_is_asked_once_and_left_as_it_is(db_session):
    """Every id of it would otherwise wait for its own time out."""
    db_session.add_all([
        *(_episode(f"k{n}", f"old-{n}", 1, n) for n in range(1, 41)),
        _movie("film", "film-1"), _movie("film again", "film-2"),
    ])
    await db_session.commit()
    before = await _history(db_session)
    client, asked = _client(series=SERIES), []
    answer = client.get.side_effect

    async def get(url, params=None, headers=None):
        if "/Episodes" in url or params.get("IncludeItemTypes") == "Movie":
            asked.append(url)
            raise TimeoutError
        return await answer(url, params=params, headers=headers)

    client.get = AsyncMock(side_effect=get)
    out = await _run(db_session, client, apply=True)

    assert len(asked) == 2
    assert (out["skipped"], {title["reason"] for title in out["skipped_titles"]}) == (42, {"lookup_failed"})
    assert await _history(db_session) == before


def _translated(item_id="film-new", *, seconds=6000.25, **values):
    """The same film, under its name in another language."""
    return _film(item_id, Name="Le Film d'essai", OriginalTitle="Test-Movie", RunTimeTicks=round(seconds * SECOND), **values)


LENGTH = round(6000.25 * SECOND)


@pytest.mark.parametrize(("runtime", "films", "expected"), [
    (LENGTH, [_translated()], "film-new"),
    (LENGTH, [_film("remake", ProductionYear=2024, RunTimeTicks=LENGTH // 2), _translated()], "film-new"),
    # Another cut, or another film of the same year: the year in the name of the file is not enough here.
    (LENGTH, [_translated(seconds=6000.5)], "old"),
    # What a catalogue says of both.
    (6000 * SECOND, [_translated(seconds=6000)], "old"),
    (0, [_translated()], "old"),
    # The name played is neither its name nor the original one.
    (LENGTH, [{**_translated(), "OriginalTitle": "Test Movie Returns"}], "old"),
    (LENGTH, [_translated("copy-1"), _translated("copy-2")], "old"),
], ids=["the same file", "next to a remake", "another length", "a round length", "no length", "another name", "two copies"])
async def test_a_film_translated_is_known_by_its_file(db_session, runtime, films, expected):
    await read(db_session)
    await shelve_films(db_session, *films)
    await _relink(db_session, _movie("k1", "old", file_name="Test Movie (2021).mkv", runtime=runtime), movies=films)
    assert await _history(db_session) == {"k1": (expected, None)}


async def test_a_film_waits_for_its_library_alone_under_another_name(db_session):
    """Titles are on their way in the one that holds it, then in the other."""
    await shelve_films(db_session, _translated(), library_id="films")
    await read(db_session)
    await read(db_session, "films", quiet_readings=0)
    out = await _relink(db_session, _movie("k1", "old", runtime=LENGTH), movies=[_translated()])
    assert (out["paired"], out["skipped_titles"][0]["reason"]) == (0, "movie_not_found")

    await read(db_session, quiet_readings=0)
    await read(db_session, "films")
    assert (await _relink(db_session, movies=[_translated()]))["paired"] == 1


async def test_a_film_its_own_name_denied_is_not_taken_by_its_original_one(db_session):
    """A remake that lasts as long, and the year in the name of the file played says it is not that one."""
    remake = _film("remake", OriginalTitle="Test Movie", RunTimeTicks=LENGTH)
    await read(db_session)
    await shelve_films(db_session, remake)
    out = await _relink(db_session, _movie("k1", "old", file_name="Test Movie (1984).mkv", runtime=LENGTH), movies=[remake])
    assert (out["paired"], out["skipped_titles"][0]["reason"]) == (0, "title_uncertain")
