"""Shared setup for the tests of the titles marked as adult by hand. Fictional data only."""
from unittest.mock import AsyncMock, MagicMock

from sqlalchemy import select

from constants.adult_marks import MARK_CONFIRMED
from models.portal.adult_mark import AdultMark, AdultMarkReport
from services.portal.adult_marks_cache import forget_confirmed_marks
from tests._portal_profile_helpers import PORTAL_COOKIE, portal_token

REPORT_URL = "/api/portal/catalog/adult-report"

FILM = {"id": 1, "title": "Test Movie", "genre_ids": [18], "poster_path": "/a.jpg"}
OTHER_FILM = {"id": 2, "title": "Test Movie 2", "genre_ids": [18], "poster_path": "/b.jpg"}


async def add_mark(
    db, tmdb_id: int, media_type: str = "movie", *, status: str = MARK_CONFIRMED, reporters: tuple[int, ...] = (), **values,
) -> AdultMark:
    """A row written straight to the database, as if decided earlier, with the ids of who reported it."""
    mark = AdultMark(tmdb_id=tmdb_id, media_type=media_type, title="Test Movie", status=status, **values)
    db.add(mark)
    await db.flush()
    db.add_all(AdultMarkReport(mark_id=mark.id, user_id=user_id) for user_id in reporters)
    await db.commit()
    forget_confirmed_marks()
    return mark


async def marks(db) -> list[AdultMark]:
    query = select(AdultMark).order_by(AdultMark.id).execution_options(populate_existing=True)
    return list((await db.execute(query)).scalars())


async def reports(db) -> list[tuple[int, str, int]]:
    """Every report, the first one first: (TMDB id, media type, member)."""
    rows = await db.execute(
        select(AdultMark.tmdb_id, AdultMark.media_type, AdultMarkReport.user_id)
        .join(AdultMarkReport, AdultMarkReport.mark_id == AdultMark.id).order_by(AdultMarkReport.id)
    )
    return [tuple(row) for row in rows]


def tmdb_client(results: list[dict]) -> AsyncMock:
    """A fake TMDB client answering one page of list results."""
    resp = MagicMock(status_code=200)
    resp.json = MagicMock(return_value={"results": results, "total_pages": 1, "total_results": len(results)})
    return AsyncMock(get=AsyncMock(return_value=resp))


def sign_in(client, username: str) -> None:
    client.cookies.set(PORTAL_COOKIE, portal_token(username))


def serve_lists(monkeypatch) -> AsyncMock:
    """TMDB answering two harmless films to the lists and the categories."""
    client = tmdb_client([FILM, OTHER_FILM])
    for module in ("discover_lists", "discover_categories"):
        monkeypatch.setattr(f"services.portal.{module}.get_external_client", lambda: client)
        monkeypatch.setattr(f"services.portal.{module}._get_tmdb_key", AsyncMock(return_value="k"))
        monkeypatch.setattr(f"services.portal.{module}.resolve_runtimes", AsyncMock())
    return client


def ids(items) -> list[int]:
    return [item["tmdb_id"] for item in items]
