"""A watched title that leaves the library: remembered for the trophies, available to nobody."""
import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from core.datetimes import to_utc
from models.playback_stats import PlaybackSession
from models.portal.achievement import UserAchievement
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.removed_title import RemovedTitle
from services.portal.achievements import check_all_achievements, seed_achievements
from services.portal.emby_index import (
    _enrich,
    _sync,
    get_emby_item_by_tmdb,
    is_available_on_emby,
    sync_emby_tmdb_index,
)
from services.portal.emby_index._purge import purge_removed, recall_returned
from services.portal.trophy_rules import RULES, load_player
from tests._empty_schema import empty_schema
from tests._portal_profile_helpers import make_portal_user

ADDED = datetime(2025, 1, 1, 12, tzinfo=UTC)


def _title(item_id: str, tmdb_id: int, media_type: str = "movie", **fields) -> EmbyTmdbIndex:
    return EmbyTmdbIndex(**{
        "emby_item_id": item_id, "tmdb_id": tmdb_id, "media_type": media_type, "title": "Test Movie",
        "production_year": 1960, "original_language": "fr", "collection_id": 77, "genre_ids": [27], "christmas": True,
        "enriched_at": ADDED, "date_created": ADDED, **fields,
    })


def _play(item_id: str, series_id: str | None = None, **fields) -> PlaybackSession:
    started = ADDED + timedelta(days=400)
    return PlaybackSession(**{
        "session_key": f"play-{item_id}", "user_id": "emby-alice", "user_name": "alice", "item_id": item_id,
        "item_name": "Test Movie", "item_type": "Episode" if series_id else "Movie", "series_id": series_id,
        "started_at": started, "ended_at": started + timedelta(hours=2), "completed_at": started + timedelta(hours=2),
        "audio_language": "fre", "file_name": "Test Movie.mkv", **fields,
    })


async def _removed(db) -> dict[str, RemovedTitle]:
    rows = (await db.execute(select(RemovedTitle).execution_options(populate_existing=True))).scalars()
    return {row.emby_item_id: row for row in rows}


async def _indexed(db) -> set[str]:
    return set((await db.execute(select(EmbyTmdbIndex.emby_item_id))).scalars())


@pytest.mark.asyncio
async def test_only_a_watched_title_is_remembered(db_session):
    """A series counts as watched through its episodes."""
    db_session.add_all([
        _title("seen", 1), _title("never-seen", 2), _title("still-here", 3), _title("show", 4, "tv"),
        _play("seen"), _play("still-here"), _play("episode-1", series_id="show"),
    ])
    await db_session.commit()

    assert await purge_removed(db_session, "movie", {"still-here"}) == 2
    assert await purge_removed(db_session, "tv", {"another-show"}) == 1
    await db_session.commit()

    assert await _indexed(db_session) == {"still-here"}
    removed = await _removed(db_session)
    assert set(removed) == {"seen", "show"}
    kept = removed["seen"]
    assert (kept.tmdb_id, kept.media_type, kept.title, kept.production_year) == (1, "movie", "Test Movie", 1960)
    assert (kept.original_language, kept.collection_id) == ("fr", 77)
    assert (to_utc(kept.date_created), to_utc(kept.enriched_at)) == (ADDED, ADDED)


@pytest.mark.asyncio
async def test_a_remembered_title_is_available_to_nobody(db_session):
    db_session.add_all([_title("seen", 1), _play("seen")])
    await db_session.commit()
    assert await is_available_on_emby(db_session, 1, "movie")

    await purge_removed(db_session, "movie", {"another"})
    await db_session.commit()

    assert set(await _removed(db_session)) == {"seen"}
    assert not await is_available_on_emby(db_session, 1, "movie")
    assert await get_emby_item_by_tmdb(db_session, 1, "movie") is None


@pytest.mark.asyncio
@pytest.mark.parametrize("identified_as", [(2, "movie"), (1, "tv")])
async def test_a_title_removed_twice_keeps_the_most_known_of_it(db_session, identified_as):
    db_session.add_all([_title("seen", 1), _play("seen")])
    await db_session.commit()
    await purge_removed(db_session, "movie", {"another"})
    # Back, and gone again before TMDB was asked.
    unasked = {"original_language": None, "collection_id": None, "genre_ids": None, "christmas": None, "enriched_at": None}
    db_session.add(_title("seen", 1, title="Test Movie, restored", **unasked))
    await purge_removed(db_session, "movie", {"another"})
    await db_session.commit()

    kept = (await _removed(db_session))["seen"]
    assert (kept.title, kept.original_language, kept.collection_id, kept.genre_ids, kept.christmas) == ("Test Movie, restored", "fr", 77, [27], True)

    # The same item identified as another title: nothing of the first one is left.
    db_session.add(_title("seen", *identified_as, **unasked))
    await purge_removed(db_session, identified_as[1], {"another"})
    await db_session.commit()
    kept = (await _removed(db_session))["seen"]
    assert (kept.tmdb_id, kept.media_type, kept.original_language, kept.collection_id, kept.genre_ids, kept.christmas) == (*identified_as, None, None, None, None)


@pytest.mark.asyncio
async def test_two_scans_at_once_both_end_well(workspace_tmp_path):
    """The hourly one and the admin's: the other keeps the title once this one has seen it was not."""
    path = workspace_tmp_path / "scans.sqlite"
    path.write_bytes(empty_schema())
    engine = create_async_engine(f"sqlite+aiosqlite:///{path.as_posix()}")
    async with AsyncSession(engine, expire_on_commit=False) as this_one, AsyncSession(engine) as the_other:
        this_one.add_all([_title("seen", 1), _title("seen-too", 2), _play("seen"), _play("seen-too")])
        await this_one.commit()
        execute = this_one.execute

        async def overtaken(statement, *args, **kwargs):
            answer = await execute(statement, *args, **kwargs)
            if "FROM removed_titles" in str(statement):
                this_one.execute = execute
                the_other.add(RemovedTitle(emby_item_id="seen", tmdb_id=1, media_type="movie", title="Test Movie"))
                await the_other.commit()
            return answer

        this_one.execute = overtaken
        async with asyncio.timeout(30):
            assert await purge_removed(this_one, "movie", {"another"}) == 2
            await this_one.commit()

        assert set(await _removed(this_one)) == {"seen", "seen-too"}
        assert await _indexed(this_one) == set()
    await engine.dispose()


@pytest.fixture
def emby(monkeypatch):
    """A media server listing the films it is told to, and no series."""
    listed = {"Movie": [], "Series": []}

    async def get(_url, params=None, **_kwargs):
        found = listed[params["IncludeItemTypes"]]
        return SimpleNamespace(status_code=200, json=lambda: {"Items": found, "TotalRecordCount": len(found)})

    monkeypatch.setattr(_sync, "get_internal_client", lambda: SimpleNamespace(get=AsyncMock(side_effect=get)))
    monkeypatch.setattr(_sync, "get_active_media_source", AsyncMock(
        return_value={"source": "emby", "url": "http://emby.test", "api_key": "k"},
    ))
    return lambda **films: listed.update(Movie=[
        {"Id": item_id, "Name": "Test Movie", "ProviderIds": {"Tmdb": str(tmdb_id)}} for item_id, tmdb_id in films.items()
    ])


@pytest.mark.asyncio
@pytest.mark.parametrize("recent_limit", [None, 50])
async def test_a_title_that_comes_back_takes_what_was_kept_of_it(db_session, emby, recent_limit):
    """A disk unplugged for one scan: TMDB is not asked again about the whole library."""
    db_session.add_all([_title("seen", 1), _title("changed", 2), _title("known", 4, original_language="en")])
    db_session.add_all([_play("seen"), _play("changed"), _play("known")])
    await db_session.commit()
    emby(other=3)
    await sync_emby_tmdb_index(db_session)
    assert set(await _removed(db_session)) == {"seen", "changed", "known"}

    emby(other=3, seen=1, changed=9)
    await sync_emby_tmdb_index(db_session, recent_limit=recent_limit)

    back = {row.emby_item_id: row for row in (await db_session.execute(
        select(EmbyTmdbIndex).execution_options(populate_existing=True)
    )).scalars()}
    assert (back["seen"].original_language, back["seen"].collection_id, to_utc(back["seen"].enriched_at)) == ("fr", 77, ADDED)
    assert [(back[title].genre_ids, back[title].christmas) for title in ("seen", "changed")] == [([27], True), (None, None)]
    # Under the same id but identified as another title: nothing of it is taken.
    assert (back["changed"].original_language, back["changed"].collection_id, back["changed"].enriched_at) == (None, None, None)
    assert set(await _removed(db_session)) == {"changed", "known"}


@pytest.mark.asyncio
async def test_a_title_that_comes_back_keeps_what_was_learnt_since(db_session):
    db_session.add_all([
        _title("seen", 1, original_language="ja", collection_id=None),
        RemovedTitle(emby_item_id="seen", tmdb_id=1, media_type="movie", original_language="fr", collection_id=77),
    ])
    await db_session.commit()
    await recall_returned(db_session)
    await db_session.commit()

    title = (await db_session.execute(select(EmbyTmdbIndex).execution_options(populate_existing=True))).scalar_one()
    assert (title.original_language, title.collection_id) == ("ja", None)
    assert await _removed(db_session) == {}


@pytest.mark.asyncio
@pytest.mark.parametrize(("given", "year"), [(None, 1972), (1971, 1971)])
async def test_a_title_that_comes_back_keeps_the_year_the_server_does_not_give(db_session, given, year):
    """TMDB said it, and is not asked again."""
    db_session.add_all([
        _title("seen", 1, production_year=given, enriched_at=None),
        RemovedTitle(emby_item_id="seen", tmdb_id=1, media_type="movie", production_year=1972, enriched_at=ADDED, genre_ids=[]),
    ])
    await db_session.commit()
    await recall_returned(db_session)
    await db_session.commit()
    assert await db_session.scalar(select(EmbyTmdbIndex.production_year)) == year


@pytest.mark.asyncio
async def test_a_full_scan_remembers_and_a_broken_one_removes_nothing(db_session, emby):
    emby(**{"still-here": 3})
    db_session.add_all([
        _title("seen", 1), _title("still-here", 3), _title("show", 4, "tv"), _play("seen"), _play("episode-1", "show"),
    ])
    await db_session.commit()

    result = await sync_emby_tmdb_index(db_session)

    assert result["purged"] == 1
    # No series was listed at all: that says nothing about the ones the index holds.
    assert await _indexed(db_session) == {"still-here", "show"}
    assert set(await _removed(db_session)) == {"seen"}


@pytest.mark.asyncio
async def test_a_title_removed_before_its_turn_is_still_asked_about(db_session, monkeypatch):
    db_session.add_all([_title("seen", 1, original_language=None, collection_id=None, enriched_at=None), _play("seen")])
    await db_session.commit()
    await purge_removed(db_session, "movie", {"another"})
    answer = SimpleNamespace(
        status_code=200, json=lambda: {"original_language": "en", "belongs_to_collection": {"id": 88}},
    )
    monkeypatch.setattr(_enrich, "get_external_client", lambda: SimpleNamespace(get=AsyncMock(return_value=answer)))

    assert await _enrich.enrich_index(db_session, "key") == {"enriched": 1, "left_to_enrich": 0, "left_watched": 0}

    kept = (await _removed(db_session))["seen"]
    assert (kept.original_language, kept.collection_id) == ("en", 88)


@pytest.mark.asyncio
async def test_trophies_count_a_removed_title_and_the_series_of_an_episode(db_session):
    alice, _ = await make_portal_user(db_session, username="alice")
    await seed_achievements(db_session)
    db_session.add_all([
        _title("seen", 1), _title("show", 4, "tv", title="Test Show"), _title("back", 5),
        _play("seen"), _play("episode-1", series_id="show", series_name="Test Show"), _play("back"),
    ])
    await db_session.commit()
    await purge_removed(db_session, "movie", {"another"})
    db_session.add(_title("back", 5, production_year=2000, original_language="en"))
    await db_session.commit()

    player = await load_player(db_session, alice.id, RULES)

    assert {item_id: title.removed for item_id, title in player.titles.items()} == {
        "seen": True, "show": False, "back": False,
    }
    assert {play.item_id: player.title_of(play) is not None for play in player.plays} == {
        "seen": True, "episode-1": True, "back": True,
    }
    await check_all_achievements(db_session, alice.id)
    progress = dict((await db_session.execute(
        select(UserAchievement.achievement_id, UserAchievement.progress)
        .where(UserAchievement.achievement_id.in_(("secret_classic", "secret_purist", "time_traveler_1")))
    )).all())
    assert progress == {"secret_classic": 1, "secret_purist": 2, "time_traveler_1": 2}
