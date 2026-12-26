"""What TMDB lists of a series is read next to what was played of it: a play linked since makes it asked for again."""
import asyncio

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.playback_stats import PlaybackCompletion
from models.portal.removed_title import RemovedTitle
from models.portal.series_outline import SeriesOutline
from services.portal.emby_index import _outlines
from services.portal.emby_index._outlines import outline_gone_series
from services.portal.named_series import (
    NamedSeries,
    _links,
    link_plays,
    name_gone_series,
    unlink_all,
)
from services.portal.trophy_rules import RULES, load_player
from tests._named_series_helpers import (  # noqa: F401 -- fixtures among them
    NOW,
    SEA,
    WOOD,
    a_recalculation_awaited,
    as_sessions,
    tmdb_of_series,
    watch,
)
from tests._portal_profile_helpers import make_portal_user
from tests._postgres_database import needs_postgres, somebody_waits

pytestmark = pytest.mark.usefixtures("a_recalculation_awaited")
TEN, ELEVEN = {"1": list(range(1, 11))}, {"1": list(range(1, 12))}


def _left_with_its_number(tmdb_id: int, name: str) -> RemovedTitle:
    return RemovedTitle(emby_item_id=f"{tmdb_id}00", tmdb_id=tmdb_id, media_type="tv", title=name, production_year=1974, original_language="ja", genre_ids=[18])


async def _lists(db) -> dict[int, dict | None]:
    return {number: seasons for number, seasons in await db.execute(select(SeriesOutline.tmdb_id, SeriesOutline.seasons))}


async def _finished(db, user_id: int) -> int:
    return RULES["series_completed"].read(await load_player(db, user_id, ["series_completed"])).value


async def test_a_list_asked_for_while_plays_are_linked_is_asked_for_again(db_session, tmdb_of_series, monkeypatch):
    """Bob saw the ten episodes TMDB lists of two series, Alice an eleventh. Hers are linked during the first question of a
    scan: one series is being asked about, the other has yet to be."""
    ids = {who: (await make_portal_user(db_session, username=who))[0].id for who in ("alice", "bob")}
    for number, name, titles in ((7, "Test Series", SEA), (8, "Other Series", WOOD)):
        tmdb_of_series.add(number, name, titles)
        db_session.add(_left_with_its_number(number, name))
        db_session.add_all(as_sessions(watch("bob", titles, name=name, days_ago=20 + number), series_id=f"{number}00"))
        db_session.add_all(as_sessions(watch("alice", [*titles, "The Epilogue"], name=name, days_ago=300 + number)))
    await db_session.commit()

    async def ask(db, path, **options):
        monkeypatch.setattr(_outlines, "ask_tmdb", tmdb_of_series.ask_for)
        await name_gone_series(db)
        return await tmdb_of_series.ask_for(db, path, **options)
    monkeypatch.setattr(_outlines, "ask_tmdb", ask)

    assert await outline_gone_series(db_session, 100) == 1
    assert [seasons for seasons in (await _lists(db_session)).values() if seasons] == [ELEVEN]
    assert await outline_gone_series(db_session, 100) == 0
    assert await _lists(db_session) == {7: ELEVEN, 8: ELEVEN}
    assert (await _finished(db_session, ids["alice"]), await _finished(db_session, ids["bob"])) == (2, 0)


async def test_who_proved_a_series_says_nothing_of_what_others_played(db_session, tmdb_of_series):
    """The media server had taken a remake for it: its eleventh and twelfth episodes, that Bob saw, say so."""
    ids = {who: (await make_portal_user(db_session, username=who))[0].id for who in ("alice", "bob")}
    tmdb_of_series.add(7, "Test Series", SEA)
    db_session.add(_left_with_its_number(7, "Test Series"))
    db_session.add_all(as_sessions(watch("bob", [f"New {title}" for title in (*WOOD, *SEA[:2])], days_ago=20), series_id="700"))
    db_session.add_all(as_sessions(watch("alice", SEA)))
    await db_session.commit()
    await name_gone_series(db_session)
    await outline_gone_series(db_session, 100)
    assert await _lists(db_session) == {7: None}
    assert (await _finished(db_session, ids["alice"]), await _finished(db_session, ids["bob"])) == (0, 0)


async def test_an_episode_played_under_two_ids_is_one_episode(db_session, tmdb_of_series):
    """Six out of ten, seen by both: nobody can have finished the season, and TMDB is not asked what it lists of it."""
    tmdb_of_series.add(7, "Test Series", SEA)
    db_session.add_all([_left_with_its_number(7, "Test Series"), *as_sessions(watch("bob", SEA[:6], days_ago=20), series_id="700"), *as_sessions(watch("alice", SEA[:6]))])
    await db_session.commit()
    await name_gone_series(db_session)
    tmdb_of_series.asked.clear()
    await outline_gone_series(db_session, 100)
    assert tmdb_of_series.questions == {"series": 1}


@needs_postgres
async def test_a_scan_waits_for_the_plays_being_linked(db_session, tmdb_of_series):
    """Nothing was ever asked about this series: there is no list yet to wait for."""
    tmdb_of_series.add(7, "Test Series", SEA)
    db_session.add(_left_with_its_number(7, "Test Series"))
    hers = as_sessions(watch("alice", [*SEA, "The Epilogue"]))
    db_session.add_all([*as_sessions(watch("bob", SEA, days_ago=20), series_id="700"), *hers])
    await db_session.commit()

    async def scan():
        async with AsyncSession(db_session.bind, expire_on_commit=False) as db:
            return await outline_gone_series(db, 100)

    async with asyncio.timeout(30), AsyncSession(db_session.bind, expire_on_commit=False) as db:
        await link_plays(db, NamedSeries(7, "Test Series", 1974, "ja", [18], NOW), [play.id for play in hers])
        scanning = asyncio.create_task(scan())
        await somebody_waits(db_session.bind)
        await db.commit()
        assert await scanning == 1
        assert await scan() == 0
    assert await _lists(db_session) == {7: ELEVEN}


@needs_postgres
async def test_linking_more_of_a_series_and_undoing_it_all_take_turns(db_session, monkeypatch):
    """Each holds what the other wants unless both take it in the same order: one of them would be cut short."""
    series, list_again = NamedSeries(7, "Test Series", 1974, "ja", [18], NOW), _links._list_again
    plays = as_sessions(watch("alice", SEA))
    db_session.add_all([*plays, SeriesOutline(tmdb_id=7, seasons=TEN, asked_at=NOW)])
    await db_session.flush()
    db_session.add_all(PlaybackCompletion(
        session_id=play.id, user_id=play.user_id, user_name=play.user_name, item_id=play.item_id, item_type="Episode", item_name=play.item_name,
        runtime_seconds=2700, watched_seconds=2700, completed_at=play.ended_at,
    ) for play in plays)
    await link_plays(db_session, series, [play.id for play in plays[:5]])
    await db_session.commit()

    undone: list[asyncio.Task] = []
    async with asyncio.timeout(30), AsyncSession(db_session.bind) as linking, AsyncSession(db_session.bind) as undoing:
        async def once_the_other_waits(db, numbers):
            if db is linking:
                undone.append(asyncio.create_task(unlink_all(undoing)))
                await somebody_waits(db_session.bind)
            await list_again(db, numbers)
        monkeypatch.setattr(_links, "_list_again", once_the_other_waits)
        await link_plays(linking, series, [play.id for play in plays[5:]])
        await linking.commit()
        await undone[0]
        await undoing.commit()
    assert await _lists(db_session) == {7: None}
