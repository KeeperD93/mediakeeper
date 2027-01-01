"""The application behind a real pool of connections: what each request holds can be counted."""
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import AsyncAdaptedQueuePool

import main
from core.database import get_db
from models.user import User
from tests._empty_schema import empty_schema
from tests._session_tokens import session_token


@asynccontextmanager
async def pooled_site(client, monkeypatch, folder: Path) -> AsyncIterator[tuple[AsyncAdaptedQueuePool, async_sessionmaker[AsyncSession]]]:
    """An administrator is signed in. Gives the pool, and what opens a session on it."""
    path = folder / "site.sqlite"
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
    client.cookies.set("mk_token", session_token("admin", "admin"))
    yield engine.pool, session
    await engine.dispose()
