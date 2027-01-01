"""The hourly pass over the libraries, when the list of them does not come: the page keeps what it showed."""
import pytest
from sqlalchemy import update

from models.playback_stats import LibraryCache
from models.settings import Setting
from services.stats_aggregator.libraries import refresh_library_cache
from tests._answering_services import (  # noqa: F401 -- fixture
    each_failure,
    services,
)
from tests._library_inventory_helpers import START

FOLDERS = "/Library/VirtualFolders"


@pytest.fixture
async def known(db_session):
    """Films, read an hour ago."""
    db_session.add(LibraryCache(
        lib_id="films", name="Films", collection_type="movies", count_movies=12, total_items=12, size_bytes=1000, updated_at=START,
    ))
    await db_session.commit()


async def _shown(client) -> list[tuple[str, dict, int]]:
    answer = await client.get("/api/stats/libraries")
    assert answer.status_code == 200
    return [(one["name"], one["counts"], one["size_bytes"]) for one in answer.json()]


@each_failure
async def test_a_list_that_does_not_come_takes_no_library_away(services, authed_client, db_session, known, failure):
    services.gives[FOLDERS] = failure
    await refresh_library_cache(db_session)
    assert await _shown(authed_client) == [("Films", {"Movie": 12}, 1000)]


@pytest.mark.parametrize("missing", ["emby.enabled", "emby.url", "emby.api_key"])
async def test_without_a_media_server_nobody_is_asked(services, authed_client, db_session, known, missing):
    await db_session.execute(update(Setting).where(Setting.key == missing).values(value=""))
    await db_session.commit()
    await refresh_library_cache(db_session)
    assert services.asked == []
    assert await _shown(authed_client) == [("Films", {"Movie": 12}, 1000)]
