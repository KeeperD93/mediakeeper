import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from constants.full_recalc import RECALCULATION_RUNNING
from core.instance_role import unattended_work
from models.portal.chat import ChatMessage
from services.heartbeat import BEAT_INTERVAL_SECONDS, Heartbeat
from services.library_access import read_library_access
from services.logs import fetch_and_store_emby_logs
from services.monitoring import (
    AlertType,
    alert_outage,
    alert_outages,
    outage_over,
    send_alert,
)
from services.portal.adult_in_lists import ask_about_listed_titles
from services.portal.emby_index import ask_about_all_watched
from services.portal.trophies_lacking import note_what_is_lacking
from services.scheduler import forget_interrupted_runs, init_scheduler
from services.stats import collect_active_sessions
from services.stats_aggregator import (
    give_lengths_of_gone_films,
    repair_episode_genres,
    repair_film_genres,
    repair_play_titles,
    settle_certain_languages,
)
from services.stats_aggregator.libraries import read_libraries
from services.stats_aggregator.recreated import repair_recreated_items
from services.stats_collector import (
    POLL_INTERVAL_SECONDS,
    WATCH_XP_CATCH_UP_SECONDS,
    catch_up_watch_xp,
)

logger = logging.getLogger("mediakeeper")

HEALTH_MONITOR_INTERVAL_SEC = 300
HEALTH_MONITOR_DB_TIMEOUT_SEC = 3.0
# Two consecutive failed pings (~10 minutes) before alerting, to ride
# out brief connectivity blips without spamming the webhook.
HEALTH_MONITOR_FAILURES_BEFORE_ALERT = 2
# Past it, a beat the database never answers would silence the next ones for good.
HEARTBEAT_TIMEOUT_SEC = 60
# A loop that ran this long was working: crashing now is another outage.
LOOP_WORKED_SEC = 1800
# What a step of the library pass answers when there is no media server to ask: not a failure.
NOTHING_TO_ASK = frozenset({"no_active_media_source", "missing_url_or_api_key"})
# The steps that write, for good, what TMDB says of the films that left the libraries.
OF_GONE_FILMS = frozenset({"give_lengths_of_gone_films", "repair_film_genres"})


async def purge_chat_messages(db: AsyncSession) -> int | None:
    """Delete chat messages past the admin-configured retention window.

    Returns the number of rows removed, or ``None`` when retention is set
    to 0 (purge disabled — the full history is kept). The caller commits,
    mirroring ``notifications.delete_old``."""
    from services.portal.admin_settings import get_portal_int

    days = await get_portal_int(db, "chat.retention_days")
    if days <= 0:
        return None
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    result = await db.execute(
        delete(ChatMessage).where(ChatMessage.created_at < cutoff)
    )
    return result.rowcount


class BackgroundTaskManager:
    """Orchestrate background loops in a dedicated process."""

    def __init__(self, engine: AsyncEngine):
        self._engine = engine
        self._tasks: list[asyncio.Task] = []
        self._started = False

    async def _supervised(self, name: str, coro_fn, restart_delay: float = 5.0):
        while True:
            started = time.monotonic()
            try:
                await coro_fn()
            except asyncio.CancelledError:
                logger.info("Task %s cancelled (shutdown)", name)
                raise
            except Exception as e:
                logger.exception(
                    "Task %s crashed: %s — restarting in %ss",
                    name, e, restart_delay,
                )
                if time.monotonic() - started >= LOOP_WORKED_SEC:
                    outage_over(AlertType.BACKGROUND_LOOP_CRASHED, name)
                # The class only: a message can hold a path or a query, and stays in the log.
                await alert_outage(
                    AlertType.BACKGROUND_LOOP_CRASHED, name, {"loop": name, "error": type(e).__name__},
                )
                await asyncio.sleep(restart_delay)

    async def _run_scheduler(self):
        scheduler = init_scheduler(self._engine)
        await scheduler.run()

    async def _periodic_heartbeat(self):
        heartbeat = Heartbeat()
        while True:
            try:
                async with asyncio.timeout(HEARTBEAT_TIMEOUT_SEC), AsyncSession(
                    self._engine, expire_on_commit=False,
                ) as session:
                    await heartbeat.beat(session)
            except Exception as e:
                logger.error("[HEARTBEAT] error: %r", e)
            await asyncio.sleep(BEAT_INTERVAL_SECONDS)

    async def _periodic_stats_collection(self):
        await asyncio.sleep(10)
        next_catch_up = 0.0  # at start, then every WATCH_XP_CATCH_UP_SECONDS
        while True:
            try:
                async with AsyncSession(self._engine, expire_on_commit=False) as session:
                    await collect_active_sessions(session)
            except Exception as e:
                logger.error("Error collecting stats: %s", e)
            if time.monotonic() >= next_catch_up:
                next_catch_up = time.monotonic() + WATCH_XP_CATCH_UP_SECONDS
                try:
                    async with AsyncSession(self._engine, expire_on_commit=False) as session:
                        await catch_up_watch_xp(session)
                except Exception:
                    logger.exception("Error catching up watch XP")
            await asyncio.sleep(POLL_INTERVAL_SECONDS)

    async def _library_cache_pass(self):
        """Read who can open each library, before any new one is told of, and refresh the library cache.
        Then heal the history it lets us read:
        titles the server recreated, library names, the series and the length of
        titles, the genres of the episodes and the imported films stored without
        any, and the plays whose language is certain. What the libraries hold
        nothing of is noted for the trophies. Last, for it needs no library: which
        titles of the lists are adult.

        The relink runs first: once the rows point at ids the server still
        knows, the next ones can read those titles from it. When it fails, or for a
        title the server did not answer about, those of the films that left wait for
        the next pass: a recreated film would pass for one of them, and what they
        write stays. It waits itself for the end of a recalculation of the trophies:
        that is no failure, and ends none."""
        failed: dict[str, str] = {}
        relinked, unsure = False, ()

        async def relink(session: AsyncSession) -> dict:
            nonlocal relinked, unsure
            said = await repair_recreated_items(session, apply=True)
            if isinstance(said, dict):
                unsure = said.get("unanswered", ())
            relinked = not (isinstance(said, dict) and said.get("error"))
            return said

        for name, step in (
            ("read_library_access", read_library_access),
            ("read_libraries", read_libraries),
            ("note_what_is_lacking", note_what_is_lacking),
            ("repair_recreated_items", relink),
            ("repair_play_titles", repair_play_titles),
            ("give_lengths_of_gone_films", lambda session: give_lengths_of_gone_films(session, unsure=unsure)),
            ("repair_episode_genres", repair_episode_genres),
            ("repair_film_genres", lambda session: repair_film_genres(session, unsure=unsure)),
            ("settle_certain_languages", settle_certain_languages),
            ("ask_about_listed_titles", ask_about_listed_titles),
        ):
            if name in OF_GONE_FILMS and not relinked:
                continue
            error = await self._library_step(name, step)
            if error is None:
                outage_over(AlertType.BACKGROUND_LOOP_CRASHED, f"library_cache/{name}")
            elif error != RECALCULATION_RUNNING:
                failed[name] = error
        # A database or a media server that is away takes most steps with it: one alert.
        await alert_outages(
            AlertType.BACKGROUND_LOOP_CRASHED, [f"library_cache/{name}" for name in failed],
            {"loop": "library_cache", "step": ", ".join(failed), "error": ", ".join(dict.fromkeys(failed.values()))},
        )

    async def _library_step(self, name: str, step: Callable[[AsyncSession], Awaitable]) -> str | None:
        """One step in a session of its own: failing, it holds none of the next ones back
        and leaves them nothing half done. Returns what an alert can say of its failure, the
        type of the error or the code it gave up with, and ``RECALCULATION_RUNNING`` for one
        put off."""
        try:
            async with AsyncSession(self._engine, expire_on_commit=False) as session:
                said = await step(session)
        except Exception as e:
            logger.exception("Library pass: %s failed, the next steps go on", name)
            return type(e).__name__
        code = said.get("error") if isinstance(said, dict) else None
        if not code or code in NOTHING_TO_ASK:
            return None
        if code != RECALCULATION_RUNNING:
            logger.error("Library pass: %s gave up, the next steps go on: %s", name, code)
        return code

    async def _periodic_library_cache(self):
        await asyncio.sleep(20)
        while True:
            await self._library_cache_pass()
            await asyncio.sleep(3600)

    async def _periodic_watched_titles(self):
        """Apart from the scheduler, whose heavy tasks would wait for it to end."""
        await asyncio.sleep(40)
        while True:
            try:
                async with AsyncSession(self._engine, expire_on_commit=False) as session:
                    await ask_about_all_watched(session)
            except Exception as e:
                logger.error("Error asking TMDB about the watched titles: %s", e)
            await asyncio.sleep(3600)

    async def _periodic_ticket_auto_close(self):
        await asyncio.sleep(180)
        while True:
            try:
                from services.portal.tickets import auto_close_resolved_tickets

                async with AsyncSession(self._engine, expire_on_commit=False) as session:
                    closed = await auto_close_resolved_tickets(session)
                    if closed:
                        logger.info("[TICKET_AUTO_CLOSE] Closed %s stale ticket(s)", closed)
            except Exception as e:
                logger.error("[TICKET_AUTO_CLOSE] error: %s", e)
            await asyncio.sleep(21600)  # every 6 hours

    async def _periodic_health_monitor(self):
        """Watch the DB liveness and the connection-pool saturation.

        Runs independently of ``/api/health`` so it still reports during
        startup hiccups, and never relies on the DB to remember its
        debounce state (which lives in :mod:`services.monitoring`).
        """
        await asyncio.sleep(60)
        consecutive_failures = 0
        last_state_was_down = False
        pool_saturation_streak = 0

        while True:
            db_ok = False
            try:
                async with AsyncSession(self._engine, expire_on_commit=False) as session:
                    await asyncio.wait_for(
                        session.execute(text("SELECT 1")),
                        timeout=HEALTH_MONITOR_DB_TIMEOUT_SEC,
                    )
                db_ok = True
            except Exception as exc:
                consecutive_failures += 1
                logger.warning(
                    "[health_monitor] DB ping failed (%d consecutive): %s",
                    consecutive_failures,
                    exc,
                )

            if db_ok:
                if last_state_was_down:
                    await send_alert(AlertType.DB_RECOVERED, {"after_failures": consecutive_failures})
                    last_state_was_down = False
                consecutive_failures = 0
            elif consecutive_failures >= HEALTH_MONITOR_FAILURES_BEFORE_ALERT and not last_state_was_down:
                await send_alert(
                    AlertType.DB_UNAVAILABLE,
                    {"consecutive_failures": consecutive_failures},
                )
                last_state_was_down = True

            # Non-QueuePool engines (StaticPool for in-memory sqlite tests,
            # NullPool, …) expose no checkout metrics and cannot saturate the
            # way a QueuePool does — skip the probe instead of spinning on
            # AttributeError every tick.
            pool = self._engine.pool
            if hasattr(pool, "checkedout"):
                try:
                    checked_out = pool.checkedout()
                    size = pool.size()
                    overflow = pool.overflow()
                    capacity = size + max(overflow, 0)
                    if capacity > 0 and checked_out >= capacity - 1:
                        pool_saturation_streak += 1
                    else:
                        pool_saturation_streak = 0
                        outage_over(AlertType.POOL_SATURATED, "pool")
                    if pool_saturation_streak >= HEALTH_MONITOR_FAILURES_BEFORE_ALERT:
                        await alert_outage(
                            AlertType.POOL_SATURATED, "pool",
                            {"checked_out": checked_out, "capacity": capacity},
                        )
                except Exception as exc:
                    logger.debug("[health_monitor] pool inspection failed: %s", exc)

            await asyncio.sleep(HEALTH_MONITOR_INTERVAL_SEC)

    async def _periodic_chat_purge(self):
        await asyncio.sleep(120)
        while True:
            try:
                async with AsyncSession(self._engine, expire_on_commit=False) as session:
                    removed = await purge_chat_messages(session)
                    if removed is not None:
                        await session.commit()
                        logger.info("[CHAT_PURGE] Removed %d message(s) past retention", removed)
            except Exception as e:
                logger.error("[CHAT_PURGE] error: %s", e)
            await asyncio.sleep(86400)

    async def _periodic_notification_purge(self):
        await asyncio.sleep(150)
        while True:
            try:
                from services.portal import notifications as notifs

                async with AsyncSession(self._engine, expire_on_commit=False) as session:
                    removed = await notifs.delete_old(session)
                    await session.commit()
                    if removed:
                        logger.info(
                            "[NOTIF_PURGE] Removed %d notification(s) past retention", removed
                        )
            except Exception as e:
                logger.error("[NOTIF_PURGE] error: %s", e)
            try:
                from services.portal.full_recalc import drop_old_copies

                async with AsyncSession(self._engine, expire_on_commit=False) as session:
                    removed = await drop_old_copies(session)
                    await session.commit()
                    if removed:
                        logger.info("[FULL_RECALC] the last recalculation is too old to be undone: %d copies removed", removed)
            except Exception as e:
                logger.error("[FULL_RECALC] error removing the old copies: %s", e)
            await asyncio.sleep(86400)

    async def start(self):
        if self._started:
            return
        with unattended_work():
            await self._start_loops()
        self._started = True

    async def _start_loops(self):
        # Before Emby is asked anything: the days just spent down are paused without waiting for it.
        self._tasks = [asyncio.create_task(self._supervised("heartbeat", self._periodic_heartbeat))]

        try:
            async with AsyncSession(self._engine, expire_on_commit=False) as session:
                await forget_interrupted_runs(session)
        except Exception as e:
            logger.error("Error clearing the interrupted task runs: %s", e)

        try:
            async with AsyncSession(self._engine, expire_on_commit=False) as session:
                await fetch_and_store_emby_logs(session)
        except Exception as e:
            logger.error("Error during initial Emby log collection: %s", e)

        self._tasks += [
            asyncio.create_task(self._supervised("scheduler", self._run_scheduler)),
            asyncio.create_task(self._supervised("stats_collection", self._periodic_stats_collection)),
            asyncio.create_task(self._supervised("library_cache", self._periodic_library_cache)),
            asyncio.create_task(self._supervised("watched_titles", self._periodic_watched_titles)),
            asyncio.create_task(self._supervised("ticket_auto_close", self._periodic_ticket_auto_close)),
            asyncio.create_task(self._supervised("chat_purge", self._periodic_chat_purge)),
            asyncio.create_task(self._supervised("notification_purge", self._periodic_notification_purge)),
            asyncio.create_task(self._supervised("health_monitor", self._periodic_health_monitor)),
        ]

    async def stop(self):
        if not self._tasks:
            self._started = False
            return

        for task in self._tasks:
            task.cancel()

        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()
        self._started = False
