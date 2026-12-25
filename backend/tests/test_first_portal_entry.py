"""The first page an administrator opens on the portal asks for several things at once: each creates their profile."""
import asyncio

import pytest
from sqlalchemy import Insert, func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from api.auth import ensure_portal_admin_profile
from models.portal.profile import UserProfile
from models.user import User
from tests._postgres_database import needs_postgres


@pytest.fixture
async def olivia(db_session) -> int:
    user = User(username="olivia", hashed_password="unused", is_active=True)
    db_session.add(user)
    await db_session.commit()
    return user.id


async def _profiles(db) -> list[tuple]:
    rows = await db.execute(select(UserProfile.user_id, UserProfile.role, UserProfile.source, UserProfile.display_name))
    return [tuple(row) for row in rows]


async def test_a_profile_made_meanwhile_is_taken_as_it_is(db_session, olivia, monkeypatch):
    """The other call made it between the reading and the writing."""
    async with async_sessionmaker(db_session.bind, expire_on_commit=False)() as db:
        user, execute = await db.get(User, olivia), db.execute
        other = UserProfile.__table__.insert().values(
            user_id=olivia, display_name="Olivia", role="admin", account_active=True, source="local",
        )

        async def after_the_other(statement, *args, **kwargs):
            if isinstance(statement, Insert):  # In this transaction: SQLite has a single writer.
                await execute(other)
            return await execute(statement, *args, **kwargs)

        monkeypatch.setattr(db, "execute", after_the_other)
        profile = await ensure_portal_admin_profile(user, db)

    assert (profile.user_id, profile.display_name) == (olivia, "Olivia")
    assert await _profiles(db_session) == [(olivia, "admin", "local", "Olivia")]


@needs_postgres
async def test_ten_calls_at_once_make_one_profile(db_session, olivia):
    maker = async_sessionmaker(db_session.bind, expire_on_commit=False)
    together = asyncio.Barrier(10)

    async def enters() -> int:
        async with maker() as db:
            user = await db.get(User, olivia)
            await together.wait()
            return (await ensure_portal_admin_profile(user, db)).id

    assert len(set(await asyncio.gather(*(enters() for _ in range(10))))) == 1
    assert await db_session.scalar(select(func.count(UserProfile.id))) == 1
