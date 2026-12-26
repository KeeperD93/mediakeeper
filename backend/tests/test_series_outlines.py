"""The series that left the libraries: TMDB is asked for their episodes, and a member who saw them all finished it."""
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from itertools import zip_longest
from types import SimpleNamespace

import pytest
from sqlalchemy import delete, select, update

from constants.libraries import SETTLED_READINGS
from core.datetimes import to_utc
from models.library_title import LibraryTitle
from models.playback_stats import LibraryCache, PlaybackSession
from models.portal.achievement import UserAchievement
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.finished_series import FinishedSeries
from models.portal.removed_title import RemovedTitle
from models.portal.series_outline import SeriesOutline
from services.portal.achievements import check_all_achievements, seed_achievements
from services.portal.emby_index import _outlines
from services.portal.trophy_rules import RULES, load_player
from services.watchlist_scanner import TmdbSilent
from services.watchlist_scanner import _state as scan
from tests._portal_profile_helpers import make_portal_user
from tests._trophy_inventory_helpers import held_episode, shelve

NOW = datetime.now(UTC)


def _series(*counts: int, status: str = "Ended", specials: int = 2) -> dict:
    """So many episodes in each of its seasons."""
    return {"status": status, "seasons": [
        {"season_number": number, "episode_count": count} for number, count in enumerate((specials, *counts))
    ]}


def _season(*numbers: int, out: Sequence[int | None] = ()) -> dict:
    """``out``: how many days ago each came out, none for one TMDB does not date."""
    days = (day and (NOW - timedelta(days=day)).date().isoformat() for day in out)
    return {"episodes": [{"episode_number": number, "air_date": day} for number, day in zip_longest(numbers, days)]}


@pytest.fixture
def tmdb(monkeypatch):
    """What TMDB says, by path: nothing of a series it does not know. An exception is raised."""
    answers: dict[str, object] = {}
    asked: list[str] = []

    async def ask(db, path, *, strict, patient):
        assert strict and patient and not db.in_transaction()  # No connection waits for TMDB.
        asked.append(path)
        answer = answers.get(path)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(_outlines, "ask_tmdb", ask)
    return SimpleNamespace(answers=answers, asked=asked)


@pytest.fixture(autouse=True)
async def _a_library(db_session):
    db_session.add(LibraryCache(
        lib_id="shows", name="Shows", collection_type="tvshows", listed_at=NOW, updated_at=NOW,
        complete_readings=SETTLED_READINGS, quiet_readings=SETTLED_READINGS,
    ))
    await shelve(db_session, held_episode(1, series="On The Shelf", tmdb_id=99))
    await db_session.commit()


async def _gone(db, tmdb_id: int, *numbers: int, season: int = 1, who: str = "alice", name: str = "Test Series") -> None:
    """A series removed since, and these episodes of it watched, an hour apart."""
    series_id = f"series-{tmdb_id}"
    if not await db.scalar(select(RemovedTitle.id).where(RemovedTitle.emby_item_id == series_id)):
        db.add(RemovedTitle(emby_item_id=series_id, tmdb_id=tmdb_id, media_type="tv", title=name, production_year=1999))
    for number in numbers:
        at = NOW - timedelta(days=60 - season, hours=-number)
        db.add(PlaybackSession(
            session_key=f"{who}-{tmdb_id}-{season}-{number}", user_id=f"emby-{who}", user_name=who, item_id=f"{tmdb_id}-{season}-{number}",
            item_name=f"Story {season} {number}", item_type="Episode", series_id=series_id, series_name=name, season_number=season,
            episode_number=number, started_at=at, last_seen_at=at, ended_at=at, completed_at=at, is_active=False,
        ))
    await db.commit()


async def _listed(db) -> dict[int, dict | None]:
    return {row.tmdb_id: row.seasons for row in await db.scalars(select(SeriesOutline).execution_options(populate_existing=True))}


async def test_a_series_that_ended_is_listed_season_by_season(db_session, tmdb):
    """Without its specials. Of a season too few episodes were played of, nothing is asked."""
    await _gone(db_session, 7, 1, 2, 3)
    await _gone(db_session, 7, 1, 2, season=2)
    await _gone(db_session, 7, 3, season=2, who="bob")
    await _gone(db_session, 7, 1, season=3)
    tmdb.answers |= {"/tv/7": _series(3, 3, 2), "/tv/7/season/1": _season(1, 2, 3), "/tv/7/season/2": _season(1, 2, 3)}

    assert await _outlines.outline_gone_series(db_session, 10) == 0
    assert tmdb.asked == ["/tv/7", "/tv/7/season/1", "/tv/7/season/2"]
    assert await _listed(db_session) == {7: {"1": [1, 2, 3], "2": [1, 2, 3], "3": None}}

    await _outlines.outline_gone_series(db_session, 10)
    assert len(tmdb.asked) == 3  # Once.


async def test_a_series_found_by_its_name_alone_is_not_listed(db_session, tmdb):
    """Without a year, the media server had not recognised it: another one of that name may have fewer episodes."""
    await _gone(db_session, 7, 1, 2, 3)
    await db_session.execute(update(RemovedTitle).values(production_year=None))
    await db_session.commit()
    tmdb.answers |= {"/tv/7": _series(3), "/tv/7/season/1": _season(1, 2, 3)}
    assert await _outlines.outline_gone_series(db_session, 10) == 0
    assert await _listed(db_session) == {}


@pytest.mark.parametrize(("answers", "calls"), [
    ({"/tv/7": _series(4, status="Returning Series")}, 1),
    ({}, 1),
    ({"/tv/7": _series(4)}, 1),
    ({"/tv/7": {"status": None, "seasons": None}}, 1),
    ({"/tv/7": _series(3), "/tv/7/season/1": _season(1, 2)}, 2),
    ({"/tv/7": _series(3), "/tv/7/season/1": _season(1, 2, None)}, 2),
    ({"/tv/7": _series(3)}, 2),
], ids=["goes on, nobody saw it whole", "unknown", "nobody saw it whole", "says nothing", "a list cut short", "an episode without a number", "no list"])
async def test_one_that_says_nothing_is_asked_about_again_a_month_later(db_session, tmdb, answers, calls):
    await _gone(db_session, 7, 1, 2, 3)
    tmdb.answers |= answers
    await _outlines.outline_gone_series(db_session, 10)
    assert await _listed(db_session) == {7: None}
    await _outlines.outline_gone_series(db_session, 10)
    assert len(tmdb.asked) == calls

    await db_session.execute(update(SeriesOutline).values(asked_at=NOW - timedelta(days=31)))
    await db_session.commit()
    tmdb.answers |= {"/tv/7": _series(3), "/tv/7/season/1": _season(1, 2, 3)}
    await _outlines.outline_gone_series(db_session, 10)
    assert await _listed(db_session) == {7: {"1": [1, 2, 3]}}


@pytest.mark.parametrize(("out", "over"), [
    ((400, 390, 380), True),
    ((400, None, 380), True),
    ((30, 23, 16), True),
    ((26, 19, 12), False),
    ((40, 33, -2), False),
    ((400, -20, 380), False),
    ((400, 390, None), False),
    ((None, None, None), False),
], ids=[
    "long ago", "it went on without a date", "two weeks ago", "less than two weeks ago", "one to come", "one to come before the last",
    "the last has no date", "no date at all",
])
async def test_a_season_of_a_series_that_goes_on_is_listed_once_it_is_over(db_session, tmdb, out, over):
    """Asked about again a month later: it may have ended."""
    await _gone(db_session, 7, 1, 2, 3)
    tmdb.answers |= {"/tv/7": _series(3, status="Returning Series"), "/tv/7/season/1": _season(1, 2, 3, out=out)}
    await _outlines.outline_gone_series(db_session, 10)
    assert await _listed(db_session) == {7: {"0": None, "1": [1, 2, 3]} if over else None}

    await db_session.execute(update(SeriesOutline).values(asked_at=NOW - timedelta(days=31)))
    await db_session.commit()
    tmdb.answers["/tv/7"] = _series(3)
    await _outlines.outline_gone_series(db_session, 10)
    assert await _listed(db_session) == {7: {"1": [1, 2, 3]}}


async def test_a_season_finished_since_is_asked_about_a_month_later(db_session, tmdb):
    """Each season removed as soon as it was watched: the first one was listed alone."""
    async def a_month_later() -> None:
        await db_session.execute(update(SeriesOutline).values(asked_at=NOW - timedelta(days=31)))
        await db_session.commit()
        await _outlines.outline_gone_series(db_session, 10)

    await _gone(db_session, 7, 1, 2, 3)
    tmdb.answers |= {"/tv/7": _series(3, 3), "/tv/7/season/1": _season(1, 2, 3), "/tv/7/season/2": _season(1, 2, 3)}
    await _outlines.outline_gone_series(db_session, 10)
    assert await _listed(db_session) == {7: {"1": [1, 2, 3], "2": None}}

    await _gone(db_session, 7, 1, 2, 3, season=2)
    await _outlines.outline_gone_series(db_session, 10)
    assert len(tmdb.asked) == 2
    await a_month_later()
    assert await _listed(db_session) == {7: {"1": [1, 2, 3], "2": [1, 2, 3]}}
    calls = len(tmdb.asked)
    await a_month_later()
    assert len(tmdb.asked) == calls  # All of it is known.


async def test_an_episode_played_beyond_the_list_leaves_nobody_told(db_session, tmdb):
    """The library numbered them otherwise, or took the series for another: Alice only stopped where the list ends."""
    await _gone(db_session, 7, 1, 2, 3)
    await _gone(db_session, 7, 4, who="bob")
    tmdb.answers |= {"/tv/7": _series(3), "/tv/7/season/1": _season(1, 2, 3)}
    await _outlines.outline_gone_series(db_session, 10)
    assert await _listed(db_session) == {7: None}


async def test_a_series_is_asked_about_once_its_titles_have_left(db_session, tmdb):
    """Away for less, its disk may be off. What the libraries held of it is written down meanwhile."""
    await _gone(db_session, 7, 1, 2, 3)
    await shelve(db_session, held_episode(1, tmdb_id=7, missed_readings=_outlines._GONE_AFTER - 1), held_episode(2, tmdb_id=None))
    await db_session.commit()
    await _outlines.outline_gone_series(db_session, 10)
    assert await _listed(db_session) == {}

    await db_session.execute(update(LibraryTitle).where(LibraryTitle.tmdb_id == 7).values(missed_readings=_outlines._GONE_AFTER))
    await db_session.commit()
    await _outlines.outline_gone_series(db_session, 10)
    assert await _listed(db_session) == {7: None}
    assert tmdb.asked == []

    await db_session.execute(delete(LibraryTitle).where(LibraryTitle.tmdb_id == 7))
    await db_session.commit()
    await _outlines.outline_gone_series(db_session, 10)
    assert tmdb.asked == ["/tv/7"]


@pytest.mark.parametrize(("held", "counts"), [
    ([{"number": n} for n in (1, 2, 3)], 1),
    ([{"number": n} for n in (1, 2, 3, 4)], 0),
    ([{"number": 1}, {"number": 2}, {"number": 3, "last_episode_number": 4}], 0),
    ([{"number": 1}, {"number": 2}, {"number": 3, "last_episode_number": 2011}], 1),
    ([*({"number": n} for n in (1, 2, 3)), {"number": 1, "season": 0}], 1),
], ids=["as TMDB does", "one more", "two in one file", "a year in the name of a file", "a special"])
@pytest.mark.parametrize("story", ["ended", "ended since", "listed when its disk was off"])
async def test_a_list_the_library_contradicted_is_never_believed(db_session, tmdb, monkeypatch, story, held, counts):
    """The library forgets the series a week after it left. TMDB may only say it has ended, or be asked again, long after."""
    monkeypatch.setattr(scan, "_cache", {"series": [], "told": [7], "told_at": NOW.timestamp()})
    monkeypatch.setattr(scan, "_written_at", None)
    alice = (await make_portal_user(db_session, username="alice"))[0].id
    await _gone(db_session, 7, 1, 2, 3)
    if story == "listed when its disk was off":
        db_session.add(SeriesOutline(tmdb_id=7, seasons={"1": [1, 2, 3]}, asked_at=NOW - timedelta(days=400)))
    await shelve(db_session, *(held_episode(one.pop("number"), one.pop("season", 1), **{
        "tmdb_id": 7, "missed_readings": _outlines._GONE_AFTER, **one,
    }) for one in map(dict, held)))
    await db_session.commit()
    tmdb.answers |= {"/tv/7": _series(3, status="Returning Series" if story == "ended since" else "Ended"), "/tv/7/season/1": _season(1, 2, 3)}
    await _outlines.outline_gone_series(db_session, 10)
    await db_session.execute(delete(LibraryTitle).where(LibraryTitle.tmdb_id == 7))
    await db_session.commit()
    await _outlines.outline_gone_series(db_session, 10)

    tmdb.answers["/tv/7"] = _series(3)
    for _ in range(2):  # A month later, then another.
        await db_session.execute(update(SeriesOutline).values(asked_at=NOW - timedelta(days=31)))
        await db_session.commit()
        await _outlines.outline_gone_series(db_session, 10)
        player = await load_player(db_session, alice, ["series_completed"])
        assert RULES["series_completed"].read(player).value == counts


async def test_what_was_held_before_is_remembered_with_what_was_held_since(db_session, tmdb):
    """One can leave season by season. Titles whose number is not known yet are nobody's."""
    await db_session.execute(delete(LibraryTitle))
    for season, numbers in ((1, (1, 2)), (2, (1,))):
        await shelve(db_session, *(held_episode(n, season, tmdb_id=7, missed_readings=_outlines._GONE_AFTER) for n in numbers))
        await shelve(db_session, held_episode(1, season, series="Unknown", missed_readings=_outlines._GONE_AFTER))
        await db_session.commit()
        await _outlines.outline_gone_series(db_session, 0)
        await db_session.execute(delete(LibraryTitle))
        await db_session.commit()
    kept = await db_session.execute(select(SeriesOutline.tmdb_id, SeriesOutline.held))
    assert [tuple(row) for row in kept] == [(7, {"1": [1, 2], "2": [1]})]


async def test_a_list_the_library_outgrew_is_asked_for_again(db_session, tmdb):
    """Listed when its disk was off, the series came back and went on."""
    await _gone(db_session, 7, 1, 2, 3, 4)
    db_session.add(SeriesOutline(tmdb_id=7, seasons={"1": [1, 2, 3]}, held={"1": [1, 2, 3, 4]}, asked_at=NOW - timedelta(days=31)))
    await db_session.commit()
    tmdb.answers |= {"/tv/7": _series(4), "/tv/7/season/1": _season(1, 2, 3, 4)}
    await _outlines.outline_gone_series(db_session, 10)
    assert await _listed(db_session) == {7: {"1": [1, 2, 3, 4]}}


async def test_a_silent_tmdb_leaves_nothing_behind(db_session, tmdb):
    """Asked again at the next scan, whichever question had no answer."""
    await _gone(db_session, 7, 1, 2, 3)
    tmdb.answers |= {"/tv/7": _series(3), "/tv/7/season/1": TmdbSilent()}
    assert await _outlines.outline_gone_series(db_session, 10) == 1
    assert await _listed(db_session) == {}

    tmdb.answers["/tv/7/season/1"] = _season(1, 2, 3)
    assert await _outlines.outline_gone_series(db_session, 10) == 0


async def test_no_more_questions_than_there_are_left(db_session, tmdb):
    """What was answered is kept: the next scan goes on with the others."""
    for tmdb_id in range(1, 6):
        await _gone(db_session, tmdb_id, 1, 2, 3)
        tmdb.answers |= {f"/tv/{tmdb_id}": _series(3), f"/tv/{tmdb_id}/season/1": _season(1, 2, 3)}
    assert await _outlines.outline_gone_series(db_session, 0) == 5
    assert await _outlines.outline_gone_series(db_session, -3) == 5
    assert tmdb.asked == []
    assert await _outlines.outline_gone_series(db_session, 5) == 3
    assert len(tmdb.asked) == 5
    assert len(await _listed(db_session)) == 2
    assert await _outlines.outline_gone_series(db_session, 6) == 0
    assert (await _listed(db_session)).keys() == set(range(1, 6))


@pytest.mark.parametrize("kept_by", [
    "a library", "a library not known yet", "no library was ever read", "nobody watched it", "nothing says its number",
])
async def test_nothing_is_asked_of_a_series_that_may_be_here(db_session, tmdb, kept_by):
    await _gone(db_session, 7, 1, 2, 3)
    if kept_by == "a library":  # Under another id and another name.
        await shelve(db_session, held_episode(1, series="Renamed", tmdb_id=7))
    elif kept_by == "a library not known yet":
        db_session.add(LibraryCache(lib_id="new", name="New", collection_type="unknown", complete_readings=3))
    elif kept_by == "no library was ever read":
        await db_session.execute(delete(LibraryCache))
    elif kept_by == "nobody watched it":
        await db_session.execute(delete(PlaybackSession))
    else:
        await db_session.execute(delete(RemovedTitle))
    await db_session.commit()
    assert await _outlines.outline_gone_series(db_session, 10) == 0
    assert tmdb.asked == []


async def test_a_series_the_media_server_lists_without_a_file_is_gone_too(db_session, tmdb):
    await _gone(db_session, 7, 1, 2, 3)
    await db_session.execute(delete(RemovedTitle))
    db_session.add_all([
        EmbyTmdbIndex(emby_item_id="series-7", tmdb_id=7, media_type="tv", title="Test Series", production_year=1999),
        # A film of the same number is another title.
        LibraryTitle(library_id="films", item_id="film", item_type="Movie", name="Test Movie", tmdb_id=7, arrived_at=NOW, missed_readings=0),
    ])
    await db_session.commit()
    await _outlines.outline_gone_series(db_session, 10)
    assert tmdb.asked == ["/tv/7"]


async def test_a_series_removed_as_soon_as_it_was_finished_counts(db_session, tmdb):
    """From the scan to the trophy: Alice saw it all, Bob did not. What she finished is kept, as any other."""
    ids = {}
    for name in ("alice", "bob"):
        ids[name] = (await make_portal_user(db_session, username=name))[0].id
    await seed_achievements(db_session)
    await _gone(db_session, 7, 1, 2, 3)
    await _gone(db_session, 7, 1, 2, 3, season=2)
    await _gone(db_session, 7, 1, 2, 3, who="bob")
    tmdb.answers |= {"/tv/7": _series(3, 3), "/tv/7/season/1": _season(1, 2, 3), "/tv/7/season/2": _season(1, 2, 3)}

    async def given(name: str) -> set[str]:
        await check_all_achievements(db_session, ids[name])
        return set(await db_session.scalars(select(UserAchievement.achievement_id).where(
            UserAchievement.user_id == ids[name], UserAchievement.unlocked.is_(True),
            UserAchievement.achievement_id.in_(("completionist_1", "season_binge_1")),
        )))
    assert await given("alice") == set()

    await _outlines.outline_gone_series(db_session, 10)
    assert await given("alice") == {"completionist_1", "season_binge_1"}
    assert await given("bob") == {"season_binge_1"}
    kept = await db_session.execute(select(FinishedSeries.user_id, FinishedSeries.series_key, FinishedSeries.season_number))
    assert {tuple(row) for row in kept} == {
        (ids["alice"], "tmdb:7", 0), (ids["alice"], "tmdb:7", 1), (ids["alice"], "tmdb:7", 2), (ids["bob"], "tmdb:7", 1),
    }
    assert to_utc(await db_session.scalar(select(SeriesOutline.asked_at))) >= NOW


@pytest.mark.parametrize("status", ["Returning Series", "Ended"])
async def test_a_season_of_a_series_that_goes_on_counts_and_the_series_does_not(db_session, tmdb, status):
    """Alice saw all there is of it: only once it has ended is it all."""
    alice = (await make_portal_user(db_session, username="alice"))[0].id
    await _gone(db_session, 7, 1, 2, 3)
    await _gone(db_session, 7, 1, 2, 3, season=2)
    long_ago = _season(1, 2, 3, out=(400, 390, 380))
    tmdb.answers |= {"/tv/7": _series(3, 3, status=status), "/tv/7/season/1": long_ago, "/tv/7/season/2": long_ago}
    await _outlines.outline_gone_series(db_session, 10)

    player = await load_player(db_session, alice, ["season_binge", "series_completed"])
    assert RULES["season_binge"].read(player).value == 2
    assert RULES["series_completed"].read(player).value == (status == "Ended")


@pytest.mark.parametrize("shelf", [
    {"series": "Renamed", "tmdb_id": 7}, {"series": "Test Series"}, {"series": "Renamed", "series_id": "series-7"},
], ids=["its number", "its name", "its id"])
async def test_one_a_library_may_still_hold_is_judged_on_what_it_holds(db_session, monkeypatch, shelf):
    """Listed when it was gone, it came back with an episode nobody saw."""
    monkeypatch.setattr(scan, "_cache", {"series": [], "told": [7], "told_at": NOW.timestamp()})
    monkeypatch.setattr(scan, "_written_at", None)
    alice = (await make_portal_user(db_session, username="alice"))[0].id
    await _gone(db_session, 7, 1, 2, 3)
    db_session.add(SeriesOutline(tmdb_id=7, seasons={"1": [1, 2, 3]}, asked_at=NOW))
    await db_session.commit()

    async def count() -> int:
        return RULES["series_completed"].read(await load_player(db_session, alice, ["series_completed"])).value
    assert await count() == 1
    await shelve(db_session, held_episode(4, item_id="unseen", **shelf))
    await db_session.commit()
    assert await count() == 0
