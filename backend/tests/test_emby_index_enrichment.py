"""The index asks TMDB about the titles somebody watched first, and once each."""
import logging
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select, update

from constants.full_recalc import RECALC_AWAITED_KEY
from core.datetimes import to_utc
from models.playback_stats import PlaybackSession
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.removed_title import RemovedTitle
from services.portal.emby_index import (
    _enrich,
    _sync,
    _upsert_index,
    ask_about_all_watched,
    sync_emby_tmdb_index,
)
from services.settings import set_setting

SAGA = {
    "original_language": "en", "belongs_to_collection": {"id": 77, "name": "Test Saga"},
    "genres": [{"id": 27, "name": "Horror"}, {"id": 53, "name": "Thriller"}],
    "keywords": {"keywords": [{"id": 9714, "name": "remake"}, {"id": 207317, "name": "christmas"}]}, "runtime": 95,
}
ALONE = {"original_language": "fr", "belongs_to_collection": None, "keywords": {"keywords": [{"id": 9714, "name": "remake"}]}}


@pytest.fixture
def tmdb(monkeypatch):
    """TMDB answering by title id: a payload, a status code, or an exception to raise."""
    answers: dict[int, object] = {}
    asked: list[str] = []
    waited: list[int] = []
    headers: dict[str, str] = {}
    after_a_wait: dict[int, object] = {}

    async def get(url, params=None, **_kwargs):
        asked.append(url.split("/3/")[1])
        answer = answers.get(int(url.rsplit("/", 1)[1]), ALONE)
        if isinstance(answer, Exception):
            raise answer
        status = answer if isinstance(answer, int) else 200
        # The keywords only come when they are asked for.
        silent = set() if params == {"append_to_response": "keywords"} else {"keywords"}
        return SimpleNamespace(status_code=status, headers=headers, json=lambda: {key: answer[key] for key in answer if key not in silent})

    async def sleep(seconds):
        waited.append(seconds)
        answers.update(after_a_wait)

    monkeypatch.setattr(_enrich, "get_external_client", lambda: SimpleNamespace(get=AsyncMock(side_effect=get)))
    monkeypatch.setattr(_enrich, "asyncio", SimpleNamespace(sleep=sleep), raising=False)
    return SimpleNamespace(answers=answers, asked=asked, waited=waited, headers=headers, after_a_wait=after_a_wait)


def _title(item_id: str, tmdb_id: int, media_type: str = "movie", **fields) -> EmbyTmdbIndex:
    return EmbyTmdbIndex(emby_item_id=item_id, tmdb_id=tmdb_id, media_type=media_type, title="Test Movie", **fields)


def _play(item_id: str, series_id: str | None = None) -> PlaybackSession:
    return PlaybackSession(
        session_key=f"play-{item_id}", user_id="u1", user_name="Alice", item_id=item_id, item_name="Test Movie",
        item_type="Episode" if series_id else "Movie", series_id=series_id,
    )


async def _index(db) -> dict[str, EmbyTmdbIndex]:
    rows = (await db.execute(select(EmbyTmdbIndex).execution_options(populate_existing=True))).scalars()
    return {row.emby_item_id: row for row in rows}


@pytest.mark.asyncio
async def test_the_titles_somebody_watched_come_first(db_session, tmdb, monkeypatch, caplog):
    monkeypatch.setattr(_enrich, "MAX_TMDB_FETCHES_PER_SYNC", 2)
    db_session.add_all([
        _title("film-1", 1), _title("film-2", 2), _title("film-3", 3, original_language="en"),
        _title("series-4", 4, "tv"), _title("film-5", 5),
        _play("film-3"), _play("episode-1", series_id="series-4"), _play("film-5"),
        # Out of the library: the first one still watched, the second one renamed since.
        RemovedTitle(emby_item_id="gone-6", tmdb_id=6, media_type="movie"), _play("gone-6"),
        RemovedTitle(emby_item_id="renamed-7", tmdb_id=7, media_type="movie"),
    ])
    await db_session.commit()

    with caplog.at_level(logging.INFO, logger="mediakeeper.portal.emby_index"):
        counts = await _enrich.enrich_index(db_session, "key")

    assert tmdb.asked == ["tv/4", "movie/5"]  # their language is missing too
    assert counts == {"enriched": 2, "left_to_enrich": 5, "left_watched": 2}
    assert "2 done, 5 left, 2 of them watched" in caplog.text

    await _enrich.enrich_index(db_session, "key")
    await _enrich.enrich_index(db_session, "key")
    counts = await _enrich.enrich_index(db_session, "key")
    assert tmdb.asked[2:] == ["movie/3", "movie/6", "movie/1", "movie/2", "movie/7"]
    assert counts == {"enriched": 1, "left_to_enrich": 0, "left_watched": 0}


@pytest.mark.asyncio
async def test_a_film_learns_its_collection_and_is_asked_about_once(db_session, tmdb):
    """One of no collection, or TMDB does not know, has nothing left to say either."""
    tmdb.answers |= {1: SAGA, 2: ALONE, 3: 404}
    db_session.add_all([_title("saga", 1), _title("alone", 2), _title("unknown", 3)])
    await db_session.commit()

    await _enrich.enrich_index(db_session, "key")

    index = await _index(db_session)
    assert (index["saga"].collection_id, index["saga"].original_language) == (77, "en")
    assert (index["alone"].collection_id, index["alone"].original_language) == (None, "fr")
    assert (index["unknown"].collection_id, index["unknown"].original_language) == (None, None)
    assert [index[title].genre_ids for title in ("saga", "alone", "unknown")] == [[27, 53], [], []]
    assert [index[title].christmas for title in ("saga", "alone", "unknown")] == [True, False, False]
    assert [index[title].runtime_minutes for title in ("saga", "alone", "unknown")] == [95, 0, 0]
    assert await _enrich.enrich_index(db_session, "key") == {"enriched": 0, "left_to_enrich": 0, "left_watched": 0}
    assert len(tmdb.asked) == 3


@pytest.mark.asyncio
async def test_a_title_asked_about_before_all_was_kept_is_asked_once_more(db_session, tmdb):
    """Its genres, then the length of a film. It keeps what is known of it until TMDB answers: trophies read it."""
    then = datetime(2026, 3, 1, tzinfo=UTC)
    tmdb.answers[1] = 503
    db_session.add_all([
        _title("film-1", 1, original_language="en", collection_id=77, enriched_at=then),
        RemovedTitle(emby_item_id="gone-2", tmdb_id=2, media_type="tv", original_language="fr", enriched_at=then),
        _title("film-3", 3, enriched_at=then, genre_ids=[], runtime_minutes=0), _title("series-4", 4, "tv", enriched_at=then, genre_ids=[]),
        _title("film-5", 5, original_language="en", enriched_at=then, genre_ids=[]),
    ])
    await db_session.commit()

    assert (await _enrich.enrich_index(db_session, "key"))["left_to_enrich"] == 1
    film = (await _index(db_session))["film-1"]
    assert (film.original_language, film.collection_id, to_utc(film.enriched_at), film.genre_ids) == ("en", 77, then, None)
    tmdb.answers[1] = SAGA
    assert (await _enrich.enrich_index(db_session, "key"))["left_to_enrich"] == 0
    assert (await _index(db_session))["film-1"].genre_ids == [27, 53]
    assert tmdb.asked == ["movie/1", "movie/5", "tv/2", "movie/1"]


@pytest.mark.asyncio
async def test_a_title_tmdb_no_longer_knows_keeps_what_was_known(db_session, tmdb):
    tmdb.answers[1] = 404
    db_session.add(_title("film-1", 1, original_language="en", collection_id=77, enriched_at=datetime(2026, 3, 1, tzinfo=UTC)))
    await db_session.commit()

    await _enrich.enrich_index(db_session, "key")
    film = (await _index(db_session))["film-1"]
    assert (film.original_language, film.collection_id, film.genre_ids, film.christmas) == ("en", 77, [], False)


@pytest.mark.asyncio
async def test_a_film_asked_again_for_its_length_keeps_its_genres_when_tmdb_no_longer_knows_it(db_session, tmdb):
    """The trophies of a genre and of Christmas read them."""
    then = datetime(2026, 3, 1, tzinfo=UTC)
    tmdb.answers |= {1: 404, 2: 404}
    db_session.add_all([
        _title("film-1", 1, genre_ids=[27, 53], christmas=True, enriched_at=then),
        RemovedTitle(emby_item_id="gone-2", tmdb_id=2, media_type="movie", genre_ids=[35], christmas=False, enriched_at=then),
    ])
    await db_session.commit()

    assert (await _enrich.enrich_index(db_session, "key"))["left_to_enrich"] == 0
    film = (await _index(db_session))["film-1"]
    assert (film.genre_ids, film.christmas, film.runtime_minutes) == ([27, 53], True, 0)
    gone = await db_session.scalar(select(RemovedTitle).execution_options(populate_existing=True))
    assert (gone.genre_ids, gone.christmas, gone.runtime_minutes) == ([35], False, 0)


@pytest.mark.asyncio
@pytest.mark.parametrize(("said", "waited"), [("7", 7), ("3600", 10), (None, 1), ("Fri, 25 Dec 2026 12:00:00 GMT", 1)])
async def test_a_question_too_many_is_asked_again_after_the_wait_tmdb_wants(db_session, tmdb, said, waited):
    """Once: still too many, it counts among the titles without an answer."""
    tmdb.answers |= {1: 429, 2: 429}
    tmdb.after_a_wait[1] = SAGA
    if said:
        tmdb.headers["Retry-After"] = said
    db_session.add_all([_title("film-1", 1), _title("film-2", 2)])
    await db_session.commit()

    counts = await _enrich.enrich_index(db_session, "key")

    assert tmdb.asked == ["movie/1", "movie/1", "movie/2", "movie/2"]
    assert tmdb.waited == [waited, waited]
    assert (await _index(db_session))["film-1"].collection_id == 77
    assert counts == {"enriched": 1, "left_to_enrich": 1, "left_watched": 0}


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [429, 503, ConnectionError("Test TMDB down")])
async def test_a_title_tmdb_did_not_answer_for_stays_to_ask(db_session, tmdb, failure):
    tmdb.answers[1] = failure
    db_session.add(_title("film-1", 1))
    await db_session.commit()

    assert (await _enrich.enrich_index(db_session, "key"))["left_to_enrich"] == 1
    tmdb.answers[1] = SAGA
    assert (await _enrich.enrich_index(db_session, "key"))["left_to_enrich"] == 0
    assert (await _index(db_session))["film-1"].collection_id == 77


@pytest.mark.asyncio
async def test_tmdb_down_is_left_alone_and_what_it_said_before_is_kept(db_session, tmdb):
    tmdb.answers |= {1: SAGA, **dict.fromkeys(range(2, 40), ConnectionError("Test TMDB down"))}
    db_session.add_all([_title(f"film-{n}", n) for n in range(1, 40)])
    await db_session.commit()

    counts = await _enrich.enrich_index(db_session, "key")
    await db_session.rollback()

    assert tmdb.asked == [f"movie/{n}" for n in range(1, 7)]
    assert counts == {"enriched": 1, "left_to_enrich": 38, "left_watched": 0}
    assert (await _index(db_session))["film-1"].collection_id == 77


@pytest.mark.asyncio
async def test_titles_tmdb_never_answers_for_do_not_hold_the_others_back(db_session, tmdb):
    tmdb.answers |= dict.fromkeys(range(1, 7), 500)
    db_session.add_all([_title(f"film-{n}", n) for n in range(1, 9)])
    await db_session.commit()

    assert (await _enrich.enrich_index(db_session, "key"))["enriched"] == 0
    assert (await _enrich.enrich_index(db_session, "key"))["enriched"] == 2
    assert tmdb.asked[5:8] == ["movie/6", "movie/7", "movie/8"]


@pytest.mark.asyncio
async def test_a_watched_title_is_asked_about_again_before_the_library(db_session, tmdb, monkeypatch):
    """One question that timed out does not cost it the wait for thousands of titles nobody watched."""
    monkeypatch.setattr(_enrich, "MAX_TMDB_FETCHES_PER_SYNC", 4)
    tmdb.answers |= {2: ConnectionError("Test timeout")}
    db_session.add_all([_title(f"film-{n}", n) for n in range(1, 20)])
    db_session.add_all([_play(f"film-{n}") for n in (1, 2, 3)])
    await db_session.commit()
    await _enrich.enrich_index(db_session, "key")
    del tmdb.answers[2]

    await _enrich.enrich_index(db_session, "key")

    assert tmdb.asked == [f"movie/{n}" for n in (1, 2, 3, 4, 2, 5, 6, 7)]


@pytest.mark.asyncio
@pytest.mark.parametrize("watched", [True, False])
async def test_a_title_that_missed_its_turn_gets_it_whoever_never_answers(db_session, tmdb, watched):
    """TMDB was down, then back: seven titles it never answers for stand before the one it does."""
    tmdb.answers |= dict.fromkeys(range(1, 9), ConnectionError("Test TMDB down"))
    db_session.add_all([_title(f"film-{n}", n) for n in range(1, 9)])
    if watched:
        db_session.add_all([_play(f"film-{n}") for n in range(1, 9)])
    await db_session.commit()
    for _ in range(3):
        await _enrich.enrich_index(db_session, "key")
    del tmdb.answers[8]

    enriched = [(await _enrich.enrich_index(db_session, "key"))["enriched"] for _ in range(4)]

    assert sum(enriched) == 1


@pytest.mark.asyncio
async def test_no_connection_is_held_while_tmdb_is_asked(db_session, tmdb, monkeypatch):
    held = []
    ask = _enrich._ask_tmdb

    async def note(*args):
        held.append(db_session.in_transaction())
        return await ask(*args)

    monkeypatch.setattr(_enrich, "_ask_tmdb", note)
    db_session.add_all([_title(f"film-{n}", n) for n in range(1, 6)])

    assert (await _enrich.enrich_index(db_session, "key"))["enriched"] == 5
    assert held == [False] * 5


@pytest.mark.asyncio
@pytest.mark.parametrize("now", [(2, "movie"), (1, "tv")])
async def test_an_answer_is_not_given_to_a_title_identified_again_meanwhile(db_session, tmdb, monkeypatch, now):
    tmdb.answers[1] = SAGA
    db_session.add(_title("film-1", 1))
    await db_session.commit()
    ask = _enrich._ask_tmdb

    async def identified_again(*args):
        await _upsert_index(db_session, "film-1", *now, "Test Movie")
        await db_session.commit()
        return await ask(*args)

    monkeypatch.setattr(_enrich, "_ask_tmdb", identified_again)
    assert (await _enrich.enrich_index(db_session, "key"))["left_to_enrich"] == 1
    title = (await _index(db_session))["film-1"]
    assert (title.tmdb_id, title.media_type, title.collection_id, title.enriched_at) == (*now, None, None)


@pytest.mark.asyncio
async def test_what_tmdb_said_of_the_former_title_while_a_scan_wrote_the_new_one_is_forgotten(db_session):
    """The loop answers after the scan has read the title, and before it writes another number: nothing would ask again."""
    db_session.add(_title("film-1", 1))
    await db_session.commit()
    read = await _index(db_session)
    said = {
        "original_language": "it", "collection_id": 77, "genre_ids": [27], "christmas": True, "runtime_minutes": 85,
        "enriched_at": datetime.now(UTC),
    }
    # From another session: that of the scan goes on with what it has read.
    await db_session.execute(update(EmbyTmdbIndex).values(said).execution_options(synchronize_session=False))

    await _upsert_index(db_session, "film-1", 2, "movie", "Test Movie", production_year=2019)
    await db_session.commit()

    await _index(db_session)
    title = read["film-1"]
    assert (title.tmdb_id, title.production_year) == (2, 2019)
    assert {field: getattr(title, field) for field in said} == dict.fromkeys(said)


@pytest.mark.asyncio
async def test_the_language_follows_tmdb(db_session, tmdb):
    """The one already there can be that of the title the id had before."""
    tmdb.answers |= {1: SAGA, 2: 404, 3: {}}
    db_session.add_all([_title(f"film-{n}", n, original_language="ja") for n in (1, 2, 3)])
    await db_session.commit()

    await _enrich.enrich_index(db_session, "key")

    index = await _index(db_session)
    assert (index["film-1"].original_language, index["film-1"].collection_id) == ("en", 77)
    # TMDB says nothing of these: what is there stays.
    assert (index["film-2"].original_language, index["film-3"].original_language) == ("ja", "ja")


@pytest.mark.asyncio
async def test_a_year_the_media_server_does_not_give_stays_unknown(db_session, tmdb):
    """It had not recognised the title, then: TMDB was asked about the first one that bears its name."""
    tmdb.answers[1] = ALONE | {"release_date": "1968-05-01", "first_air_date": "1968-05-01"}
    db_session.add_all([
        _title("film-1", 1), _title("kept-1", 1, production_year=2019), RemovedTitle(emby_item_id="gone-1", tmdb_id=1, media_type="movie"),
    ])
    await db_session.commit()

    await _enrich.enrich_index(db_session, "key")

    index = await _index(db_session)
    assert [index[item_id].production_year for item_id in ("film-1", "kept-1")] == [None, 2019]
    assert (await db_session.execute(select(RemovedTitle.original_language, RemovedTitle.production_year))).one() == ("fr", None)


@pytest.mark.asyncio
async def test_a_title_identified_again_is_asked_about_again(db_session, tmdb):
    tmdb.answers[1] = SAGA
    db_session.add(_title("film-1", 1))
    await db_session.commit()
    await _enrich.enrich_index(db_session, "key")

    await _upsert_index(db_session, "film-1", 1, "movie", "Test Movie")
    await db_session.commit()
    assert (await _index(db_session))["film-1"].collection_id == 77

    await _upsert_index(db_session, "film-1", 2, "movie", "Test Movie")
    await db_session.commit()
    title = (await _index(db_session))["film-1"]
    assert (title.collection_id, title.genre_ids, title.christmas, title.runtime_minutes) == (None, None, None, None)
    await _enrich.enrich_index(db_session, "key")
    assert tmdb.asked == ["movie/1", "movie/2"]


@pytest.fixture
def emby(monkeypatch):
    """What the media server lists, by type."""
    items: dict[str, list[dict]] = {"Movie": [], "Series": []}

    async def get(_url, params=None, **_kwargs):
        found = items[params["IncludeItemTypes"]]
        return SimpleNamespace(status_code=200, json=lambda: {"Items": found, "TotalRecordCount": len(found)})

    monkeypatch.setattr(_sync, "get_internal_client", lambda: SimpleNamespace(get=AsyncMock(side_effect=get)))
    monkeypatch.setattr(_sync, "get_active_media_source", AsyncMock(
        return_value={"source": "emby", "url": "http://emby.test", "api_key": "k"},
    ))
    monkeypatch.setattr(_sync, "_get_tmdb_key", AsyncMock(return_value="key"))
    return items


@pytest.mark.asyncio
@pytest.mark.parametrize("already_wrong", [False, True], ids=["from now on", "since an older version"])
async def test_a_server_installed_again_gives_each_id_to_the_next_title(db_session, tmdb, emby, already_wrong):
    """What the index says of each, once the server counts its ids from one again."""
    films = {n: (1950 + n, ("en", "fr", "ja")[n % 3], datetime(2020, 1, n, tzinfo=UTC)) for n in range(1, 7)}
    tmdb.answers |= {n: {"original_language": language} for n, (_, language, _) in films.items()}

    def listed(shift: int) -> list[dict]:
        return [{
            "Id": f"film-{n + shift}", "Name": f"Test Movie {n}", "ProviderIds": {"Tmdb": str(n)},
            "ProductionYear": year, "DateCreated": added.isoformat(),
        } for n, (year, _, added) in films.items()]

    if already_wrong:
        # Each id, one title further on, with the year and the language of the title before.
        db_session.add_all([_title(
            f"film-{n + 1}", n, production_year=films[n + 1][0], original_language=films[n + 1][1],
            date_created=films[n][2],
        ) for n in range(1, 6)])
        await db_session.commit()
    else:
        emby["Movie"] = listed(0)
        await sync_emby_tmdb_index(db_session)
    emby["Movie"] = listed(1)
    await sync_emby_tmdb_index(db_session)

    assert {
        title.tmdb_id: (title.production_year, title.original_language, to_utc(title.date_created))
        for title in (await _index(db_session)).values()
    } == films


@pytest.mark.asyncio
async def test_a_full_scan_enriches_and_says_what_is_left(db_session, tmdb, emby):
    emby["Movie"] = [{"Id": "film-1", "Name": "Test Movie", "ProviderIds": {"Tmdb": "1"}}]

    recent = await sync_emby_tmdb_index(db_session, recent_limit=50)
    assert "enriched" not in recent and tmdb.asked == []

    full = await sync_emby_tmdb_index(db_session)
    assert (full["synced"], full["enriched"], full["left_to_enrich"], full["left_watched"]) == (1, 1, 0, 0)


@pytest.mark.asyncio
@pytest.mark.parametrize("awaited", ["", "2026-12-25T12:00:00+00:00"], ids=["any day", "a recalculation awaited"])
@pytest.mark.parametrize(("waiting", "left"), [(0, 5), (3, 2), (9, -4)])
async def test_the_series_that_left_are_asked_about_with_what_is_left_of_the_questions(
    db_session, tmdb, emby, monkeypatch, waiting, left, awaited,
):
    """Never more in a scan than before there were any to ask about, whatever was answered: other tasks wait for it to end."""
    await set_setting(db_session, RECALC_AWAITED_KEY, awaited)
    asked = AsyncMock()
    monkeypatch.setattr(_sync, "MAX_TMDB_FETCHES_PER_SYNC", 5)
    monkeypatch.setattr(_enrich, "MAX_TMDB_FETCHES_PER_SYNC", 5)
    monkeypatch.setattr(_sync, "outline_gone_series", asked)
    db_session.add_all([_title(f"film-{n}", n) for n in range(1, waiting + 1)])
    db_session.add_all([_play(f"film-{n}") for n in range(1, waiting + 1)])
    await db_session.commit()
    tmdb.answers[2] = 503

    await sync_emby_tmdb_index(db_session)
    assert [call.args[1] for call in asked.await_args_list] == [left]
    assert len(tmdb.asked) + max(left, 0) <= 5

    await sync_emby_tmdb_index(db_session, recent_limit=50)
    assert asked.await_count == 1


@pytest.fixture
def one_after_the_other(tmdb, monkeypatch):
    """The questions, those about the series that left among them."""
    async def outline(_db, calls):
        tmdb.asked.append(f"gone series, {calls}")

    monkeypatch.setattr(_enrich, "MAX_TMDB_FETCHES_PER_SYNC", 2)
    monkeypatch.setattr(_sync, "outline_gone_series", outline)
    return tmdb.asked


@pytest.mark.asyncio
async def test_all_that_was_watched_is_asked_about_at_once_while_a_recalculation_waits(db_session, emby, one_after_the_other, monkeypatch):
    """It reads them all: neither they nor the series that left wait for a library nobody has watched."""
    db_session.add_all([_title(f"film-{n}", n) for n in range(1, 10)])
    db_session.add_all([_play(f"film-{n}") for n in range(5, 9)])
    db_session.add_all([RemovedTitle(emby_item_id="gone-10", tmdb_id=10, media_type="movie"), _play("gone-10")])
    await db_session.commit()
    await ask_about_all_watched(db_session)
    assert one_after_the_other == []

    await set_setting(db_session, RECALC_AWAITED_KEY, datetime.now(UTC).isoformat())
    await ask_about_all_watched(db_session)
    assert one_after_the_other == [*(f"movie/{n}" for n in (5, 6, 7, 8, 10)), "gone series, inf"]

    monkeypatch.setattr(_sync, "_get_tmdb_key", AsyncMock(return_value=None))
    await ask_about_all_watched(db_session)
    assert len(one_after_the_other) == 6


@pytest.mark.asyncio
async def test_the_series_without_a_number_are_looked_for_before_the_lists(db_session, emby, one_after_the_other, monkeypatch):
    """A list is asked for by number. Once begun, the search goes on after the recalculation: it says so itself."""
    async def by_name(_db):
        one_after_the_other.append("gone names")

    monkeypatch.setattr(_sync, "name_gone_series", by_name)
    db_session.add_all([_title("film-1", 1), _play("film-1")])
    await db_session.commit()
    await ask_about_all_watched(db_session)
    assert one_after_the_other == ["gone names"]

    await set_setting(db_session, RECALC_AWAITED_KEY, datetime.now(UTC).isoformat())
    await ask_about_all_watched(db_session)
    assert one_after_the_other[1:] == ["movie/1", "gone names", "gone series, inf"]


@pytest.mark.asyncio
async def test_tmdb_down_is_left_alone_while_a_recalculation_waits_too(db_session, tmdb, emby, one_after_the_other):
    tmdb.answers |= dict.fromkeys(range(1, 40), ConnectionError("Test TMDB down"))
    db_session.add_all([_title(f"film-{n}", n) for n in range(1, 40)])
    db_session.add_all([_play(f"film-{n}") for n in range(1, 30)])
    await db_session.commit()
    await set_setting(db_session, RECALC_AWAITED_KEY, datetime.now(UTC).isoformat())

    await ask_about_all_watched(db_session)

    assert one_after_the_other == [*(f"movie/{n}" for n in range(1, 6)), "gone series, inf"]
