"""A season in two halves: the first five episodes are here, five more are announced. Only the daily scan of the
series knows it, and a trophy given stays given."""
from datetime import UTC, datetime
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import delete

from models.playback_stats import PlaybackSession
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.watchlist_scans import WatchlistScan
from services.portal.achievements import check_all_achievements, seed_achievements
from services.watchlist_scanner import _emby, _state, _tmdb, full_scan, incremental_scan
from tests._library_inventory_helpers import HOUR, MediaServer, episode, film, read
from tests._portal_profile_helpers import make_portal_user
from tests._stats_recreated_helpers import _client, _run
from tests._trophy_inventory_helpers import DAY, as_known_for_long

CUT_OFF = -1


def _answer(payload, status: int = 200) -> SimpleNamespace:
    return SimpleNamespace(status_code=status, json=lambda: payload)


class Outside:
    """The media server and TMDB, as the daily scan asks them. ``tmdb_says``: a status by the kind of question."""

    def __init__(self, today: datetime, shows: list[dict]) -> None:
        self.today, self.shows = today, shows
        self.series = [{"Id": "s1", "Name": "Test Series s1", "ProviderIds": {"Tmdb": "1"}}]
        self.tmdb_says: dict[str, int] = {}
        self.announced = 10

    async def get(self, url: str, params=None, headers=None, timeout=None):
        if "themoviedb" not in url:
            return _answer({"Items": self.shows if url.endswith("/Episodes") else self.series})
        kind = "season" if "/season/" in url else "series"
        if status := self.tmdb_says.get(kind):
            if status == CUT_OFF:
                raise httpx.ConnectError("TMDB is out of reach")
            return _answer({}, status)
        if kind == "series":
            return _answer({"name": "Test Series s1", "seasons": [{"season_number": 1, "name": "Season 1"}]})
        return _answer({"episodes": [
            {"episode_number": n, "name": f"Story 1 {n}", "air_date": f"{self.today + (20 if n > 5 else -60) * DAY:%Y-%m-%d}"}
            for n in range(1, self.announced + 1)
        ]})


@pytest.fixture
async def outside(db_session, monkeypatch) -> Outside:
    """Alice saw the first half in one evening, three weeks ago; last night's scan told of the second."""
    now = datetime.now(UTC)
    shows = [episode(n) for n in range(1, 6)]
    outside = Outside(now, shows)

    async def config(_db):
        return "http://media.test", "k"

    async def key(_db):
        return "k"

    monkeypatch.setattr(_emby, "_get_emby_config", config)
    monkeypatch.setattr(_emby, "get_internal_client", lambda: outside)
    monkeypatch.setattr(_tmdb, "_get_tmdb_key", key)
    monkeypatch.setattr(_tmdb, "get_external_client", lambda: outside)
    monkeypatch.setattr(_state, "_cache", None)

    await seed_achievements(db_session)
    await make_portal_user(db_session, username="alice")
    db_session.add(EmbyTmdbIndex(emby_item_id="s1", tmdb_id=1, media_type="tv", title="Test Series s1"))
    await db_session.commit()
    await read(db_session, MediaServer(series=shows, films=[film(1)]), now)
    await as_known_for_long(db_session)
    db_session.add_all(_play("alice", item, now - 21 * DAY + n * HOUR) for n, item in enumerate(shows))
    await db_session.commit()
    await _a_night(db_session)
    assert await _given(db_session) == set()
    return outside


def _play(who: str, item: dict, at: datetime) -> PlaybackSession:
    return PlaybackSession(
        session_key=f"{who}-{item['Id']}", user_id=f"emby-{who}", user_name=who, item_id=item["Id"], item_name=item["Name"],
        item_type=item["Type"], series_id=item.get("SeriesId"), series_name=item.get("SeriesName"),
        season_number=item.get("ParentIndexNumber"), episode_number=item.get("IndexNumber"), duration_ticks=item["RunTimeTicks"],
        file_name=f"{item['Name']}.mkv", started_at=at, last_seen_at=at + HOUR / 2, ended_at=at + HOUR / 2, completed_at=at + HOUR / 2,
    )


async def _a_night(db) -> None:
    _tmdb._tmdb_series_cache.clear()
    _tmdb._tmdb_season_cache.clear()
    await full_scan(db)


async def _given(db) -> set[str]:
    unlocks = await check_all_achievements(db, 1)
    return {unlock["achievement_id"] for unlock in unlocks} & {"completionist_1", "season_binge_1"}


async def test_a_film_replaced_does_not_make_the_announced_episodes_forgotten(db_session, outside):
    """Bob saw it: the hourly repair moves his plays to the new file."""
    db_session.add(_play("bob", film(1), datetime.now(UTC) - 5 * DAY))
    await db_session.commit()
    better = {**film(1), "Id": "f1-again"}
    relinked = await _run(db_session, _client(alive={item["Id"] for item in outside.shows}, movies=[better]), apply=True)

    assert (relinked["paired"], relinked["applied"]) == (1, True)
    assert await _given(db_session) == set()


@pytest.mark.parametrize("says", [{"series": 504}, {"season": 429}, {"series": CUT_OFF}], ids=str)
async def test_a_night_tmdb_does_not_answer_changes_nothing(db_session, outside, says):
    outside.tmdb_says = says
    await _a_night(db_session)
    assert await _given(db_session) == set()


@pytest.mark.parametrize("lists", [[], [{"Id": "s2", "Name": "Test Series s2", "ProviderIds": {"Tmdb": "2"}}]], ids=["nothing", "another"])
async def test_a_night_the_media_server_does_not_list_the_series_changes_nothing(db_session, outside, lists):
    """It is starting, or the disk is off: the libraries still hold its episodes for a week."""
    outside.series = lists
    for _ in range(2):
        await _a_night(db_session)
        assert await _given(db_session) == set()


async def test_an_episode_the_media_server_only_announces_is_not_there(db_session, outside):
    """Set to do so, it lists those it lacks, without a file."""
    outside.shows += [episode(n, LocationType="Virtual") for n in range(6, 11)]
    for scan_series in (full_scan, incremental_scan):
        found = (await scan_series(db_session))["series"]
        assert await _given(db_session) == set()
        assert [(one["upcoming_count"], one["seasons"][0]["episode_count_emby"]) for one in found] == [(5, 5)]


async def test_a_scan_gone_from_the_database_says_nothing(db_session, outside):
    """A backup made before the first one, restored: until the next night, nobody knows."""
    await db_session.execute(delete(WatchlistScan))
    await db_session.commit()
    assert await _given(db_session) == set()


@pytest.mark.parametrize("ids", [{"Imdb": "tt1"}, {"Tmdb": "1-test-series"}, None], ids=str)
async def test_a_series_the_media_server_knows_by_another_id_is_asked_about_too(db_session, outside, ids):
    """The title index found its TMDB number, that the trophies read: the scan of the series does as well."""
    await db_session.execute(delete(WatchlistScan))
    await db_session.commit()
    outside.series = [{"Id": "s1", "Name": "Test Series s1", "ProviderIds": ids}]
    await _a_night(db_session)
    assert await _given(db_session) == set()

    outside.announced = 5
    await _a_night(db_session)
    assert await _given(db_session) == {"completionist_1", "season_binge_1"}


async def test_the_second_half_called_off_gives_the_season(db_session, outside):
    """What TMDB says replaces what it said."""
    outside.announced = 5
    await _a_night(db_session)
    assert await _given(db_session) == {"completionist_1", "season_binge_1"}
