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


async def index(
    db, *items: str, tmdb_id: int = FILM_ID, media_type: str = "movie", title: str = "Test Movie", year: int | None = None,
) -> None:
    """The library holds these ids of the media server for one title."""
    db.add_all(
        EmbyTmdbIndex(emby_item_id=item, tmdb_id=tmdb_id, media_type=media_type, title=title, production_year=year)
        for item in items
    )
    await db.commit()


async def play(
    db, who: str, *, item: str = "film-1", emby_id: str | None = None, days: int = 0, share: float = 1.0,
    watched: int | None = None, done: bool | None = None, runtime: int = RUNTIME, imported: bool = False,
    file_name: str | None = None, **columns,
) -> PlaybackSession:
    """One play by the media server user ``who``, stopped at ``share`` of the title. An
    ``imported`` one comes with neither runtime nor end, as from another tool."""
    started = DAY + timedelta(days=days)
    if imported:
        runtime, done = 0, False
    seconds = int(RUNTIME * share) if watched is None else watched
    values = {
        "user_id": emby_id or f"emby-{who}", "user_name": who, "item_id": item,
        "item_name": "Test Movie", "item_type": "Movie", **columns,
    }
    row = PlaybackSession(
        session_key=f"{'js_' if imported else ''}{who}-{item}-{days}-{share}-{watched}",
        file_name=file_name, duration_ticks=runtime * TICK,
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


def _title(season: int | None, number: int | None) -> str:
    """The title of an episode, in the history and in the library unless a test says otherwise."""
    return f"Test Story {season}-{number}"


async def watch_episode(db, who: str, season: int | None, number: int | None, *, item: str | None = None, **kw):
    return await play(
        db, who, item=item or f"s{season}e{number}", item_type="Episode", season_number=season, episode_number=number,
        **{"series_name": "Test Series", "item_name": _title(season, number), **kw},
    )


def episode(
    season: int | None, number: int | None, *, item: str | None = None, missing: bool = False, runtime: int | None = None,
    title: str | None = None,
) -> dict:
    """An episode as the media server lists it."""
    return {
        "Id": item or f"s{season}e{number}", "ParentIndexNumber": season, "IndexNumber": number,
        "Name": title or _title(season, number),
        "LocationType": "Virtual" if missing else "FileSystem",
        **({"RunTimeTicks": runtime * TICK} if runtime else {}),
    }


def serve_films(monkeypatch, runtimes: dict[str, int] | int) -> AsyncMock:
    """The media server knows these films and their runtimes, or only answers an error."""
    if isinstance(runtimes, int):
        return _serve(monkeypatch, lambda _: runtimes)
    return _serve(monkeypatch, lambda _: [
        {"Id": item, "RunTimeTicks": seconds * TICK} for item, seconds in runtimes.items()
    ])


def serve_episodes(monkeypatch, shows: dict[str, list[dict] | int | Exception]) -> AsyncMock:
    """What the media server answers for the episodes of each series id."""
    return _serve(monkeypatch, lambda url: shows[url.split("/")[-2]])


def _serve(monkeypatch, answers) -> AsyncMock:
    async def get(url, **_):
        answer = answers(url)
        if isinstance(answer, Exception):
            raise answer
        status = answer if isinstance(answer, int) else 200
        return MagicMock(status_code=status, json=lambda: {"Items": answer})

    client = AsyncMock(get=AsyncMock(side_effect=get))
    monkeypatch.setattr(title_plays, "get_internal_client", lambda: client)
    monkeypatch.setattr(title_plays, "_get_emby_config", AsyncMock(return_value=("http://emby.test", "k")))
    return client
