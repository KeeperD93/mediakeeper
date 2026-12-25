"""Members who follow series and wait for films, the library that gets them, and TMDB."""
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from sqlalchemy import select, update

from models.library_title import LibraryTitle
from models.playback_stats import LibraryCache
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.event import MKNotification
from models.portal.follow import FollowedSeries, SeriesFollow
from models.portal.social import ReleaseReminder
from services.portal.discover_details import _details

SHOW = 501
FILM = 601
# On the hour, long enough ago for any pass to look at what it read.
READ_AT = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - timedelta(days=2)
HOUR = timedelta(hours=1)


def film_details(tmdb_id: int = FILM, *, day: str | None = None, **more) -> dict:
    """A film as TMDB details it, out on ``day`` in France."""
    releases = [{"iso_3166_1": "FR", "release_dates": [{"type": 3, "release_date": f"{day}T00:00:00.000Z"}]}] if day else []
    return {
        "id": tmdb_id, "title": f"Test Movie {tmdb_id}", "overview": "A drama.", "status": "Post Production",
        "poster_path": "/film.jpg", "genres": [{"id": 18, "name": "Drama"}], "release_dates": {"results": releases}, **more,
    }


def show_details(tmdb_id: int = SHOW, **more) -> dict:
    return {
        "id": tmdb_id, "name": f"Test Show {tmdb_id}", "overview": "A drama.", "status": "Returning Series",
        "poster_path": "/show.jpg", "genres": [{"id": 18, "name": "Drama"}], **more,
    }


class Tmdb:
    """``titles``: what it knows, by ``movie/1`` or ``tv/1``. A number stands for an HTTP error, and
    ``None`` for no answer at all. ``asked``: each title it was asked about, in order."""

    def __init__(self) -> None:
        self.titles: dict[str, dict | int | None] = {}
        self.asked: list[str] = []

    async def get(self, url: str, **_request) -> SimpleNamespace:
        title = "/".join(url.split("/")[-2:])
        self.asked.append(title)
        answer = self.titles.get(title, 404)
        if answer is None:
            raise TimeoutError
        status = answer if isinstance(answer, int) else 200
        return SimpleNamespace(status_code=status, json=lambda: answer if status == 200 else {})


def answers_for_tmdb(monkeypatch) -> Tmdb:
    tmdb = Tmdb()

    async def key(_db) -> str:
        return "test-key"

    async def nothing(*_args, **_kwargs) -> None:
        return None

    monkeypatch.setattr(_details, "get_external_client", lambda: tmdb)
    monkeypatch.setattr(_details, "_get_tmdb_key", key)
    monkeypatch.setattr(_details, "merge_original_language_videos", nothing)
    monkeypatch.setattr(_details, "resolve_runtimes", nothing)
    return tmdb


async def library_read(db, at: datetime = READ_AT) -> None:
    """The hourly pass read the libraries at that time."""
    if await db.scalar(select(LibraryCache.id)) is None:
        db.add(LibraryCache(lib_id="series", name="Series", collection_type="tvshows"))
        await db.flush()
    await db.execute(update(LibraryCache).values(updated_at=at))
    await db.commit()


async def episodes_land(
    db, tmdb_id: int | None, season: int, *numbers: int, library: str = "series", at: datetime = READ_AT, last: int | None = None,
) -> None:
    """The pass of ``at`` finds these episodes. ``last``: the last one their file holds."""
    db.add_all(
        LibraryTitle(
            library_id=library, item_id=f"{library}-{tmdb_id}-{season}-{number}", item_type="Episode", name=f"Story {season} {number}",
            series_id=f"show-{tmdb_id}", series_key="test show", season_number=season, episode_number=number,
            last_episode_number=last, tmdb_id=tmdb_id, arrived_at=at,
        )
        for number in numbers
    )
    await library_read(db, at)


async def in_library(db, tmdb_id: int, media_type: str = "movie") -> None:
    """The title is in the index of the library."""
    db.add(EmbyTmdbIndex(
        emby_item_id=f"{media_type}-{tmdb_id}", tmdb_id=tmdb_id, media_type=media_type, title=f"Indexed {tmdb_id}",
    ))
    await db.commit()


async def follows(db, *user_ids: int, tmdb_id: int = SHOW, since: datetime = READ_AT - HOUR, **more) -> None:
    db.add_all(
        SeriesFollow(user_id=user_id, tmdb_id=tmdb_id, title=f"Test Show {tmdb_id}", created_at=since, **more)
        for user_id in user_ids
    )
    await db.commit()


async def waits_for(db, user_id: int, tmdb_id: int = FILM, *, day: datetime | None = None, **more) -> None:
    db.add(ReleaseReminder(
        user_id=user_id, tmdb_id=tmdb_id, media_type="movie", title=f"Test Movie {tmdb_id}", release_date=day, **more,
    ))
    await db.commit()


async def known_episodes(db, tmdb_id: int = SHOW) -> dict | None:
    return await db.scalar(select(FollowedSeries.known_episodes).where(FollowedSeries.tmdb_id == tmdb_id))


async def told(db, user_id: int) -> list[tuple[str, dict]]:
    """What the bell of this member holds, in order."""
    rows = await db.execute(
        select(MKNotification.type, MKNotification.payload).where(MKNotification.user_id == user_id).order_by(MKNotification.id)
    )
    return [(kind, payload) for kind, payload in rows]
