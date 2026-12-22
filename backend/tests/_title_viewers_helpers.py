"""A small library and its plays, for the tests of « who watched this title ». Fictional data only."""
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

from models.playback_stats import PlaybackCompletion, PlaybackSession
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from services.portal import title_plays
from services.portal.title_viewers import get_title_viewers

FILM_ID = 12345
FILM_URL = f"/api/portal/catalog/viewers/movie/{FILM_ID}"
SERIES_ID = 67890
SERIES_URL = f"/api/portal/catalog/viewers/tv/{SERIES_ID}"
TICK = 10_000_000
RUNTIME = 6000  # seconds
DAY = datetime(2026, 3, 1, 20, tzinfo=UTC)


async def index(db, *items: str, tmdb_id: int = FILM_ID, media_type: str = "movie", title: str = "Test Movie") -> None:
    """The library holds these ids of the media server for one title."""
    db.add_all(
        EmbyTmdbIndex(emby_item_id=item, tmdb_id=tmdb_id, media_type=media_type, title=title) for item in items
    )
    await db.commit()


async def play(
    db, who: str, *, item: str = "film-1", emby_id: str | None = None, days: int = 0, share: float = 1.0,
    watched: int | None = None, done: bool | None = None, runtime: int = RUNTIME, **columns,
) -> PlaybackSession:
    """One play by the media server user ``who``, stopped at ``share`` of the title."""
    started = DAY + timedelta(days=days)
    seconds = int(RUNTIME * share) if watched is None else watched
    values = {
        "user_id": emby_id or f"emby-{who}", "user_name": who, "item_id": item,
        "item_name": "Test Movie", "item_type": "Movie", **columns,
    }
    row = PlaybackSession(
        session_key=f"{who}-{item}-{days}-{share}-{watched}", duration_ticks=runtime * TICK,
        position_ticks=int(RUNTIME * share) * TICK, started_at=started, last_seen_at=started + timedelta(hours=3),
        ended_at=started + timedelta(hours=3), is_active=False, measured=True,
        watched_seconds=seconds, exclusive_seconds=seconds // 2, **values,
    )
    db.add(row)
    await db.flush()
    if share >= 0.9 if done is None else done:
        db.add(PlaybackCompletion(
            session_id=row.id, runtime_seconds=RUNTIME, watched_seconds=seconds,
            completed_at=started + timedelta(hours=2), **values,
        ))
    await db.commit()
    return row


async def film_viewers(db) -> dict[str, dict]:
    """Who watched the film, by the name shown, in the order shown."""
    answer = await get_title_viewers(db, "movie", FILM_ID, "fr")
    return {viewer["display_name"]: viewer for viewer in answer["viewers"]}


async def watch_episode(db, who: str, season: int | None, number: int | None, *, item: str | None = None, **kw):
    return await play(
        db, who, item=item or f"s{season}e{number}", item_type="Episode", item_name=f"Episode {number}",
        season_number=season, episode_number=number, **{"series_name": "Test Series", **kw},
    )


def episode(season: int | None, number: int | None, *, item: str | None = None, missing: bool = False) -> dict:
    """An episode as the media server lists it."""
    return {
        "Id": item or f"s{season}e{number}", "ParentIndexNumber": season, "IndexNumber": number,
        "LocationType": "Virtual" if missing else "FileSystem",
    }


def serve_episodes(monkeypatch, shows: dict[str, list[dict] | int | Exception]) -> AsyncMock:
    """What the media server answers for the episodes of each series id."""
    async def get(url, **_):
        answer = shows[url.split("/")[-2]]
        if isinstance(answer, Exception):
            raise answer
        status = answer if isinstance(answer, int) else 200
        return MagicMock(status_code=status, json=lambda: {"Items": answer})

    client = AsyncMock(get=AsyncMock(side_effect=get))
    monkeypatch.setattr(title_plays, "get_internal_client", lambda: client)
    monkeypatch.setattr(title_plays, "_get_emby_config", AsyncMock(return_value=("http://emby.test", "k")))
    return client
