"""The series that left before the update are looked for one name after the other, without keeping anybody waiting."""
import asyncio
import json
import logging
from datetime import timedelta

import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.full_recalc import NAMED_SERIES_ASKED_KEY, RECALC_AWAITED_KEY
from constants.libraries import SETTLED_READINGS
from models.playback_stats import LibraryCache, PlaybackSession
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.removed_title import RemovedTitle
from services.library_languages import LIBRARY_LANGUAGES_SETTING
from services.portal.named_series import (
    _pass,
    count_series_to_find,
    name_gone_series,
    unlink_all,
)
from services.portal.recalc_lock import recalculation
from services.settings import get_setting, set_setting
from tests._named_series_helpers import (  # noqa: F401 -- fixtures among them
    NOW,
    SEA,
    WOOD,
    a_recalculation_awaited,
    as_sessions,
    tmdb_of_series,
    watch,
)
from tests._postgres_database import needs_postgres
from tests._trophy_inventory_helpers import held_episode, shelve


pytestmark = pytest.mark.usefixtures("a_recalculation_awaited")


async def _history(db, *names: str, titles=SEA, **fields) -> None:
    for name in names:
        db.add_all(as_sessions(watch("alice", titles, name=name), **fields))
    await db.commit()


async def _linked(db) -> dict[str, str | None]:
    """The series the plays of each name have."""
    return dict((await db.execute(select(PlaybackSession.series_name, func.max(PlaybackSession.series_id)).group_by(PlaybackSession.series_name))).all())


def _id(number: int) -> str:
    return f"tmdb:{number}:series{'abcdefghij'[number - 1]}"


@pytest.fixture
async def three_gone(db_session, tmdb_of_series) -> list[str]:
    """In the order they are looked for."""
    names = ["Series A", "Series B", "Series C"]
    for number, name in enumerate(names, 1):
        tmdb_of_series.add(number, name, SEA)
    await _history(db_session, *names)
    return names


async def test_what_is_found_is_linked_and_not_asked_about_again(db_session, tmdb_of_series, caplog):
    tmdb_of_series.add(7, "Test Series", SEA, original_language="cn", first_air_date="1974-05-01", genre_ids=[18, 80])
    await _history(db_session, "Test Series", "Nobody Knows It")
    with caplog.at_level(logging.INFO, "mediakeeper.portal.named_series"):
        await name_gone_series(db_session)
    assert await _linked(db_session) == {"Test Series": "tmdb:7:testseries", "Nobody Knows It": None}
    kept = (await db_session.scalars(select(RemovedTitle))).one()
    assert (kept.production_year, kept.original_language, kept.genre_ids, kept.enriched_at is None) == (1974, "cn", [18, 80], False)
    assert [record.getMessage() for record in caplog.records] == ["[NAMED_SERIES] series gone, looked for by name: 1 found out of 2, 0 left"]

    questions = len(tmdb_of_series.asked)
    await name_gone_series(db_session)
    assert len(tmdb_of_series.asked) == questions


@pytest.mark.parametrize("why_not", ["no recalculation waits", "no TMDB key", "a library not known yet", "no library was ever read"])
async def test_nothing_is_asked_when(db_session, tmdb_of_series, monkeypatch, why_not):
    tmdb_of_series.add(7, "Test Series", SEA)
    await _history(db_session, "Test Series")
    if why_not == "no recalculation waits":
        await set_setting(db_session, RECALC_AWAITED_KEY, "")
    elif why_not == "no TMDB key":
        monkeypatch.setattr("services.tmdb._cached_key", "")
    else:
        await db_session.execute(
            delete(LibraryCache) if why_not == "no library was ever read" else update(LibraryCache).values(complete_readings=3)
        )
        await db_session.commit()
        assert await count_series_to_find(db_session) is None
    await name_gone_series(db_session)
    assert tmdb_of_series.asked == []
    assert await _linked(db_session) == {"Test Series": None}


@pytest.mark.parametrize("holds", ["its episodes", "the series in its index"])
async def test_a_name_a_library_holds_is_not_looked_for(db_session, tmdb_of_series, holds):
    """Its name and its place link what was played to what is there."""
    tmdb_of_series.add(7, "Test Series", SEA)
    await _history(db_session, "Test-Series")
    if holds == "its episodes":
        await shelve(db_session, held_episode(1, series="Test Series", tmdb_id=None))
    else:
        db_session.add(EmbyTmdbIndex(emby_item_id="700", tmdb_id=8, media_type="tv", title="Test Series"))
    await db_session.commit()
    assert await count_series_to_find(db_session) == 0
    await name_gone_series(db_session)
    assert tmdb_of_series.asked == []


async def test_a_film_that_bears_the_name_is_not_the_series(db_session, tmdb_of_series):
    """One in the library, and one that left with a number another series has."""
    tmdb_of_series.add(7, "Test Series", SEA)
    tmdb_of_series.add(8, "Other Series", SEA)
    db_session.add_all([
        EmbyTmdbIndex(emby_item_id="600", tmdb_id=6, media_type="movie", title="Test Series"),
        RemovedTitle(emby_item_id="800", tmdb_id=8, media_type="movie", title="Test Series"),
    ])
    await _history(db_session, "Test Series")
    await name_gone_series(db_session)
    assert await _linked(db_session) == {"Test Series": "tmdb:7:testseries"}


async def test_begun_it_goes_on_once_the_recalculation_is_done(db_session, tmdb_of_series, three_gone):
    """So does it for what is imported later."""
    tmdb_of_series.is_silent = lambda path, query: len(tmdb_of_series.asked) > 3
    await name_gone_series(db_session)
    assert await _linked(db_session) == {"Series A": _id(1), "Series B": None, "Series C": None}
    assert await count_series_to_find(db_session) == 2

    await set_setting(db_session, RECALC_AWAITED_KEY, "")
    tmdb_of_series.is_silent = lambda path, query: False
    await name_gone_series(db_session)
    assert await _linked(db_session) == {name: _id(number) for number, name in enumerate(three_gone, 1)}
    assert await count_series_to_find(db_session) == 0

    tmdb_of_series.add(4, "Series D", WOOD)
    await _history(db_session, "Series D", titles=WOOD)
    await name_gone_series(db_session)
    assert (await _linked(db_session))["Series D"] == _id(4)


async def test_it_is_begun_before_the_libraries_are_known(db_session, three_gone):
    """That takes hours, or a week, and the recalculation may not wait for it."""
    await db_session.execute(update(LibraryCache).values(complete_readings=3))
    await db_session.commit()
    await name_gone_series(db_session)
    await db_session.rollback()
    await set_setting(db_session, RECALC_AWAITED_KEY, "")
    await db_session.execute(update(LibraryCache).values(complete_readings=SETTLED_READINGS))
    await db_session.commit()
    await name_gone_series(db_session)
    assert None not in (await _linked(db_session)).values()


async def _ten_gone(db, tmdb) -> list[str]:
    names = [f"Series {letter}" for letter in "ABCDEFGHIJ"]
    for number, name in enumerate(names, 1):
        tmdb.add(number, name, SEA)
    await _history(db, *names)
    return names


async def test_names_tmdb_always_refuses_stop_no_other(db_session, tmdb_of_series):
    names = await _ten_gone(db_session, tmdb_of_series)
    tmdb_of_series.is_silent = lambda path, query: query in names[::2]
    await name_gone_series(db_session)
    assert await _linked(db_session) == {name: None if number % 2 else _id(number) for number, name in enumerate(names, 1)}
    assert await count_series_to_find(db_session) == 5


async def test_five_silences_in_a_row_stop_the_pass_and_come_last_in_the_next(db_session, tmdb_of_series, caplog):
    names = await _ten_gone(db_session, tmdb_of_series)
    tmdb_of_series.is_silent = lambda path, query: query in names[:5]
    await name_gone_series(db_session)
    assert [query for _, _, query in tmdb_of_series.asked] == names[:5]
    assert "TMDB did not answer about 5 series in a row" in caplog.text

    await name_gone_series(db_session)
    assert await _linked(db_session) == {name: _id(number) if number > 5 else None for number, name in enumerate(names, 1)}

    tmdb_of_series.is_silent = lambda path, query: False
    await name_gone_series(db_session)
    assert None not in (await _linked(db_session)).values()
    assert _pass._unanswered == set()


async def test_one_not_found_is_looked_for_again_a_month_later(db_session, tmdb_of_series):
    """Not before, were the program started again. Nor never, had it been noted under a clock ahead."""
    async def noted(days_ago: int) -> int:
        await set_setting(db_session, NAMED_SERIES_ASKED_KEY, json.dumps({"testseries": ((NOW - timedelta(days=days_ago)).isoformat(), len(SEA))}))
        tmdb_of_series.asked.clear()
        await name_gone_series(db_session)
        return len(tmdb_of_series.asked)

    await _history(db_session, "Test Series")
    await name_gone_series(db_session)
    assert json.loads(await get_setting(db_session, NAMED_SERIES_ASKED_KEY)).keys() == {"testseries"}
    assert await noted(29) == 0
    assert await noted(-29) == 0
    assert await noted(-400) > 0
    tmdb_of_series.add(7, "Test Series", SEA)
    assert await noted(31) > 0
    assert await _linked(db_session) == {"Test Series": "tmdb:7:testseries"}


async def test_what_was_kept_of_a_series_is_kept_of_the_plays_found(db_session, tmdb_of_series):
    """It left after the update, and two of its files had been replaced before: those plays have no series, and the others
    prove it, however the name was written. TMDB may have it under another name since."""
    tmdb_of_series.add(7, "Renamed since", SEA)
    db_session.add(RemovedTitle(
        emby_item_id="700", tmdb_id=7, media_type="tv", title="Test Series", production_year=1999, original_language="fr", genre_ids=[35], enriched_at=NOW,
    ))
    plays = as_sessions(watch("alice", SEA))
    for play in plays[2:]:
        play.series_id, play.series_name = "700", "Test-Séries"
    db_session.add_all(plays)
    await db_session.commit()
    await name_gone_series(db_session)
    assert tmdb_of_series.questions == {"search": 2, "season": 1}
    by_series = dict((await db_session.execute(select(PlaybackSession.series_id, func.count()).group_by(PlaybackSession.series_id))).all())
    assert by_series == {"tmdb:7:testseries": 2, "700": 8}
    ours = await db_session.scalar(select(RemovedTitle).where(RemovedTitle.emby_item_id == "tmdb:7:testseries"))
    assert (ours.production_year, ours.original_language, ours.genre_ids, ours.enriched_at is None) == (1999, "fr", [35], False)


async def test_a_play_imported_under_the_id_of_a_known_series_needs_nothing_more(db_session, tmdb_of_series):
    db_session.add(RemovedTitle(emby_item_id="700", tmdb_id=7, media_type="tv", title="Test Series", production_year=1999))
    db_session.add_all(as_sessions(watch("bob", SEA, item_id="700")))
    await db_session.commit()
    await name_gone_series(db_session)
    assert tmdb_of_series.asked == []
    assert await count_series_to_find(db_session) == 0
    assert await _linked(db_session) == {"Test Series": None}


async def test_a_name_whose_plays_all_have_a_series_is_not_looked_for(db_session):
    await _history(db_session, "Test Series", series_id="700")
    assert await count_series_to_find(db_session) == 0


async def test_members_and_series_an_import_tells_apart_are_judged_apart(db_session, tmdb_of_series):
    """Two members it gives no id are known by their name, and two series of one name by theirs."""
    tmdb_of_series.add(7, "Test Series", SEA[:8])
    db_session.add_all(as_sessions([*watch("alice", SEA[:8]), *watch("bob", WOOD[:3], season=2)], user_id=""))
    db_session.add_all(as_sessions([*watch("carol", SEA[:6], item_id="series-1"), *watch("carol", WOOD[6:8], first=7, item_id="series-2")]))
    await db_session.commit()
    await name_gone_series(db_session)
    linked = (await db_session.execute(
        select(PlaybackSession.user_name, func.count()).where(PlaybackSession.series_id.is_not(None)).group_by(PlaybackSession.user_name)
    )).all()
    assert dict(linked) == {"alice": 8, "carol": 6}


@pytest.mark.parametrize(("libraries", "languages"), [
    ({"shows": "de", "films": "", "anime": "ja"}, ["de-DE", "ja-JP"]),
    # Of another region, then as most of that language are.
    ({"shows": "zh-TW"}, ["zh-TW", "zh-CN"]),
])
async def test_the_languages_are_those_of_the_libraries_first(db_session, tmdb_of_series, libraries, languages):
    await set_setting(db_session, LIBRARY_LANGUAGES_SETTING, json.dumps(libraries))
    await _history(db_session, "Test Series")
    await name_gone_series(db_session)
    assert [language for _, language, _ in tmdb_of_series.asked] == [*languages, _pass.LANGUAGE, "en-US"]


async def test_what_was_found_before_a_crash_stays(db_session, tmdb_of_series, three_gone):
    def crash(path, query):
        if query == "Series B":
            raise RuntimeError("Test program killed")
        return False
    tmdb_of_series.is_silent = crash
    with pytest.raises(RuntimeError):
        await name_gone_series(db_session)
    await db_session.rollback()
    assert await _linked(db_session) == {"Series A": _id(1), "Series B": None, "Series C": None}
    assert await count_series_to_find(db_session) == 2


async def test_what_is_found_during_a_recalculation_waits_for_the_next_pass(db_session, tmdb_of_series, three_gone):
    """It reads the plays, and may be about to write what they gave."""
    async with recalculation(db_session):
        await name_gone_series(db_session)
        assert set((await _linked(db_session)).values()) == {None}
        assert json.loads(await get_setting(db_session, NAMED_SERIES_ASKED_KEY)) == {}
        assert {query for _, _, query in tmdb_of_series.asked if query} == {"Series A"}  # the others are not asked about for nothing

    await name_gone_series(db_session)
    assert await _linked(db_session) == {name: _id(number) for number, name in enumerate(three_gone, 1)}


async def test_once_undone_it_starts_again_with_the_next_recalculation(db_session, three_gone):
    await name_gone_series(db_session)
    await unlink_all(db_session)
    await set_setting(db_session, RECALC_AWAITED_KEY, "")
    await name_gone_series(db_session)
    assert set((await _linked(db_session)).values()) == {None}
    await set_setting(db_session, RECALC_AWAITED_KEY, NOW.isoformat())
    await name_gone_series(db_session)
    assert None not in (await _linked(db_session)).values()


@needs_postgres
async def test_two_passes_at_once_find_the_same(db_session, tmdb_of_series, three_gone):
    async def one_pass():
        async with AsyncSession(db_session.bind, expire_on_commit=False) as db:
            await name_gone_series(db)

    async with asyncio.timeout(60):
        await asyncio.gather(*(one_pass() for _ in range(4)))
    assert await _linked(db_session) == {name: _id(number) for number, name in enumerate(three_gone, 1)}
    assert await db_session.scalar(select(func.count()).select_from(RemovedTitle)) == 3
