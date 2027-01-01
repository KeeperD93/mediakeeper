"""ffmpeg and ffprobe may read a film for minutes: no database connection waits for them."""
import pytest
from _remux_fakes import remux_bench, shown
from sqlalchemy import text

from api.subtitles import _discovery
from tests._connection_pool import pooled_site


@pytest.fixture
async def pool(client, monkeypatch, workspace_tmp_path):
    async with pooled_site(client, monkeypatch, workspace_tmp_path) as (pool, session):
        monkeypatch.setattr(_discovery, "AsyncSessionLocal", session)
        yield pool


@pytest.fixture
def bench(monkeypatch, tmp_path, pool):
    """Its media server is found in the database, as the real one."""
    bench = remux_bench(monkeypatch, tmp_path)
    bench.held = []

    async def config(db):
        await db.execute(text("SELECT 1"))
        return "http://emby.test", "token"

    monkeypatch.setattr("services.emby._get_emby_config", config)
    bench.state.also_probed = lambda *_: bench.held.append(pool.checkedout())
    bench.state.during_ffmpeg = lambda: bench.held.append(pool.checkedout())
    return bench


async def test_reading_the_tracks_holds_no_connection(client, bench):
    response = await client.get("/api/subtitles/existing/item-1")

    assert response.json()["analysis_source"] == "ffprobe"
    assert bench.held == [0]


async def test_removing_tracks_holds_no_connection(client, bench):
    response = await client.post("/api/subtitles/batch-remove-streams", json={"operations": [
        {"item_id": "item-1", "file_size": bench.size, "streams": shown(1)},
    ]})

    [result] = response.json()["results"]
    assert result["success"] is True
    assert bench.held == [0, 0, 0]  # ffprobe, ffmpeg, ffprobe
