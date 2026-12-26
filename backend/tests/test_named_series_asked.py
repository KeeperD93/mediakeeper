"""A name looked for waits a month before the next time, unless some more of what it was played under has no series."""
import pytest
from sqlalchemy import delete, func, select, update

from models.playback_stats import PlaybackSession
from models.portal.removed_title import RemovedTitle
from services.portal.named_series import count_series_to_find, name_gone_series
from services.stats_import import import_jellystats_backup, purge_jellystats_import
from tests._named_series_helpers import (  # noqa: F401 -- fixtures among them
    SEA,
    WOOD,
    a_recalculation_awaited,
    as_sessions,
    tmdb_of_series,
    watch,
)

pytestmark = pytest.mark.usefixtures("a_recalculation_awaited")


async def _import(db, who: str, titles=SEA) -> None:
    """The backup of the other tool, episode by episode."""
    report = await import_jellystats_backup(db, [{"jf_playback_activity": [{
        "Id": f"{who}-{play.place}", "UserId": f"emby-{who}", "UserName": who, "NowPlayingItemId": play.item_id, "EpisodeId": play.item_id,
        "SeriesName": play.name, "NowPlayingItemName": f"{play.name} - S01E{play.place[1]:02d} - {play.title}", "PlaybackDuration": 45 * 60,
        "ActivityDateInserted": play.started_at.isoformat(),
    } for play in watch(who, titles, days_ago={"alice": 300, "bob": 200}[who])]}])
    assert report["playback_imported"] == len(titles)


async def _linked(db) -> dict[str, int]:
    """How many plays of each member have their series."""
    return dict((await db.execute(
        select(PlaybackSession.user_name, func.count(PlaybackSession.series_id)).group_by(PlaybackSession.user_name)
    )).all())


async def test_what_is_imported_again_is_looked_for_again(db_session, tmdb_of_series):
    tmdb_of_series.add(7, "Test Series", SEA)
    await _import(db_session, "alice")
    await name_gone_series(db_session)
    await purge_jellystats_import(db_session)
    await _import(db_session, "alice")
    assert await count_series_to_find(db_session) == 1
    await name_gone_series(db_session)
    assert await _linked(db_session) == {"alice": 10}
    assert await count_series_to_find(db_session) == 0


async def test_what_another_import_brings_is_looked_for_at_once(db_session, tmdb_of_series):
    tmdb_of_series.add(7, "Test Series", SEA)
    await _import(db_session, "alice")
    await name_gone_series(db_session)
    await _import(db_session, "bob")
    await name_gone_series(db_session)
    assert await _linked(db_session) == {"alice": 10, "bob": 10}


async def test_links_lost_with_an_older_version_are_found_again(db_session, tmdb_of_series):
    """Going back to it drops their columns and leaves the settings."""
    tmdb_of_series.add(7, "Test Series", SEA)
    db_session.add_all(as_sessions(watch("alice", SEA)))
    await db_session.commit()
    await name_gone_series(db_session)
    await db_session.execute(update(PlaybackSession).values(series_id=None))
    await db_session.execute(delete(RemovedTitle))
    await db_session.commit()
    await name_gone_series(db_session)
    assert await _linked(db_session) == {"alice": 10}


async def test_what_is_imported_while_tmdb_is_asked_was_not_looked_for(db_session, tmdb_of_series):
    """Bob's history comes between two questions about hers."""
    tmdb_of_series.add(7, "Test Series", SEA)
    db_session.add_all(as_sessions(watch("alice", SEA)))
    await db_session.commit()
    ask = tmdb_of_series.ask

    async def ask_meanwhile(path, language="fr-FR", **params):
        if not tmdb_of_series.asked:
            db_session.add_all(as_sessions(watch("bob", SEA, days_ago=200)))
            await db_session.commit()
        return await ask(path, language, **params)
    tmdb_of_series.ask = ask_meanwhile
    await name_gone_series(db_session)
    assert await _linked(db_session) == {"alice": 10, "bob": 0}
    await name_gone_series(db_session)
    assert await _linked(db_session) == {"alice": 10, "bob": 10}


async def test_a_name_with_nothing_more_waits(db_session, tmdb_of_series):
    """Some of its plays were found to be of no series: less of them changes nothing."""
    tmdb_of_series.add(7, "Test Series", SEA)
    db_session.add_all(as_sessions([*watch("alice", SEA), *watch("bob", WOOD, days_ago=200)]))
    await db_session.commit()
    await name_gone_series(db_session)
    assert await _linked(db_session) == {"alice": 10, "bob": 0}
    await db_session.execute(delete(PlaybackSession).where(PlaybackSession.item_name == WOOD[0]))
    await db_session.commit()
    questions = len(tmdb_of_series.asked)
    assert await count_series_to_find(db_session) == 0
    await name_gone_series(db_session)
    assert len(tmdb_of_series.asked) == questions
