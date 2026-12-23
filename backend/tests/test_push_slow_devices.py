"""A member's device is any address they please, one that never answers included. It
costs that member a message, and nobody else a page, a sign-in or a notification."""
import asyncio

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import AsyncAdaptedQueuePool

from constants.notifications import NOTIF_MAINTENANCE_STARTED
from constants.push import (
    SENDS_AT_ONCE,
    SENDS_AT_ONCE_PER_ACCOUNT,
    SENT,
    TIMED_OUT,
    TIMEOUTS_BEFORE_ASIDE,
)
from models.portal.push_subscription import PushSubscription
from models.user import User
from services.portal.push import _dispatch
from tests._empty_schema import empty_schema
from tests._portal_profile_helpers import make_portal_user

NAMES = ["alice", "mallory", "bob", "carol", "dave"]
# Only a wait without end may reach it: on a busy machine, a mere turn in the queue takes seconds.
PATIENCE_S = 30


async def _keys(db):
    """Reads the database, as the real one does, and answers something."""
    await db.scalar(select(User.id).limit(1))
    return object()


async def _add(db, names: list[str], *, devices: int = 1) -> list[_dispatch._Queued]:
    """These members with their devices, and a message waiting for each."""
    queued = []
    for name in names:
        user, _ = await make_portal_user(db, username=name)
        db.add_all(
            PushSubscription(
                user_id=user.id, endpoint=f"https://push.example.invalid/{name}/{n}",
                p256dh="k", auth="a",
            )
            for n in range(devices)
        )
        queued.append(_dispatch._Queued(user.id, NOTIF_MAINTENANCE_STARTED, {}))
    await db.commit()
    return queued


class _Service:
    """The push services, all in one: mallory's never answers until told to."""

    def __init__(self):
        self.reached: list[str] = []
        self.asked: list[str] = []
        self.at_once = self.most_at_once = 0
        self.enough = asyncio.Event()
        self.moved = asyncio.Condition()

    async def until(self, true) -> None:
        async with asyncio.timeout(PATIENCE_S), self.moved:
            await self.moved.wait_for(true)

    async def _tell(self) -> None:
        async with self.moved:
            self.moved.notify_all()

    async def send(self, endpoint, **_kwargs) -> str:
        name = endpoint.split("/")[3]
        self.asked.append(name)
        self.at_once += 1
        self.most_at_once = max(self.most_at_once, self.at_once)
        await self._tell()
        try:
            if name == "mallory":
                await self.enough.wait()
                return TIMED_OUT
            await asyncio.sleep(0)
            self.reached.append(name)
            await self._tell()
            return SENT
        finally:
            self.at_once -= 1


@pytest.fixture
def service(monkeypatch) -> _Service:
    service = _Service()
    monkeypatch.setattr(_dispatch, "send_to_device", service.send)
    monkeypatch.setattr(_dispatch, "ready_keys", _keys)
    return service


@pytest.fixture
def on_test_db(db_session, monkeypatch):
    monkeypatch.setattr(
        _dispatch, "AsyncSessionLocal",
        sessionmaker(bind=db_session.bind, class_=AsyncSession, expire_on_commit=False),
    )


@pytest.mark.asyncio
async def test_everyone_else_hears_while_one_device_never_answers(db_session, service, on_test_db):
    queued = await _add(db_session, NAMES)

    delivery = asyncio.create_task(_dispatch._deliver(queued))
    await service.until(lambda: len(service.reached) == 4)
    assert not delivery.done()

    service.enough.set()
    await delivery
    assert set(service.reached) == set(NAMES) - {"mallory"}


@pytest.mark.asyncio
async def test_a_device_that_never_answers_stops_being_asked(db_session, service, on_test_db):
    queued = await _add(db_session, ["mallory", "alice"])
    service.enough.set()

    for _ in range(TIMEOUTS_BEFORE_ASIDE + 3):
        await _dispatch._deliver(queued)

    assert service.asked.count("mallory") == TIMEOUTS_BEFORE_ASIDE
    assert service.asked.count("alice") == TIMEOUTS_BEFORE_ASIDE + 3


@pytest.mark.asyncio
async def test_one_account_never_takes_more_than_its_places(small_site, service):
    _, Session = small_site
    async with Session() as db:
        queued = await _add(db, ["mallory"], devices=SENDS_AT_ONCE_PER_ACCOUNT)
        others = await _add(db, ["alice", "bob"])

    # Several messages at once, each to all of its devices.
    flood = [asyncio.create_task(_dispatch._deliver(queued)) for _ in range(6)]
    await service.until(lambda: service.at_once == SENDS_AT_ONCE_PER_ACCOUNT)
    await _dispatch._deliver(others)

    assert set(service.reached) == {"alice", "bob"}
    assert service.at_once == SENDS_AT_ONCE_PER_ACCOUNT
    service.enough.set()
    await asyncio.gather(*flood)


@pytest.mark.asyncio
async def test_an_announcement_to_everyone_stays_within_the_bound(db_session, service, on_test_db):
    queued = await _add(db_session, [f"member-{n}" for n in range(SENDS_AT_ONCE + 10)])

    await _dispatch._deliver(queued)

    assert len(service.reached) == SENDS_AT_ONCE + 10
    assert service.most_at_once <= SENDS_AT_ONCE


@pytest.fixture
async def small_site(workspace_tmp_path, monkeypatch):
    """A database of its own behind a pool of two connections, as production has fifteen."""
    path = workspace_tmp_path / "site.sqlite"
    path.write_bytes(empty_schema())
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{path.as_posix()}",
        poolclass=AsyncAdaptedQueuePool, pool_size=2, max_overflow=0, pool_timeout=PATIENCE_S,
    )
    Session = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(_dispatch, "AsyncSessionLocal", Session)
    yield engine, Session
    await engine.dispose()


@pytest.mark.asyncio
async def test_no_connection_waits_on_a_send(small_site, service):
    engine, Session = small_site
    async with Session() as db:
        queued = await _add(db, ["mallory"], devices=2)

    deliveries = [asyncio.create_task(_dispatch._deliver(queued)) for _ in range(2)]
    await service.until(lambda: service.at_once == 4)

    assert engine.pool.checkedout() == 0
    async with Session() as db:
        assert await db.scalar(select(User.username)) == "mallory"
    service.enough.set()
    await asyncio.gather(*deliveries)


@pytest.mark.asyncio
async def test_no_connection_waits_on_the_test_button(small_site, service, monkeypatch):
    from api.portal import push as route
    from core.rate_limit import limiter

    engine, Session = small_site
    monkeypatch.setattr(route.push, "send_to_device", service.send)
    monkeypatch.setattr(route.push, "ready_keys", _keys)
    monkeypatch.setattr(limiter, "enabled", False)
    async with Session() as db:
        await _add(db, ["mallory"])

    async with Session() as db:
        user = await db.scalar(select(User))
        press = asyncio.create_task(route.send_test_notification(
            request=None, up=(user, None), db=db, locale="fr",
        ))
        await service.until(lambda: service.at_once == 1)
        held = engine.pool.checkedout()
        service.enough.set()
        assert await press == {"reached": 0, "gone": 0}
    assert held == 0
