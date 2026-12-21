"""The scheduler holds a reference to every run it launches.

``asyncio`` keeps only a weak reference to a task, so a run referenced by
nothing can be collected while it is still going: a scheduled task, or a
"Run now" click, would then stop halfway without a trace. Both launch sites
go through ``_launch``, which holds the task until it completes.
"""
import asyncio

import pytest

from services.scheduler._scheduler import Scheduler

# No handler is registered for this key, so the run returns at once.
UNKNOWN_KEY = "task-with-no-definition"


@pytest.mark.asyncio
async def test_a_launched_run_is_held_until_it_ends():
    sched = Scheduler(engine=None)

    sched._launch(UNKNOWN_KEY)

    assert len(sched._launched) == 1, "the run must be referenced while it lives"
    task = next(iter(sched._launched))
    await task
    await asyncio.sleep(0)  # done callbacks run on the next pass of the loop
    assert sched._launched == set(), "the reference must be released at the end"


@pytest.mark.asyncio
async def test_several_runs_are_held_side_by_side():
    sched = Scheduler(engine=None)

    sched._launch(UNKNOWN_KEY)
    sched._launch("another-key-with-no-definition")

    assert len(sched._launched) == 2
    for task in list(sched._launched):
        await task
    await asyncio.sleep(0)
    assert sched._launched == set()
