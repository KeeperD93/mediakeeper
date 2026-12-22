"""Two titles can bear one name: the history of the one that left is not given to the other.

Rewriting it cannot be undone, so the name of a title is only where to look. Its file or its
runtime has to agree, and the history stays as it is whenever they do not.
"""
import pytest
from sqlalchemy import select

from models.healthcheck import HealthCheckResult
from models.playback_stats import PlaybackSession
from tests._stats_recreated_helpers import RUNTIME, _client, _episode, _movie, _run

pytestmark = pytest.mark.asyncio

SERIES = ({"Id": "series-new", "Name": "Test-Series", "ProductionYear": 2023},)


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
    # A remake, longer or shorter than the film it replaced.
    ({"runtime": RUNTIME * 88 // 100}, {}),
    # As long, but the file played says which one it was.
    ({"file_name": "Test Movie (1984).mkv"}, {}),
    # Nothing to compare: imported from another tool, or a server that does not say.
    ({"runtime": 0}, {}),
    ({}, {"RunTimeTicks": None}),
    # A name many files bear.
    ({"file_name": "movie.mkv", "runtime": RUNTIME // 2}, {"file_name": "movie.mkv"}),
])
async def test_a_film_that_left_keeps_its_history(db_session, play, film):
    out = await _relink(db_session, _movie("k1", "film-1984", **play), movies=[_film(**film)])

    assert (out["paired"], out["applied"]) == (0, False)
    assert out["skipped_titles"] == [{"item_id": "film-1984", "title": "Test Movie", "reason": "title_uncertain"}]
    assert await _history(db_session) == {"k1": ("film-1984", None)}


@pytest.mark.parametrize(("play", "film"), [
    ({}, {}),
    ({"runtime": RUNTIME * 99 // 100}, {}),  # another copy
    ({"file_name": "Test Movie (2021).mkv"}, {}),
    ({"file_name": "Test.Movie.mkv"}, {"file_name": "Test.Movie.mkv", "RunTimeTicks": None}),
])
async def test_a_film_recreated_takes_its_history_back(db_session, play, film):
    out = await _relink(db_session, _movie("k1", "old", **play), movies=[_film(**film)])

    assert out["applied"] is True
    assert await _history(db_session) == {"k1": ("film-2021", None)}


async def test_between_two_films_of_the_name_only_the_file_decides(db_session):
    films = [_film(file_name="Test.Movie.mkv"), _film("film-1984", file_name="Old.Movie.mkv")]
    out = await _relink(
        db_session, _movie("k1", "old-1", file_name="Old.Movie.mkv"), _movie("k2", "old-2"), movies=films,
    )

    assert out["skipped_titles"][0]["reason"] == "movie_not_found"
    assert await _history(db_session) == {"k1": ("film-1984", None), "k2": ("old-2", None)}


async def test_a_series_that_left_keeps_its_history_and_its_name(db_session):
    """One episode lasts as long as that of the remake: the others tell it was chance."""
    db_session.add(HealthCheckResult(
        item_id="gone", item_name="Episode 1", item_type="Episode",
        series_id="series-old", series_name="Test Series", severity="warning",
    ))
    plays = [_episode(f"k{n}", f"old-{n}", 1, n, runtime=RUNTIME if n == 2 else RUNTIME // 2) for n in (1, 2, 3)]
    out = await _relink(db_session, *plays, episodes=[_listed(f"new-{n}", n) for n in (1, 2, 3)])

    assert (out["paired"], out["applied"], out["renamed_series"]) == (0, False, {})
    assert {title["reason"] for title in out["skipped_titles"]} == {"title_uncertain"}
    assert await _history(db_session) == {f"k{n}": (f"old-{n}", "Test Series") for n in (1, 2, 3)}
    assert (await db_session.execute(select(HealthCheckResult.series_id))).scalar_one() == "series-old"


async def test_the_file_still_speaks_for_an_episode_among_doubtful_ones(db_session):
    out = await _relink(
        db_session,
        _episode("known", "old-1", 1, 1, file_name="Test.Series.S01E01.mkv"),
        _episode("as-long", "old-2", 1, 2),
        _episode("other", "old-3", 1, 3, runtime=RUNTIME // 2),
        episodes=[_listed("new-1", 1, file_name="Test.Series.S01E01.mkv"), _listed("new-2", 2), _listed("new-3", 3)],
    )

    assert out["applied"] is True
    assert await _history(db_session) == {
        "known": ("new-1", "Test Series"), "as-long": ("old-2", "Test Series"), "other": ("old-3", "Test Series"),
    }


@pytest.mark.parametrize("play", [
    {"file_name": "S01E01.mkv", "runtime": RUNTIME // 2},  # a name many files bear
    {"file_name": "Test Series (1999) - S01E01.mkv"},
    {"runtime": 0},
])
async def test_an_episode_nothing_speaks_for_stays(db_session, play):
    out = await _relink(
        db_session, _episode("k1", "old-1", 1, 1, **play), episodes=[_listed("new-1", 1, file_name="S01E01.mkv")],
    )

    assert out["skipped_titles"][0]["reason"] == "title_uncertain"
    assert await _history(db_session) == {"k1": ("old-1", "Test Series")}


async def test_a_series_of_more_than_five_hundred_episodes_is_read_whole(db_session):
    out = await _relink(
        db_session, _episode("k1", "old-600", 1, 600), episodes=[_listed(f"new-{n}", n) for n in range(1, 601)],
    )

    assert out["applied"] is True
    assert await _history(db_session) == {"k1": ("new-600", "Test-Series")}
