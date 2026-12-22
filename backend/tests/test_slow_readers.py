"""A browser reads a file or a stream at its own pace. However slow, it must hold no
database connection, nor the way to Emby that everything else needs."""
import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import AsyncAdaptedQueuePool

import main
from api.portal import trailers
from core import app_startup, http_client
from core.database import get_db
from core.security import create_access_token
from models.user import User
from tests._empty_schema import empty_schema
from tests._portal_profile_helpers import make_portal_user, portal_token

TRAILER = "/api/portal/trailers/emby/trailer123"
# Every module that answers with a file or a stream, and a route of it to read.
ROUTES = {
    "portal/trailers.py": TRAILER,
    "portal/profile_settings.py": "/api/portal/avatars/alice.png",
    "backup/_crud.py": "/api/backup/download/backup.zip",
    "logs.py": "/api/logs/download/app.log",
}
# Holds nothing: the whole text goes out as one part.
WHOLE_AT_ONCE = {"_portal_admin_users_helpers.py"}


class _SlowReader:
    """Takes the first part of an answer, then nothing more until it leaves. A server
    accepts one part whatever happens, and waits for room before the next."""

    def __init__(self, path: str, member: str = "alice") -> None:
        admin = create_access_token({"sub": "admin", "scope": "admin"})
        cookies = f"rq_token={portal_token(member)}; mk_token={admin}"
        self.scope = {
            "type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1", "method": "GET", "scheme": "http",
            "path": path, "raw_path": path.encode(), "root_path": "", "query_string": b"",
            "headers": [(b"host", b"test"), (b"cookie", cookies.encode())],
            "client": ("test", 1), "server": ("test", 80),
        }
        self.status = self.parts = 0
        self.waiting, self.leaving = asyncio.Event(), asyncio.Event()
        self.over = asyncio.create_task(main.app(self.scope, self._receive, self._send))
        self.over.add_done_callback(lambda _: self.waiting.set())

    async def _receive(self) -> dict:
        if not self.parts:
            self.parts = 1
            return {"type": "http.request", "body": b"", "more_body": False}
        await self.leaving.wait()
        return {"type": "http.disconnect"}

    async def _send(self, message: dict) -> None:
        if message["type"] == "http.response.start":
            self.status = message["status"]
            return
        self.parts += 1
        if self.parts > 2:
            self.waiting.set()
            await self.leaving.wait()

    async def read_a_little(self) -> int:
        async with asyncio.timeout(5):
            await self.waiting.wait()
        return self.status

    async def leave(self) -> None:
        self.leaving.set()
        async with asyncio.timeout(5):
            await self.over


@pytest.fixture
async def site(workspace_tmp_path, monkeypatch):
    """The application on a database behind a real pool, and files of a megabyte."""
    path = workspace_tmp_path / "site.sqlite"
    path.write_bytes(empty_schema())
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{path.as_posix()}",
        poolclass=AsyncAdaptedQueuePool, pool_size=5, max_overflow=10, pool_timeout=1,
    )
    session = async_sessionmaker(engine, expire_on_commit=False)
    async with session() as db:
        await make_portal_user(db, username="alice")
        await make_portal_user(db, username="bob")
        db.add(User(
            username="admin", hashed_password="unused", is_active=True, must_change_password=False,
        ))
        await db.commit()

    async def a_session():
        async with session() as db:
            yield db

    async def a_trailer():
        for _ in range(16):
            yield b"x" * 65536

    big = workspace_tmp_path / "big.bin"
    big.write_bytes(b"x" * 1024 * 1024)
    upstream = SimpleNamespace(
        status_code=200, headers={}, aiter_bytes=a_trailer, aclose=AsyncMock(),
    )
    emby = SimpleNamespace(build_request=lambda *_a, **_k: None, send=AsyncMock(return_value=upstream))
    monkeypatch.setitem(main.app.dependency_overrides, get_db, a_session)
    monkeypatch.setattr(app_startup, "_db_ready", True)
    monkeypatch.setattr(trailers, "get_media_stream_client", lambda: emby)
    monkeypatch.setattr(
        trailers, "stream_emby_trailer", AsyncMock(return_value={"url": "http://emby.test"}),
    )
    monkeypatch.setattr("api.portal.profile_settings.avatar_path_for", lambda _: big)
    monkeypatch.setattr("api.backup._crud.get_backup_path", lambda *_: big)
    monkeypatch.setattr("api.logs.get_log_filepath", lambda _: big)
    yield engine
    await engine.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ROUTES.values(), ids=ROUTES.keys())
async def test_a_slow_reader_holds_no_database_connection(site, path):
    reader = _SlowReader(path)
    status = await reader.read_a_little()
    held, done = site.pool.checkedout(), reader.over.done()
    await reader.leave()

    assert (status, done) == (200, False)
    assert held == 0


@pytest.mark.asyncio
async def test_one_member_reads_only_so_many_trailers_at_once(site):
    readers = [_SlowReader(TRAILER) for _ in range(trailers._MAX_TRAILERS_PER_MEMBER)]
    assert {await reader.read_a_little() for reader in readers} == {200}

    refused, other = _SlowReader(TRAILER), _SlowReader(TRAILER, "bob")
    assert await refused.read_a_little() == 429
    assert await other.read_a_little() == 200

    # The place of one that leaves serves again.
    await readers.pop().leave()
    again = _SlowReader(TRAILER)
    assert await again.read_a_little() == 200

    for reader in [*readers, refused, other, again]:
        await reader.leave()
    assert trailers._being_read.total() == 0


@pytest.mark.asyncio
async def test_trailers_leave_the_way_to_emby_to_everything_else():
    await http_client.init_clients()
    try:
        assert http_client.get_media_stream_client() is not http_client.get_internal_client()
    finally:
        await http_client.close_clients()


def test_every_file_or_stream_answered_is_read_above():
    """A new one holds its connection until it calls ``release_connection``."""
    api = Path(main.__file__).parent / "api"
    found = {
        path.relative_to(api).as_posix() for path in api.rglob("*.py")
        if any(f"{kind}(" in path.read_text(encoding="utf-8")
               for kind in ("FileResponse", "StreamingResponse"))
    }
    assert found == ROUTES.keys() | WHOLE_AT_ONCE
