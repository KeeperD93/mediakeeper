"""The work behind the screen, on the database of a test and until its end (fictitious data)."""
import asyncio

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from services.portal.full_recalc import _job, _simulate, plan_all
from tests._full_recalc_apply_helpers import planned_here, with_backups
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token
from tests._postgres_database import POSTGRES

ROUTE = "/api/portal/admin/debug/full-recalc"
_answered: list[asyncio.Event] = []


@pytest.fixture
def backups(db_session, monkeypatch) -> tuple[list[str], list[str]]:
    """Nothing runs yet, and what will is on the database of the test. SQLite has one connection for everybody: there,
    what is started waits for its answer to be sent, or each would end the transaction of the other."""
    planned_here(monkeypatch, db_session)
    _answered[:] = [asyncio.Event()]
    if not POSTGRES:
        real = _job._run

        async def once_answered(*args) -> None:
            await _answered[0].wait()
            await real(*args)

        monkeypatch.setattr(_job, "_run", once_answered)

        async def here(as_of, **options):
            return await plan_all(db_session, as_of, **options)

        monkeypatch.setattr(_simulate, "plan_apart", here)
        monkeypatch.setattr(_job, "AsyncSessionLocal", async_sessionmaker(db_session.bind, expire_on_commit=False))
    restarted(monkeypatch)
    return with_backups(monkeypatch)


def restarted(monkeypatch) -> None:
    """What the program knew is gone with it."""
    monkeypatch.setattr(_job, "_job", None)
    monkeypatch.setattr(_job, "_simulation", None)


async def signed_in(client, db, role: str = "admin") -> None:
    user, _ = await make_portal_user(db, username=f"the-{role}", role=role, emby_user_id=None)
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))


async def ask(client, work: str, *bodies: dict) -> list:
    """All at once, then lets it go on."""
    _answered[0].clear()
    answers = await asyncio.gather(*(client.post(f"{ROUTE}/{work}", json=body) for body in bodies or ({},)))
    _answered[0].set()
    return answers


async def is_over() -> None:
    async with asyncio.timeout(60):
        while _job._job and not _job._job.is_over:
            await asyncio.sleep(0.01)


async def simulated(client) -> dict:
    """What the screen has read of it."""
    (answer,) = await ask(client, "simulate")
    assert answer.status_code == 202, answer.text
    await is_over()
    return (await client.get(f"{ROUTE}/simulation")).json()


async def confirmed(client, simulation: dict, **more) -> dict:
    """The simulation applied, then what the page reads once it is over."""
    (answer,) = await ask(client, "apply", {"as_of": simulation["as_of"], "plan": simulation["plan"], **more})
    assert answer.status_code == 202, answer.text
    await is_over()
    return (await client.get(ROUTE)).json()


class Held:
    """What runs stops there until it is let go."""

    def __init__(self, monkeypatch, module, name: str) -> None:
        self.reached, self.goes_on, real = asyncio.Event(), asyncio.Event(), getattr(module, name)

        async def held(*args, **kwargs):
            self.reached.set()
            await self.goes_on.wait()
            return await real(*args, **kwargs)

        monkeypatch.setattr(module, name, held)
