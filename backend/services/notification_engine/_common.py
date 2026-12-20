"""Shared helpers: Emby dates, Do Not Disturb hours, event-to-template mapping."""
from datetime import datetime, time as dtime

from sqlalchemy.ext.asyncio import AsyncSession

from core.datetimes import to_utc
from services.instance_time import get_instance_zone, zone_is_chosen

# Event -> template key mapping (used by send_system_notification)
EVENT_TO_TPL = {
    "offline":             "server_offline",
    "duplicate":           "duplicate_found",
    "new_request":         "request_new",
    "request_approved":    "request_approved",
    "request_available":   "request_available",
    "partially_available": "request_partial",
    "request_rejected":    "request_rejected",
    "new_issue":           "issue_new",
    "issue_comment":       "issue_comment",
    "issue_resolved":      "issue_resolved",
    "emby_alerts":         "emby_alert",
}


def _parse_date(s: str) -> datetime | None:
    """Read an Emby ISO date as a UTC datetime, whatever shape it arrives in.

    ``fromisoformat`` reads ``Z`` and microseconds on its own, and ``to_utc`` moves an
    offset onto UTC instead of dropping it: a date announced as ``+02:00`` used to keep
    its numbers and lose its two hours, which the notification then told the reader.
    """
    if not s:
        return None
    try:
        return to_utc(datetime.fromisoformat(s))
    except (TypeError, ValueError):
        # Anything the media server sends that is not a date it can be read from: the
        # caller skips the item rather than stopping on it, as before.
        return None


async def _is_dnd(db: AsyncSession, rules: dict) -> bool:
    """Return True inside the Do Not Disturb hours, read in the time zone of the instance."""
    if not rules.get("dnd_enabled"):
        return False
    zone = await get_instance_zone(db)
    # Until a zone is chosen the hours keep following the clock of the container.
    now_local = datetime.now(zone if zone_is_chosen(zone) else None).time().replace(second=0, microsecond=0)
    try:
        dnd_start = dtime.fromisoformat(rules.get("dnd_start", "23:00"))
        dnd_end   = dtime.fromisoformat(rules.get("dnd_end",   "07:00"))
        if dnd_start <= dnd_end:
            return dnd_start <= now_local <= dnd_end
        return now_local >= dnd_start or now_local <= dnd_end  # chevauchement minuit
    except Exception:
        return False
