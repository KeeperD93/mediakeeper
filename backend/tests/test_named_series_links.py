"""The plays of a series found again are linked to its number one by one, and all of it can be undone."""
import asyncio
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from models.playback_stats import PlaybackCompletion, PlaybackSession
from models.portal.removed_title import RemovedTitle
from models.portal.series_outline import SeriesOutline
from services.portal.named_ids import is_named, named_id
from services.portal.named_series import NamedSeries, link_plays, unlink_all
from services.stats_aggregator import episode_genres
from tests._named_series_helpers import NOW, SEA, WOOD, as_sessions, watch
from tests._play_titles_helpers import EMBY, a_server, repair
from tests._postgres_database import needs_postgres
from tests._stats_recreated_helpers import _client, _run


LINKED = "tmdb:7:testseries"


def _found(tmdb_id: int = 7, title: str = "Test Series") -> NamedSeries:
    return NamedSeries(tmdb_id, title, 2005, "en", [18], NOW)


async def _watched(db, *plays, **fields) -> list[int]:
    """The plays, each with the title it counts as watched. Returns their numbers."""
    sessions = as_sessions(plays, **fields)
    db.add_all(sessions)
    await db.flush()
    db.add_all(
        PlaybackCompletion(
            session_id=play.id, user_id=play.user_id, user_name=play.user_name, item_id=play.item_id, item_type="Episode", item_name=play.item_name,
            series_name=play.series_name, series_id=play.series_id, runtime_seconds=2700, watched_seconds=2700, completed_at=play.ended_at,
        ) for play in sessions
    )
    await db.commit()
    return [play.id for play in sessions]


async def _series_ids(db, model=PlaybackSession, play=PlaybackSession.id) -> list[str | None]:
    return list(await db.scalars(select(model.series_id).order_by(play)))


async def _everything(db) -> list:
    """All that a link writes."""
    return [
        sorted((await db.execute(select(*(column for column in model.__table__.columns if column.key != "id")))).all(), key=str)
        for model in (PlaybackSession, PlaybackCompletion, RemovedTitle)
    ]


async def test_only_the_plays_found_that_have_no_series_are_linked(db_session):
    plays = await _watched(db_session, *watch("alice", SEA[:3]), *watch("alice", WOOD[:1], first=4))
    await db_session.execute(update(PlaybackSession).where(PlaybackSession.id == plays[1]).values(series_id="700"))
    await db_session.execute(update(PlaybackCompletion).where(PlaybackCompletion.session_id == plays[1]).values(series_id="700"))
    for _ in range(2):
        await link_plays(db_session, _found(), plays[:3])
        await db_session.commit()
        assert await _series_ids(db_session) == [LINKED, "700", LINKED, None]
        assert await _series_ids(db_session, PlaybackCompletion, PlaybackCompletion.session_id) == [LINKED, "700", LINKED, None]
    kept = (await db_session.scalars(select(RemovedTitle))).one()
    assert (kept.emby_item_id, kept.tmdb_id, kept.media_type, kept.title, kept.production_year) == (LINKED, 7, "tv", "Test Series", 2005)
    assert (kept.original_language, kept.genre_ids, kept.enriched_at is None) == ("en", [18], False)


async def test_a_length_only_goes_to_the_plays_linked_that_miss_it(db_session):
    """The media server can have said the series, or the length, while TMDB was asked."""
    plays = await _watched(db_session, *watch("alice", SEA[:3]))
    await db_session.execute(update(PlaybackSession).where(PlaybackSession.id == plays[1]).values(series_id="700"))
    await db_session.execute(update(PlaybackSession).where(PlaybackSession.id == plays[2]).values(runtime_ticks=42))
    await link_plays(db_session, _found(), plays, dict.fromkeys(plays, 60))
    assert list(await db_session.scalars(select(PlaybackSession.runtime_ticks).order_by(PlaybackSession.id))) == [60, None, 42]


async def test_more_plays_than_one_query_names(db_session, monkeypatch):
    monkeypatch.setattr("services.portal.named_series._links._CHUNK", 3)
    await link_plays(db_session, _found(), await _watched(db_session, *watch("alice", SEA)))
    assert await _series_ids(db_session) == [LINKED] * len(SEA)


@pytest.mark.parametrize("taken_back", [False, True])
async def test_the_list_made_without_these_plays_is_asked_for_again(db_session, taken_back):
    """What the libraries held of it stays. So does the list of any other series."""
    if taken_back:
        await link_plays(db_session, _found(), await _watched(db_session, *watch("alice", SEA)))
    for number in (7, 8):
        await db_session.merge(SeriesOutline(tmdb_id=number, seasons={"1": [1, 2, 3]}, held={"1": [1]}, asked_at=NOW))
    await db_session.commit()
    if taken_back:
        await unlink_all(db_session)
    else:
        await link_plays(db_session, _found(), await _watched(db_session, *watch("alice", SEA)))
    lists = await db_session.execute(select(SeriesOutline.seasons, SeriesOutline.held, SeriesOutline.asked_at.is_(None)).order_by(SeriesOutline.tmdb_id))
    assert [tuple(one) for one in lists] == [(None, {"1": [1]}, True), ({"1": [1, 2, 3]}, {"1": [1]}, False)]


async def test_all_of_it_can_be_undone(db_session):
    """Neither what the media server said of a series, nor what was kept of one that left, was ever ours."""
    await _watched(db_session, *watch("bob", WOOD[:5], name="Left Later", item_id="900"), series_id="900", runtime_ticks=42)
    db_session.add(RemovedTitle(emby_item_id="900", tmdb_id=9, media_type="tv", title="Left Later", production_year=1999))
    plays = await _watched(db_session, *watch("alice", SEA))
    replaced = await _watched(db_session, *watch("bob", WOOD[5:], name="Left Later", first=6))
    before = await _everything(db_session)
    await link_plays(db_session, _found(), plays, dict.fromkeys(plays, 60))
    await link_plays(db_session, _found(9, "Left Later"), replaced)
    assert None not in await _series_ids(db_session)
    await unlink_all(db_session)
    assert await _everything(db_session) == before


async def test_the_media_server_is_never_asked_about_an_id_of_ours(db_session):
    """Every repair that reads the history goes through it: the episodes are asked about, by their own ids."""
    await link_plays(db_session, _found(), await _watched(db_session, *watch("alice", SEA)))
    await db_session.commit()
    server, recreated = a_server(), _client()
    await repair(db_session, server)
    await _run(db_session, recreated, apply=True)
    with patch.object(episode_genres, "get_internal_client", return_value=server), patch.object(
        episode_genres, "get_active_media_source", AsyncMock(return_value=EMBY),
    ):
        await episode_genres.repair_episode_genres(db_session)
    questions = [str(call) for client in (server, recreated) for call in client.get.await_args_list]
    assert len(questions) >= 3
    assert not [question for question in questions if "tmdb:" in question]


async def test_a_series_back_under_its_ids_takes_its_own_again(db_session):
    """Its disk was off. What the media server says of an episode is worth more than what its title does."""
    await link_plays(db_session, _found(), await _watched(db_session, *watch("alice", SEA[:3])))
    await db_session.commit()
    await repair(db_session, a_server({
        "Id": f"300-1-{n}", "Type": "Episode", "Name": title, "SeriesId": "700", "SeriesName": "Test Series", "ParentIndexNumber": 1, "IndexNumber": n,
    } for n, title in enumerate(SEA[:2], 1)))
    assert await _series_ids(db_session) == ["700", "700", LINKED]
    assert await _series_ids(db_session, PlaybackCompletion, PlaybackCompletion.session_id) == ["700", "700", LINKED]


async def test_a_series_made_again_takes_all_its_plays_with_it(db_session):
    await link_plays(db_session, _found(), await _watched(db_session, *watch("alice", SEA[:4])))
    await db_session.commit()
    episodes = [{"Id": f"new-{n}", "ParentIndexNumber": 1, "IndexNumber": n, "Name": title} for n, title in enumerate(SEA[:3], 1)]
    server = _client(series=[{"Id": "900", "Name": "Test Series"}], episodes=episodes, names={"900": "Test Series"})
    assert (await _run(db_session, server, apply=True))["paired"] == 3
    assert await _series_ids(db_session) == ["900"] * 4


def test_an_id_bears_the_name_and_fits_its_column():
    assert named_id(7, "Test Séries!") == LINKED
    long = named_id(123456789, name := "A Very Long Name " * 9)
    assert len(long) == RemovedTitle.emby_item_id.type.length
    assert is_named(long) and is_named(LINKED)
    assert not is_named("700")
    assert long not in (named_id(123456789, f"{name} (2021)"), named_id(123456788, name))
    assert long == named_id(123456789, name.upper())


@needs_postgres
async def test_two_passes_that_find_the_same_one_wait_for_each_other(db_session):
    plays = await _watched(db_session, *watch("alice", SEA))

    async def one_pass():
        async with AsyncSession(db_session.bind, expire_on_commit=False) as db:
            await link_plays(db, _found(), plays)
            await asyncio.sleep(0.05)
            await db.commit()

    async with asyncio.timeout(30):
        await asyncio.gather(one_pass(), one_pass(), one_pass())
    assert await _series_ids(db_session) == [LINKED] * len(SEA)
    assert len((await db_session.scalars(select(RemovedTitle.id))).all()) == 1
