"""What TMDB says of a film that left the libraries is written for good: the hourly pass lets it speak
only once the media server has told that film from one it recreated under another id."""
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from models.playback_stats import PlaybackSession
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.removed_title import RemovedTitle
from services.stats_aggregator import _waits
from tests._answering_services import services, shelf  # noqa: F401 -- fixture
from tests.test_library_pass_steps import _hours, told  # noqa: F401 -- fixture

# TMDB rounds it to 122 minutes, and knows one of the two genres.
LENGTH = (121 * 60 + 37) * 10_000_000


async def _recreated_film(db, services) -> None:  # noqa: F811
    """Played there once, and imported once without its length or its genres."""
    titled = {"tmdb_id": 12345, "media_type": "movie", "title": "Test Movie", "production_year": 2001, "genre_ids": [18], "runtime_minutes": 122}
    play = {
        "item_name": "Test Movie", "item_id": "old", "item_type": "Movie", "user_id": "u1", "user_name": "Alice",
        "started_at": datetime(2026, 1, 1, tzinfo=UTC), "is_active": False, "watched_seconds": 3000,
    }
    db.add_all([
        RemovedTitle(emby_item_id="old", **titled), EmbyTmdbIndex(emby_item_id="new", **titled),
        PlaybackSession(session_key="played", duration_ticks=LENGTH, genres="Drama,Mystery", **play),
        PlaybackSession(session_key="js_imported", duration_ticks=0, **play),
    ])
    await db.commit()
    services.gives["/Library/VirtualFolders"] = []
    services.gives["/Items"] = shelf([{"Id": "new", "Type": "Movie", "Name": "Test Movie", "RunTimeTicks": LENGTH, "Genres": ["Drama", "Mystery"]}])


@pytest.mark.parametrize("lost", ["the list of ids", "the search of the title"])
async def test_tmdb_waits_for_the_film_the_relink_could_not_ask_about(db_session, services, told, monkeypatch, lost):  # noqa: F811
    monkeypatch.setattr(_waits, "_until", {})
    await _recreated_film(db_session, services)
    answers = services.gives["/Items"]
    question = "SearchTerm" if lost == "the search of the title" else "Ids"
    services.gives["/Items"] = lambda request: 500 if question in request.url.params else answers(request)
    await _hours(db_session, 1)

    services.gives["/Items"] = answers
    monkeypatch.setattr(_waits, "_until", {})  # a day later
    await _hours(db_session, 1)

    db_session.expire_all()
    imported = (await db_session.scalars(select(PlaybackSession).where(PlaybackSession.session_key == "js_imported"))).one()
    assert (imported.item_id, imported.runtime_ticks, imported.genres) == ("new", LENGTH, "Drama,Mystery")
