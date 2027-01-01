"""What the log keeps of the runs of the tasks: those of every minute would fill it on their own."""
import logging

import pytest

from services.scheduler._scheduler import Scheduler

KEY = "log_cleanup"


async def _logged(db, caplog, every: int, handler) -> list[str]:
    scheduler = Scheduler(db.bind)
    scheduler._config[KEY] = {"enabled": True, "interval_sec": every}
    with caplog.at_level(logging.INFO, logger="mediakeeper.scheduler"):
        await scheduler._exec_task(KEY, {"handler": handler})
    return [record.getMessage() for record in caplog.records if record.name == "mediakeeper.scheduler"]


@pytest.mark.parametrize(("every", "is_told"), [(3600, True), (300, True), (299, False), (60, False)])
async def test_a_run_that_goes_well_is_told_unless_it_comes_round_all_the_time(db_session, caplog, every, is_told):
    async def works(_db):
        return None

    told = [f"[scheduler] Starting task : {KEY}", f"[scheduler] Task {KEY} done — OK"]
    assert await _logged(db_session, caplog, every, works) == (told if is_told else [])


async def test_a_run_that_fails_is_told_however_often_it_comes_round(db_session, caplog):
    async def fails(_db):
        raise ValueError("of no use to the page")

    logged = await _logged(db_session, caplog, 60, fails)
    assert f"[scheduler] Task error {KEY}: of no use to the page" in logged
    assert f"[scheduler] Task {KEY} done — ERROR" in logged
