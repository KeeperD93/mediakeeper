"""An imported play is in the library the backup, or the media server, says; nobody makes one up."""
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from constants.libraries import LISTED_COLLECTION_TYPES
from models.library_title import LibraryTitle
from models.playback_stats import LibraryCache, PlaybackSession
from services.portal.trophy_rules import RULES, load_player
from services.stats_aggregator.libraries import _repair, repair_library_names
from services.stats_import import import_jellystats_backup
from tests._portal_profile_helpers import make_portal_user

pytestmark = pytest.mark.asyncio

EVENING = datetime(2026, 3, 10, 20, tzinfo=UTC)
EMBY = {"source": "emby", "url": "http://emby.test", "api_key": "k"}
FRENCH, ENGLISH = ("Films", "Séries"), ("Movies", "TV Shows")


def _entry(number: int, item_id: str, series: str | None = None, **fields) -> dict:
    return {
        "Id": f"uuid-{number}", "UserId": "emby-alice", "UserName": "alice", "NowPlayingItemId": item_id, "SeriesName": series,
        "NowPlayingItemName": f"{series} - S01E01 - Test" if series else "Test Movie", "PlaybackDuration": 7200,
        "ActivityDateInserted": (EVENING + timedelta(days=number)).isoformat(), **fields,
    }


ACTIVITY = [_entry(1, "film-1"), _entry(2, "series-1", "Test Show"), _entry(3, "song-1", MediaStreams=[{"Type": "Audio"}])]
PLUGIN = [
    {"rowid": f"9{n}", "UserId": "emby-alice", "ItemId": item, "ItemType": kind, "ItemName": name, "PlayDuration": 7200,
     "DateCreated": (EVENING + timedelta(days=30 + n)).isoformat()}
    for n, (item, kind, name) in enumerate((("film-1", "Movie", "Test Movie"), ("episode-1", "Episode", "Test Show - s01e01 - Test"), ("song-1", "Audio", "Test Song")))
]


async def _libraries_of(db) -> list[tuple[str | None, str | None]]:
    rows = await db.execute(select(PlaybackSession.library_name, PlaybackSession.library_id).order_by(PlaybackSession.started_at))
    return [tuple(row) for row in rows]


async def _has_libraries(db, names: tuple[str, str]) -> None:
    now = datetime.now(UTC)
    for number, (name, kind) in enumerate(zip(names, ("movies", "tvshows"), strict=True)):
        assert kind in LISTED_COLLECTION_TYPES
        db.add_all([
            LibraryCache(lib_id=f"lib-{number}", name=name, collection_type=kind, listed_at=now, updated_at=now),
            LibraryTitle(library_id=f"lib-{number}", item_id=f"title-{number}", item_type="Movie", name="Test", arrived_at=now),
        ])
    await db.commit()


async def _repair_with(db, where: dict[str, tuple[str, str]]) -> list[str]:
    """The media server knows where these titles are, and no longer has the others. Those it was asked about."""
    asked = []

    async def ancestors(item_id, *_):
        asked.append(item_id)
        return [{"Type": "CollectionFolder", "Name": where[item_id][0], "Id": where[item_id][1]}] if item_id in where else []

    with patch.object(_repair, "get_active_media_source", AsyncMock(return_value=EMBY)), \
            patch("services.stats_collector._emby_admin_user_id", AsyncMock(return_value="admin-1")), \
            patch("services.stats_collector._fetch_ancestors", ancestors):
        await repair_library_names(db)
    return asked


async def test_a_library_nothing_says_is_left_out(db_session):
    await import_jellystats_backup(db_session, {"jf_playback_activity": ACTIVITY, "jf_playback_reporting_plugin_data": PLUGIN})
    assert await _libraries_of(db_session) == [(None, None)] * 6


async def test_a_library_the_backup_says_is_kept(db_session):
    """Its first two plays only: a later backup that knows the third one tells the play already here."""
    known = {
        "jf_libraries": [{"Id": "1", "Name": "Movies", "CollectionType": "movies"}, {"Id": "2", "Name": "TV Shows", "CollectionType": "tvshows"}],
        "jf_library_items": [{"Id": "film-1", "ParentId": "1"}, {"Id": "series-1", "ParentId": "2", "Type": "Series"}],
        "jf_playback_activity": ACTIVITY,
        "jf_playback_reporting_plugin_data": PLUGIN[:1],
    }
    await import_jellystats_backup(db_session, known)
    assert await _libraries_of(db_session) == [("Movies", None), ("TV Shows", None), (None, None), ("Movies", None)]

    known["jf_library_items"].append({"Id": "song-1", "ParentId": "3"})
    known["jf_libraries"].append({"Id": "3", "Name": "Music", "CollectionType": "music"})
    await import_jellystats_backup(db_session, known)
    assert await _libraries_of(db_session) == [("Movies", None), ("TV Shows", None), ("Music", None), ("Movies", None)]


@pytest.mark.parametrize("names", [FRENCH, ENGLISH])
async def test_the_same_history_goes_as_far_whatever_the_libraries_are_called(db_session, names):
    alice, _ = await make_portal_user(db_session, username="alice")
    await _has_libraries(db_session, names)
    await import_jellystats_backup(db_session, {"jf_playback_activity": ACTIVITY[:2]})
    await db_session.execute(PlaybackSession.__table__.update().values(runtime_ticks=7200 * 10**7))
    await db_session.commit()

    async def explored() -> int:
        return RULES["library_explorer"].read(await load_player(db_session, alice.id, {"library_explorer"})).value

    assert await explored() == 0
    await _repair_with(db_session, {"film-1": (names[0], "lib-0"), "series-1": (names[1], "lib-1")})
    assert await explored() == 1


async def test_a_library_made_up_before_is_asked_about_once_and_put_right(db_session):
    """A server that does have « Films »: the name of the plays was a real one, not theirs."""
    await _has_libraries(db_session, FRENCH)
    db_session.add_all([
        PlaybackSession(session_key=key, user_id="emby-alice", user_name="alice", item_id=item, item_name="Test Movie", item_type="Movie",
                        library_name=name, library_id=library_id, started_at=EVENING + timedelta(days=n), runtime_ticks=length)
        for n, (key, item, name, library_id, length) in enumerate((
            ("js_1", "film-1", "Films", None, 1), ("jsplugin_2", "film-2", "Films", None, 1), ("js_3", "gone", "Films", None, 1),
            ("js_4", "film-4", "Films", "lib-0", 1), ("collected-5", "film-5", "Films", None, None), ("js_6", "film-6", "Séries", None, 1),
            # Nothing proves its id is still that of the film played: a server installed again gave it to another.
            ("js_7", "film-7", "Films", None, None),
        ))
    ])
    await db_session.commit()
    where = {f"film-{n}": ("Séries", "lib-1") for n in range(1, 8)} | {"film-2": ("Films", "lib-0")}

    assert await _repair_with(db_session, where) == ["film-1", "film-2", "gone", "film-6"]
    assert await _libraries_of(db_session) == [
        ("Séries", "lib-1"), ("Films", "lib-0"), ("Films", None), ("Films", "lib-0"), ("Films", None), ("Séries", "lib-1"),
        ("Films", None),
    ]
    assert await _repair_with(db_session, where) == []


async def test_two_libraries_of_one_name_are_not_asked_about_at_each_pass(db_session):
    """The name alone cannot say which one it is: nothing more is learnt by asking again so soon."""
    now = datetime.now(UTC)
    db_session.add_all([LibraryCache(lib_id=lib_id, name="Films", collection_type="movies", updated_at=now) for lib_id in ("1", "2")])
    db_session.add(PlaybackSession(
        session_key="js_1", user_id="emby-alice", user_name="alice", item_id="film-1", item_name="Test Movie", item_type="Movie", library_name="Films",
        runtime_ticks=7200 * 10**7,
    ))
    await db_session.commit()

    folders = [{"Type": "Folder", "Name": "Films", "Id": "77"}]
    with patch.object(_repair, "get_active_media_source", AsyncMock(return_value=EMBY)), \
            patch("services.stats_collector._emby_admin_user_id", AsyncMock(return_value="admin-1")), \
            patch("services.stats_collector._fetch_ancestors", AsyncMock(return_value=folders)) as asked:
        await repair_library_names(db_session)
        await repair_library_names(db_session)
    assert asked.await_count == 1
    assert await _libraries_of(db_session) == [("Films", None)]
