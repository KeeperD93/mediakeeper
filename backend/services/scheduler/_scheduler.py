"""Scheduler class: main loop + integration (init / getter)."""
import asyncio
import logging
from datetime import date, datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from constants.background_jobs import TASK_CUT_SHORT
from core.datetimes import assume_utc
from core.errors import CodedError
from core.instance_role import (
    TEST_ROLES,
    instance_role,
    is_production_instance,
    unattended_work,
)
from models.scheduler_task import SchedulerTask, TaskStatus
from services.media_server_status import EmbyUnavailable, need_media_server
from services.monitoring import AlertType, alert_outage, outage_over
from services.outage_watch import told_by_its_watch

from ._db import _ensure_tasks_exist, _load_tasks, _mark_done, _mark_running
from ._progress import progress_shown
from ._tasks import TASK_DEFINITIONS, held_back

logger = logging.getLogger("mediakeeper.scheduler")

# Past it a run is cut: one that never ends, as on a network share that froze, would hold the whole queue.
# The largest libraries take minutes.
_LIMIT_SEC = 6 * 3600
_LIMIT_OF_A_FREQUENT_TASK_SEC = 3600
# What an alert is about when the database refuses to note that a task starts, as on a full disk: it
# refuses it to them all, and one alert says so.
_START = "start"


def time_limit(defn: dict) -> float:
    is_frequent = defn.get("default_sec", _LIMIT_SEC) <= _LIMIT_OF_A_FREQUENT_TASK_SEC
    return _LIMIT_OF_A_FREQUENT_TASK_SEC if is_frequent else _LIMIT_SEC


class Scheduler:
    """
    Dynamic scheduler.
    - Reloads the DB config every 60s
    - Each task runs in its own independent asyncio loop
    - If the interval changes, the loop adapts on the next cycle
    """

    # Lightweight tasks excluded from the sequential queue: a movie night
    # reminder held behind a long scan would come after the start, and a member
    # blocked on Emby, or whose access is over, would keep their pages open until its end.
    _LIGHTWEIGHT_TASKS = {
        "notifications", "log_cleanup", "event_room_opening", "portal_announcements",
        "notification_summary", "emby_accounts_check", "expire_users", "poll_xp",
    }

    # Retry delays after a failed run: one step per consecutive failure,
    # holding on the last. Catches up a short outage without hammering.
    _RETRY_DELAYS_SEC = (300, 900, 1800)

    # A task that comes round more often is only told of when it fails: those of every
    # minute were three quarters of the log, put away before its week was over.
    _QUIET_UNDER_SEC = 300

    def __init__(self, engine: AsyncEngine):
        self._engine = engine
        self._config: dict[str, dict] = {}  # key → {enabled, interval_sec}
        self._timers: dict[str, float] = {}  # key → monotonic instant of the next run
        self._cadence_last_date: dict[str, date] = {}  # daily-cadence: last local date dispatched
        self._heavy_lock = asyncio.Lock()    # serializes heavy tasks
        self._running_tasks: set[str] = set()
        self._running_lock = asyncio.Lock()
        self._retry_step: dict[str, int] = {}  # key → consecutive failures
        self._launched: set[asyncio.Task] = set()
        self._unwritten: dict[str, str | None] = {}  # key → error of a run whose end is not in the database

    def is_task_running(self, key: str) -> bool:
        return key in self._running_tasks

    def _launch(self, key: str, *, confirmed: bool = False) -> None:
        """Start a run and hold its reference until it ends.

        A task referenced by nothing can be collected while it runs, so a
        scheduled run would vanish without a trace. ``confirmed`` when an
        administrator accepted what this run does outside the instance.
        """
        with unattended_work(not confirmed):
            task = asyncio.create_task(self._run_task(key))
        self._launched.add(task)
        task.add_done_callback(self._launched.discard)

    async def _run_task(self, key: str) -> None:
        """Run a handler and update status in the DB.
        Heavy tasks go through a lock so they run one at a time."""
        defn = TASK_DEFINITIONS.get(key)
        if not defn:
            return

        async with self._running_lock:
            if key in self._running_tasks:
                logger.info("[scheduler] Task already running, skipping: %s", key)
                return
            self._running_tasks.add(key)

        try:
            if key in self._LIGHTWEIGHT_TASKS:
                await self._exec_task(key, defn)
            else:
                async with self._heavy_lock:
                    await self._exec_task(key, defn)
        finally:
            async with self._running_lock:
                self._running_tasks.discard(key)

    async def _exec_task(self, key: str, defn: dict) -> None:
        """Actual execution of a task."""
        is_quiet = self._config.get(key, {}).get("interval_sec", 86400) < self._QUIET_UNDER_SEC
        routine = logging.DEBUG if is_quiet else logging.INFO
        logger.log(routine, "[scheduler] Starting task : %s", key)
        error, subject, limit = None, _START, asyncio.timeout(time_limit(defn))
        try:
            async with limit:
                async with AsyncSession(self._engine, expire_on_commit=False) as db:
                    await _mark_running(db, key)
                subject = key
                outage_over(AlertType.SCHEDULER_TASK_CRASHED, _START)
                async with AsyncSession(self._engine, expire_on_commit=False) as db, progress_shown(self._engine, key):
                    if defn.get("asks_emby"):
                        await need_media_server(db)
                    await defn["handler"](db)
        except Exception as e:
            # The admin screen and the alert name the code, or the exception class
            # only; its message (a path, a query) stays in the log.
            error = e.code if isinstance(e, CodedError) else type(e).__name__
            if limit.expired():
                error = TASK_CUT_SHORT
            # An expected outage needs no stack trace.
            logger.error("[scheduler] Task error %s: %s", key, e, exc_info=not isinstance(e, EmbyUnavailable))
            # Once per outage: the retries that fail add none, nor what fails for want of the database or of Emby.
            if not await told_by_its_watch(self._engine, asks_emby=defn.get("asks_emby", False)):
                what = "none can start, the database refuses to write" if subject == _START else key
                await alert_outage(AlertType.SCHEDULER_TASK_CRASHED, subject, {"task": what, "error": error})
        else:
            outage_over(AlertType.SCHEDULER_TASK_CRASHED, key)
        await self._write_end(key, error)
        if limit.expired():
            # Tried again soon, it would hold the queue again: the others get as long without it, at least.
            free_until = asyncio.get_running_loop().time() + time_limit(defn)
            self._timers[key] = max(self._timers.get(key, free_until), free_until)
        else:
            self._apply_run_outcome(key, error)
        logger.log(logging.INFO if error else routine, "[scheduler] Task %s done — %s", key, "ERROR" if error else "OK")

    async def _write_end(self, key: str, error: str | None) -> None:
        """Kept while the database is away: a row left "running" would refuse every launch by hand."""
        self._unwritten[key] = error
        try:
            async with AsyncSession(self._engine, expire_on_commit=False) as db:
                await _mark_done(db, key, error)
        except Exception as e:
            logger.error("[scheduler] End of %s not written yet: %s", key, e)
        else:
            del self._unwritten[key]

    async def _write_missing_ends(self) -> None:
        async with self._running_lock:  # none of them starts again meanwhile
            for key in self._unwritten.keys() - self._running_tasks:
                await self._write_end(key, self._unwritten[key])

    def _apply_run_outcome(self, key: str, error: str | None) -> None:
        """Re-arm the timer of a task that just ended, from its result.

        The dispatch loop arms a full interval before launching. A failure
        replaces it with a short retry delay; a success that ends a failure
        streak restores the interval. A success with no streak behind it
        leaves the timer alone, so a manual run never shifts a schedule.
        A held back task has no schedule: it never runs again on its own.
        """
        if held_back(key):
            return
        now = asyncio.get_event_loop().time()
        interval = self._config.get(key, {}).get("interval_sec", 86400)
        if error:
            step = min(self._retry_step.get(key, 0), len(self._RETRY_DELAYS_SEC) - 1)
            self._retry_step[key] = step + 1
            delay = min(self._RETRY_DELAYS_SEC[step], interval)
            self._timers[key] = now + delay
            # The day is not spent: a daily-cadence task that failed runs again today.
            self._cadence_last_date.pop(key, None)
            logger.info("[scheduler] %s failed, next attempt in %.0f min", key, delay / 60)
        elif self._retry_step.pop(key, 0):
            self._timers[key] = now + interval
            logger.info("[scheduler] %s recovered, next run in %.1fh", key, interval / 3600)

    async def _reload_config(self) -> None:
        """Reload configuration from the DB, without the tasks held back here:
        nothing but the configuration schedules a run."""
        try:
            async with AsyncSession(self._engine, expire_on_commit=False) as db:
                tasks = await _load_tasks(db)
            self._config = {key: cfg for key, cfg in tasks.items() if not held_back(key)}
            for key, cfg in tasks.items():
                if not cfg["enabled"]:  # its outage ends there: switched on again, it is told again
                    outage_over(AlertType.SCHEDULER_TASK_CRASHED, key)
        except Exception as e:
            logger.error("[scheduler] Error reloading config: %s", e)

    async def _init_timers(self) -> None:
        """Initialize timers based on last_run in DB."""
        immediate_tasks = {"notifications", "log_cleanup"}
        now = asyncio.get_event_loop().time()
        now_dt = datetime.now(timezone.utc)

        last_runs: dict[str, datetime | None] = {}
        last_statuses: dict[str, str | None] = {}
        async with AsyncSession(self._engine, expire_on_commit=False) as db:
            result = await db.execute(select(SchedulerTask))
            for row in result.scalars().all():
                last_run = assume_utc(row.last_run)
                if last_run and last_run > now_dt:
                    # The clock is late, or was ahead then: counted from now, and written for the next start too.
                    logger.warning("[scheduler] %s: last run told for later (%s), counted from now", row.key, last_run)
                    row.last_run = now_dt
                last_runs[row.key] = row.last_run
                last_statuses[row.key] = row.last_status
            await db.commit()

        for key, cfg in self._config.items():
            interval = cfg.get("interval_sec", 86400)
            if key in immediate_tasks:
                self._timers[key] = now
                continue
            last_run = last_runs.get(key)
            if not last_run:
                self._timers[key] = now + 60
                logger.info("[scheduler] %s: never executed, run in 60s", key)
                continue
            if last_statuses.get(key) == TaskStatus.ERROR.value:
                # last_run is stamped at launch, so a failed attempt would
                # otherwise count as a run and delay the retry a full interval.
                self._timers[key] = now + 60
                logger.info("[scheduler] %s: last attempt failed, retry in 60s", key)
                continue
            elapsed = (now_dt - assume_utc(last_run)).total_seconds()
            if elapsed >= interval:
                self._timers[key] = now + 60
                logger.info("[scheduler] %s : overdue by %.1fh, run in 60s", key, elapsed / 3600)
            else:
                remaining = interval - elapsed
                self._timers[key] = now + remaining
                logger.info("[scheduler] %s : next run in %.1fh", key, remaining / 3600)

    def _interval_due(self, key: str, now: float) -> bool:
        """The monotonic interval timer for ``key`` has elapsed."""
        return now >= self._timers.get(key, now)

    def _daily_cadence_ok(self, key: str, today: date) -> bool:
        """A task flagged ``daily_cadence`` dispatches at most once per local
        calendar day. Checked on the wall-clock date (not a fixed hour) so the
        monotonic interval drift can't make it skip a midnight window. Non-daily
        tasks always pass."""
        defn = TASK_DEFINITIONS.get(key)
        if not (defn and defn.get("daily_cadence")):
            return True
        return self._cadence_last_date.get(key) != today

    @staticmethod
    def _log_instance_role() -> None:
        """Say in the log which tasks this instance leaves to its administrators."""
        if is_production_instance():
            return
        role = instance_role()
        if role not in TEST_ROLES:
            logger.warning(
                "[scheduler] MK_INSTANCE_ROLE=%s is not a known role (production, %s): "
                "taken for a test instance", role, ", ".join(TEST_ROLES),
            )
        logger.info(
            "[scheduler] Test instance (%s): these tasks only run when an administrator "
            "launches them: %s", role, ", ".join(filter(held_back, TASK_DEFINITIONS)),
        )

    async def run(self) -> None:
        """Main scheduler loop."""
        self._log_instance_role()
        async with AsyncSession(self._engine, expire_on_commit=False) as db:
            await _ensure_tasks_exist(db)
        await self._reload_config()

        # Startup delay to let the app initialize
        await asyncio.sleep(30)
        await self._init_timers()

        TICK = 10       # check every 10s
        CONFIG_RELOAD = 60  # config reload every 60s
        last_reload = asyncio.get_event_loop().time()

        while True:
            await asyncio.sleep(TICK)
            now = asyncio.get_event_loop().time()

            if now - last_reload >= CONFIG_RELOAD:
                await self._reload_config()
                await self._write_missing_ends()
                last_reload = now

            # Inter-process "Run Now" trigger — the API stamps
            # ``force_run_requested_at`` and we pick it up here. Done
            # before the interval-based pass so a manual click never
            # waits behind a regular tick.
            await self._consume_force_run_requests()

            today = datetime.now().date()
            for key, cfg in self._config.items():
                if not cfg.get("enabled"):
                    continue
                if not self._interval_due(key, now):
                    continue
                # Re-arm the interval timer on every due tick, even when the
                # daily cadence blocks dispatch, so the next check is one
                # interval out.
                self._timers[key] = now + cfg.get("interval_sec", 86400)
                if not self._daily_cadence_ok(key, today):
                    continue
                if TASK_DEFINITIONS.get(key, {}).get("daily_cadence"):
                    self._cadence_last_date[key] = today
                # A manual force-run bypasses the daily cadence via
                # _consume_force_run_requests.
                self._launch(key)

    async def _consume_force_run_requests(self) -> None:
        """Poll ``force_run_requested_at`` and launch any flagged tasks.

        Reads the column in one shot, clears it in the same
        transaction, then schedules ``_run_task`` for each key
        outside the transaction so a long-running handler doesn't
        block the next tick. ``is_task_running`` guards against
        double-launches when the user double-clicks the button.
        """
        try:
            async with AsyncSession(
                self._engine, expire_on_commit=False
            ) as db:
                rows = (
                    await db.execute(
                        select(SchedulerTask).where(
                            SchedulerTask.force_run_requested_at.isnot(None)
                        )
                    )
                ).scalars().all()
                if not rows:
                    return
                keys = []
                for row in rows:
                    row.force_run_requested_at = None
                    keys.append(row.key)
                await db.commit()
        except Exception as e:  # noqa: BLE001 -- best-effort, log + skip
            logger.exception(
                "[scheduler] force-run poll failed: %s", e
            )
            return

        for key in keys:
            if key not in TASK_DEFINITIONS:
                logger.warning(
                    "[scheduler] force-run requested for unknown key: %s", key
                )
                continue
            if self.is_task_running(key):
                logger.info(
                    "[scheduler] force-run skipped (already running): %s", key
                )
                continue
            logger.info("[scheduler] force-run launching: %s", key)
            # The API only takes the click on a held back task once confirmed. A click
            # on another task accepted nothing: what it does outside stays blocked.
            self._launch(key, confirmed=held_back(key))


# Global instance — initialized in main.py
_scheduler_instance: Scheduler | None = None


def init_scheduler(engine: AsyncEngine) -> Scheduler:
    global _scheduler_instance
    _scheduler_instance = Scheduler(engine)
    return _scheduler_instance


def get_scheduler() -> Scheduler | None:
    return _scheduler_instance
