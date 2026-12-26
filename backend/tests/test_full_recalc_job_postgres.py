"""The thread that plans, behind the screen: told of as it goes, and stopped with the program."""
import asyncio
import time

import pytest

from services.portal.full_recalc import _job, _plan
from tests._full_recalc_apply_helpers import a_past_to_put_right
from tests._full_recalc_helpers import there_since
from tests._full_recalc_job_helpers import (  # noqa: F401 -- a fixture among them
    ROUTE,
    ask,
    backups,
    signed_in,
)
from tests._portal_profile_helpers import make_portal_user
from tests._postgres_database import needs_postgres

pytestmark = needs_postgres
MEMBERS = 12


@pytest.fixture
async def slow_plan(db_session, client, backups, monkeypatch) -> list[int]:  # noqa: F811
    """Twelve members, a quarter of a second each, whose turn is never given back: here it would stop everything."""
    await a_past_to_put_right(db_session)
    for n in range(MEMBERS - 2):
        await make_portal_user(db_session, username=f"member-{n}")
    await there_since(db_session)
    await signed_in(client, db_session)
    real, planned = _plan.plan_player, []

    async def slow(db, ctx, user_id):
        planned.append(user_id)
        time.sleep(0.25)  # noqa: ASYNC251 -- on purpose
        return await real(db, ctx, user_id)

    monkeypatch.setattr(_plan, "plan_player", slow)
    return planned


async def test_the_pages_are_answered_meanwhile_and_say_how_far_it_is(client, slow_plan):
    await ask(client, "simulate")
    seen, longest = [], 0.0
    async with asyncio.timeout(60):
        while not _job._job.is_over:
            begun = time.perf_counter()
            job = (await client.get(ROUTE)).json()["job"]
            longest = max(longest, time.perf_counter() - begun)
            seen.append((job["done"], job["total"]))
            await asyncio.sleep(0.05)
    assert longest < 0.25 * MEMBERS / 2
    assert seen == sorted(seen) and len({done for done, total in seen if total == MEMBERS}) > 3


async def test_a_program_that_stops_does_not_wait_for_the_end_of_the_plan(client, slow_plan):
    await ask(client, "simulate")
    async with asyncio.timeout(60):
        while len(slow_plan) < 2:
            await asyncio.sleep(0.01)
        task = next(one for one in asyncio.all_tasks() if one.get_name() == "portal.full_recalc.simulate")
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await asyncio.get_running_loop().shutdown_default_executor()
    assert len(slow_plan) <= 4
