"""ffmpeg and ffprobe may read a film for minutes: no database connection waits for them."""
import pytest
from _remux_fakes import remux_bench, shown
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import AsyncAdaptedQueuePool

import main
from api.subtitles import _discovery
from core.database import get_db
from core.security import create_access_token
from models.user import User
from tests._empty_schema import empty_schema


@pytest.fixture
async def pool(client, monkeypatch, workspace_tmp_path):
    """The application behind a real pool, an administrator signed in."""
    path = workspace_tmp_path / "site.sqlite"
    path.write_bytes(empty_schema())
    engine = create_async_engine(f"sqlite+aiosqlite:///{path.as_posix()}", poolclass=AsyncAdaptedQueuePool)
    session = async_sessionmaker(engine, expire_on_commit=False)
    async with session() as db:
        db.add(User(username="admin", hashed_password="unused", is_active=True, must_change_password=False))
        await db.commit()

    async def a_session():
        async with session() as db:
            yield db

    monkeypatch.setitem(main.app.dependency_overrides, get_db, a_session)
    monkeypatch.setattr(_discovery, "AsyncSessionLocal", session)
    client.cookies.set("mk_token", create_access_token({"sub": "admin", "scope": "admin"}))
    yield engine.pool
    await engine.dispose()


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
