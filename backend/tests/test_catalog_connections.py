"""No catalog page holds a database connection while it waits for TMDB, or for another
connection: a few visitors on the home would leave every other page without one."""
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import update

import main
from core.database import get_db
from models.playback_stats import PlaybackSession
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.profile import UserProfile
from services.portal import adult_marks_cache, tmdb_search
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
    """Whether a session of the request had a connection in hand at each call to TMDB, and
    each time the titles confirmed as adult had to be read, which takes another one."""
    sessions, at = [], SimpleNamespace(tmdb=[], reading=[])
    session_maker = adult_marks_cache.AsyncSessionLocal
    tmdb_search._cache.clear()  # a search made by another test would not ask TMDB

    def in_hand() -> bool:
        return any(session.in_transaction() for session in sessions)

    async def recorded_db():
        async with session_maker() as session:
            sessions.append(session)
            yield session

    def another_connection():
        at.reading.append(in_hand())
        return session_maker()

    monkeypatch.setitem(main.app.dependency_overrides, get_db, recorded_db)
    monkeypatch.setattr(adult_marks_cache, "AsyncSessionLocal", another_connection)
    answer = MagicMock(status_code=200)
    answer.json = MagicMock(return_value={
        **FILM, "results": [{**FILM, "media_type": "movie", "provider_id": 8}], "total_pages": 1, "genres": [{"id": 18, "name": "Drama"}],
    })

    async def get(*_args, **_kwargs):
        at.tmdb.append(in_hand())
        return answer

    async def resolve_runtimes(_items):
        at.tmdb.append(in_hand())  # it asks TMDB for the durations it does not know

    for module in CALLERS:
        monkeypatch.setattr(f"{module}.get_external_client", lambda: MagicMock(get=get))
        monkeypatch.setattr(f"{module}._get_tmdb_key", AsyncMock(return_value="k"))
    monkeypatch.setattr("services.portal.platforms.get_external_client", lambda: MagicMock(get=get))
    for module in ("discover_lists", "discover_categories", "discover_details._details",
                   "discover_details._search", "personal_watched"):
        monkeypatch.setattr(f"services.portal.{module}.resolve_runtimes", resolve_runtimes)
    return at


ROWS = [
    "trending", "popular", "popular-tv", "top-rated", "top-rated-year", "upcoming", "oscars", "family",
    "provider/8", "category/movies", "browse-platform/netflix",
    "recommended-for-me", "recommendations-full", "recommended-full", "preferences-based", "because-you-watched",
    "search?q=test", "search?q=test&available_only=true", "detail/movie/1", "person/1", "collection/1",
]


@pytest.mark.parametrize("path", [*ROWS, "platforms", "videos/movie/1", "tv/1/seasons", "tv/1/season/1"])
async def test_tmdb_is_never_awaited_with_a_connection_in_hand(client, alice, held, path):
    answer = await client.get(f"/api/portal/catalog/{path}")

    assert answer.status_code == 200, answer.text
    assert held.tmdb, "the page did not ask TMDB: the test proves nothing"
    assert not any(held.tmdb)


@pytest.mark.parametrize("path", ROWS)
async def test_another_connection_is_never_awaited_with_one_in_hand(client, alice, held, path):
    """The lists are in memory, the confirmed titles no longer: a read that failed."""
    await client.get(f"/api/portal/catalog/{path}")
    del held.reading[:]
    adult_marks_cache.forget_confirmed_marks()

    assert (await client.get(f"/api/portal/catalog/{path}")).status_code == 200

    assert held.reading, "the page did not read the titles: the test proves nothing"
    assert not any(held.reading)


@pytest.mark.parametrize("titles_known", [True, False])
async def test_requesting_a_title_holds_no_connection_either(client, db_session, alice, held, titles_known):
    if titles_known:
        await adult_marks_cache.refresh_confirmed_marks(db_session)

    answer = await client.post(
        "/api/portal/requests", json={"tmdb_id": 1, "media_type": "movie", "title": "Test Movie"},
    )

    assert answer.status_code == 200, answer.text
    assert (held.reading, held.tmdb) == ([] if titles_known else [False], [False])
