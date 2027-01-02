"""Scheduled task handlers — lazy imports to avoid cycles."""
import asyncio
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from constants.background_jobs import SCAN_FAILED
from core.async_utils import each_in_turn

from ._progress import update_progress

logger = logging.getLogger("mediakeeper.scheduler")


async def _handler_watchlist(db: AsyncSession) -> None:
    from services.watchlist_scanner import full_scan
    await full_scan(db, progress_cb=lambda c, t, label: update_progress("watchlist_scan", c, t, label))


async def _handler_duplicates(db: AsyncSession) -> dict:
    from services.emby import scan_duplicates
    from services.portal.staff_notifications import tell_new_duplicates
    found = await scan_duplicates(
        db, progress_cb=lambda c, t, _: update_progress("duplicates_scan", c, t),
    )
    return {"new": await tell_new_duplicates(db, found)}


async def _handler_duplicates_trash(db: AsyncSession) -> None:
    from services.duplicate_trash import empty_trash
    await empty_trash(db)


async def _handler_emby_refresh(db: AsyncSession) -> None:
    from services.emby import refresh_library
    await refresh_library(db)


async def _handler_emby_recent_scan(db: AsyncSession) -> dict:
    from services.portal.emby_index import sync_emby_tmdb_index
    # 50 newest items per type: absorbs a batch add between 5-min ticks.
    return await sync_emby_tmdb_index(db, recent_limit=50)


async def _handler_emby_full_scan(db: AsyncSession) -> dict:
    from services.portal.emby_index import sync_emby_tmdb_index
    return await sync_emby_tmdb_index(db)


async def _handler_log_cleanup(db: AsyncSession) -> None:
    from services.logs import fetch_and_store_emby_logs, rotate_logs_if_needed
    rotate_logs_if_needed()
    await fetch_and_store_emby_logs(db)


async def _handler_notifications(db: AsyncSession) -> None:
    from services.notification_engine import check_and_send_notifications
    await check_and_send_notifications()


async def _handler_backup(db: AsyncSession) -> None:
    from pydantic import ValidationError

    from services.backup import (
        COMPONENTS_ADAPTER,
        apply_configured_retention,
        create_backup,
        replace_incomplete_attempts,
    )
    from services.settings import get_setting

    components_raw = await get_setting(db, "backup.auto_components") or "{}"
    try:
        components = COMPONENTS_ADAPTER.validate_json(components_raw)
    except ValidationError as e:
        logger.warning("[backup] unreadable backup.auto_components setting, using the defaults: %s", e)
        components = {}
    result = await create_backup(
        db,
        components=components,
        label="auto",
        progress_cb=lambda c, t, _: update_progress("backup_auto", c, t),
    )
    await replace_incomplete_attempts(db, result)
    if not result.complete:
        # The task ends in error (and alerts) and the complete backups stay:
        # retention waits for a complete one.
        raise RuntimeError(
            f"{result.path.name} written without: {', '.join(result.failed)}; "
            "retention suspended until a complete backup"
        )
    if result.failed:  # only the optional log files are missing
        logger.warning("[backup] %s written without its log files", result.path.name)
    try:
        await apply_configured_retention(db, result.path)
    except Exception:
        # The backup is made: a task in error would make it again every half hour, and each
        # one would push a good backup out.
        logger.exception("[backup] retention pass failed after the scheduled backup")


async def _handler_healthcheck(db: AsyncSession) -> None:
    from services.healthcheck import run_healthcheck
    result = await run_healthcheck(
        db, progress_cb=lambda c, t, label: update_progress("healthcheck_scan", c, t, label),
    )
    if result.get("error") == SCAN_FAILED:
        # The task ends in error, and alerts.
        raise RuntimeError("the health scan did not finish, the former results stay")


async def _handler_subtitle_auto(db: AsyncSession) -> None:
    from services.subtitle_auto import check_and_download_new
    await check_and_download_new(db)


async def _handler_progress_notifications(db: AsyncSession) -> None:
    """Tell the members what their own progression owes them on a timer.

    What has no instant of its own to hang on: a boost whose window opens, a
    standing in the month's top three, the ranking of a month just closed, the year
    just ended.
    Hourly, so a boost that starts at noon is news at noon.
    """
    from services.portal.progress_notifications import (
        announce_month_recap,
        announce_started_boosts,
        announce_top3_entries,
        warn_streaks_about_to_break,
    )
    from services.portal.year_in_review import announce_year_in_review

    await each_in_turn(db, [
        ("boosts", announce_started_boosts),
        ("month", announce_month_recap),
        ("year", announce_year_in_review),
        ("podium", announce_top3_entries),
        ("streaks", warn_streaks_about_to_break),
    ])


async def _handler_library_notifications(db: AsyncSession) -> dict:
    """Tell the members about the titles that have just landed in the library, and the
    followers of a series about its new episodes.

    Reads the Emby <-> TMDB index the recent scan keeps up to date, and the list of
    episodes the hourly pass over the libraries does: it asks the media server nothing
    of its own.
    """
    from services.portal.follows import announce_new_episodes
    from services.portal.library_notifications import announce_library_arrivals
    return await each_in_turn(db, [("told", announce_library_arrivals), ("episodes", announce_new_episodes)])


async def _handler_portal_announcements(db: AsyncSession) -> dict:
    """Tell the members what is owed to them at a date rather than on an action."""
    from api.portal_changelog import PORTAL_VERSION
    from services.portal.account_notifications import warn_of_ending_access
    from services.portal.follows import announce_releases
    from services.portal.polls import announce_polls
    from services.portal.server_notifications import (
        announce_live_news,
        announce_new_version,
    )

    return await each_in_turn(db, [
        ("news", announce_live_news),
        ("version", lambda db: announce_new_version(db, PORTAL_VERSION)),
        ("endings", warn_of_ending_access),
        ("releases", announce_releases),
        ("polls", announce_polls),
    ])


async def _handler_poll_xp(db: AsyncSession) -> dict:
    """Pay the XP the polls that are over still owe, and forget who answered the anonymous ones."""
    from services.portal.polls import settle_polls
    return {"paid": await settle_polls(db)}


async def _handler_notification_summary(db: AsyncSession) -> dict:
    """Send the daily summaries whose hour has come, and the grouped messages a restart
    left waiting: those are otherwise sent by the process that holds them back."""
    from services.portal.notification_summary import send_due_summaries
    from services.portal.push import close_windows

    return await each_in_turn(db, [("summaries", send_due_summaries), ("groups", lambda _db: close_windows())])


async def _handler_event_room_opening(db: AsyncSession) -> dict:
    """Tell the guests of an event that its cinema room has just opened."""
    from services.portal.mk_events import announce_open_rooms
    return {"told": await announce_open_rooms(db)}


async def _handler_expire_users(db: AsyncSession) -> None:
    from services.portal.admin_users_expiration import expire_due_users
    await expire_due_users(db)


async def _handler_emby_accounts_check(db: AsyncSession) -> dict:
    """Sign out the members the media server no longer lets in, blocked or removed there."""
    from services.portal.emby_access_check import check_emby_accounts
    return await check_emby_accounts(db)


async def _handler_gdpr_purge(db: AsyncSession) -> None:
    """Hard-delete users whose GDPR grace period has lapsed.

    Early-returns when ``gdpr.enabled`` is false so the task is safe
    to leave on by default — flipping the toggle is the only way for
    rows to actually be removed.
    """
    from services.portal.gdpr import purge_pending_deletions
    await purge_pending_deletions(db)


async def _handler_quota_recompute(db: AsyncSession) -> None:
    """Engagement-based auto request-quota recompute.

    The once-a-day cadence lives in the scheduler's ``daily_cadence`` flag (see
    TASK_DEFINITIONS), so a manual "Run Now" bypasses it and recomputes
    immediately. The recompute is itself idempotent per day and a no-op when
    the feature is disabled or no user is in auto mode.
    """
    from services.portal.quota_auto import recompute_auto_quotas
    await recompute_auto_quotas(db)


async def _handler_clear_image_cache(_db: AsyncSession) -> dict:
    """Wipe the on-disk image proxy cache.

    OFF by default — the admin opts in explicitly via the scheduler
    UI (or clicks "Vider" on the cache row, which calls the same
    helper). Returns the count for the observability surface.
    """
    from services.portal.image_cache import clear_cache
    removed = await asyncio.to_thread(clear_cache)
    return {"removed": removed}


async def _handler_feedback_purge(db: AsyncSession) -> dict:
    """Hard-delete feedback reports rejected past the configured retention window.

    No-op when the rejected bin is empty, so it is safe to leave on by
    default — a report only lands here after an admin explicitly rejects it.
    The window is tunable via the feedback settings (default 30 days).
    """
    from services.feedback import get_feedback_config, purge_rejected_reports
    cfg = await get_feedback_config(db)
    removed = await purge_rejected_reports(db, older_than_days=cfg["reject_retention_days"])
    return {"removed": removed}


async def _handler_fulfill_requests(db: AsyncSession) -> dict:
    """Mark the open requests available once Emby holds what they asked for."""
    from services.portal.requests_fulfill import fulfill_open_requests
    return {"fulfilled": await fulfill_open_requests(db)}


async def _handler_cleanup_available_requests(db: AsyncSession) -> dict:
    """Archive ``available`` media requests older than the configured delay.

    Early-returns when ``requests.auto_cleanup_days`` is 0 (or unset) so
    the task is harmless to leave on by default — flipping the setting
    to a positive value is the only way for rows to actually be archived.
    """
    from services.portal import requests_cleanup
    days = await requests_cleanup.get_cleanup_days(db)
    if days <= 0:
        return {"archived": 0, "skipped": "disabled"}
    archived = await requests_cleanup.archive_old_available_requests(db, days=days)
    return {"archived": archived, "days": days}


