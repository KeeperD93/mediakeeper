"""No catalog page holds a database connection while TMDB answers: during an outage, a few
visitors on the home would leave every other page waiting for one."""
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import update

import main
from core.database import get_db
from models.playback_stats import PlaybackSession
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.profile import UserProfile
from services.portal import adult_marks_cache
from tests._adult_marks_helpers import FILM, sign_in

pytestmark = pytest.mark.asyncio

CALLERS = (
    "services.tmdb", "services.portal.discover_lists", "services.portal.discover_categories",
    "services.portal.discover_details._details", "services.portal.discover_details._search",
    "services.portal.personal_watched", "services.portal.personal_genres",
)


@pytest.fixture
async def alice(client, db_session, make_user):
    """A member with a favourite genre and a film watched, so that every home row has a reason to ask."""
    user = await make_user("alice", role="viewer")
    await db_session.execute(update(UserProfile).values(favorite_genres=["18"], emby_user_id="EMBY-ALICE"))
    db_session.add_all([
        PlaybackSession(
            session_key="s1", user_id="EMBY-ALICE", user_name="alice", item_id="item-9",
            item_name="Test Movie 9", item_type="Movie", started_at=datetime.now(timezone.utc),
        ),
        EmbyTmdbIndex(emby_item_id="item-9", tmdb_id=9, media_type="movie", title="Test Movie 9"),
    ])
    await db_session.commit()
    sign_in(client, "alice")
    return user


@pytest.fixture
def held(client, monkeypatch):
    """For each TMDB call, whether a session of the request was holding a connection."""
    sessions, seen = [], []

    async def recorded_db():
        async with adult_marks_cache.AsyncSessionLocal() as session:
            sessions.append(session)
            yield session

    monkeypatch.setitem(main.app.dependency_overrides, get_db, recorded_db)
    answer = MagicMock(status_code=200)
    answer.json = MagicMock(return_value={
        **FILM, "results": [FILM], "total_pages": 1, "genres": [{"id": 18, "name": "Drama"}],
    })

    async def get(*_args, **_kwargs):
        seen.append(any(session.in_transaction() for session in sessions))
        return answer

    for module in CALLERS:
        monkeypatch.setattr(f"{module}.get_external_client", lambda: MagicMock(get=get))
        monkeypatch.setattr(f"{module}._get_tmdb_key", AsyncMock(return_value="k"))
    for module in ("discover_lists", "discover_categories", "discover_details._details",
                   "discover_details._search", "personal_watched"):
        monkeypatch.setattr(f"services.portal.{module}.resolve_runtimes", AsyncMock())
    return seen


@pytest.mark.parametrize("path", [
    "trending", "popular", "popular-tv", "top-rated", "top-rated-year", "upcoming", "oscars", "family",
    "provider/8", "category/movies", "browse-provider/8",
    "recommended-for-me", "recommendations-full", "recommended-full", "preferences-based", "because-you-watched",
    "search?q=test", "detail/movie/1", "videos/movie/1", "person/1", "collection/1", "tv/1/seasons", "tv/1/season/1",
])
async def test_tmdb_is_never_awaited_with_a_connection_in_hand(client, alice, held, path):
    answer = await client.get(f"/api/portal/catalog/{path}")

    assert answer.status_code == 200, answer.text
    assert held, "the page did not ask TMDB: the test proves nothing"
    assert not any(held)
