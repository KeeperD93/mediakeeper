"""Letting the notices a sign-in sends on its own run against the test database."""
import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import sessionmaker

from api.auth import _portal
from core import async_utils
from models.portal.event import MKNotification
from services.portal import account_notifications


def let_them_run(db_session, monkeypatch) -> None:
    """Undo what ``conftest`` silences, on sessions of the test's own engine."""
    monkeypatch.setattr(
        account_notifications, "AsyncSessionLocal",
        sessionmaker(bind=db_session.bind, class_=AsyncSession, expire_on_commit=False),
    )
    for name in ("announce_sign_in", "announce_refused_tries"):
        monkeypatch.setattr(_portal, name, getattr(account_notifications, name))


async def settle() -> None:
    """Wait for whatever was left running behind an answer."""
    await asyncio.gather(*async_utils._running, return_exceptions=True)


async def told(db_session, kind: str) -> list[MKNotification]:
    return list((await db_session.scalars(
        select(MKNotification).where(MKNotification.type == kind).order_by(MKNotification.id)
    )).all())
