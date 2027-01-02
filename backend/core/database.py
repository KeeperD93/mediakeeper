import os
from pathlib import Path
from urllib.parse import urlparse, quote
from sqlalchemy import text
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

# Connection URL construction.
# Priority:
#   1. DATABASE_URL defined (3 containers OR single entrypoint)
#   2. Single-container fallback: read /data/.pg_password

_raw = os.getenv("DATABASE_URL", "")

if not _raw:
    _pg_pwd_file = Path("/data/.pg_password")
    if _pg_pwd_file.exists():
        _pg_pwd = _pg_pwd_file.read_text().strip()
        _raw = f"postgresql://mediakeeper:{_pg_pwd}@127.0.0.1:5432/mediakeeper_db"
    else:
        raise RuntimeError(
            "DATABASE_URL is not set and /data/.pg_password was not found. "
            "Check your Docker configuration."
        )

# What a query holds stays out of the errors it raises.
_engine_kwargs = {"echo": False, "hide_parameters": True}
_db_ssl_enabled = os.getenv("DATABASE_SSL", "false").lower() in ("true", "1", "yes", "on")

if _raw.startswith("sqlite+aiosqlite://"):
    DATABASE_URL = _raw
elif _raw.startswith("sqlite://"):
    DATABASE_URL = _raw.replace("sqlite://", "sqlite+aiosqlite://", 1)
    _engine_kwargs["connect_args"] = {"check_same_thread": False}
else:
    _parsed = urlparse(_raw)
    _user = _parsed.username or ""
    _pwd  = _parsed.password or ""
    _host = _parsed.hostname or "127.0.0.1"
    _port = _parsed.port or 5432
    _db   = (_parsed.path or "/mediakeeper_db").lstrip("/")
    DATABASE_URL = f"postgresql+asyncpg://{quote(_user, safe='')}:{quote(_pwd, safe='')}@{_host}:{_port}/{_db}"
    _engine_kwargs.update({
        "pool_size": 5,
        "max_overflow": 10,
        "pool_pre_ping": True,
        "connect_args": {"ssl": _db_ssl_enabled},
    })

engine = create_async_engine(DATABASE_URL, **_engine_kwargs)
# For a connection held as long as something lasts: one of its own, taken from no page.
engine_apart = create_async_engine(
    DATABASE_URL, poolclass=NullPool, isolation_level="AUTOCOMMIT", hide_parameters=True,
    connect_args=_engine_kwargs.get("connect_args", {}),
)

AsyncSessionLocal = async_sessionmaker(
    engine,
    expire_on_commit=False,
)


async def get_db():
    """FastAPI dependency: provides a DB session."""
    async with AsyncSessionLocal() as session:
        yield session


async def release_connection(db: AsyncSession) -> None:
    """Give the session's connection back before waiting on something slow: the pool has
    fifteen, and a few requests holding theirs would leave every other page without one.

    - Before a call to another service.
    - Before answering with a file or a stream: the session of ``get_db`` stays open
      until the last byte is sent, at the pace of whoever reads.

    The session takes another at its next query. For reads only: this commits. A rollback
    would expire the objects already loaded, a close would detach them."""
    await db.commit()


def insert_into(db: AsyncSession, table) -> postgresql.Insert | sqlite.Insert:
    """An INSERT that can tell what to do ON CONFLICT: each database has its own."""
    return (postgresql if db.get_bind().dialect.name == "postgresql" else sqlite).insert(table)


async def lock_until_commit(db: AsyncSession, kind: int, key: int = 0) -> None:
    """Wait for whoever holds this lock, then hold it until the transaction ends: what is
    read next cannot change before this session has acted on it. ``kind`` comes from
    ``constants/db_locks.py``. PostgreSQL only: the SQLite of the tests has one writer."""
    if db.get_bind().dialect.name != "postgresql":
        return
    await db.execute(text("SELECT pg_advisory_xact_lock(:kind, :key)"), {"kind": kind, "key": key})
