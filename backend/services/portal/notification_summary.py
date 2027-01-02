"""The one message a day a member may have picked in place of all the others: what the
portal's daily digest would tell them since the last one, and what waits on their bell."""
import logging
from collections import Counter
from datetime import UTC, datetime, tzinfo
from itertools import batched
from typing import Final

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.daily_digest import (
    FOR_YOU_REQUEST_APPROVED,
    FOR_YOU_REQUEST_AVAILABLE,
    FOR_YOU_TICKET_REPLY,
)
from constants.notification_timing import SUMMARIES_AT_ONCE
from constants.notifications import (
    CROSSING,
    FAMILY_ORDER,
    NOTIF_POLL_OPENED,
    NOTIF_POLL_REMINDER,
    NOTIF_PORTAL_VERSION,
    NOTIF_REQUEST_APPROVED,
    NOTIF_REQUEST_AVAILABLE,
    NOTIF_TICKET_REPLIED,
    POLL_LINES,
    SITUATIONS,
)
from core.datetimes import assume_utc
from core.instance_role import may_reach_outside
from models.portal.event import MKNotification
from models.portal.notification_settings import UserNotificationSettings
from models.portal.profile import UserProfile
from services.instance_time import get_instance_zone
from services.portal._summary_texts import (
    ENDING,
    NEWS,
    POLL,
    RELEASE,
    summary_text,
)
from services.portal.daily_digest import headlines
from services.portal.daily_digest_sources import new_news_count
from services.portal.notification_prefs import allows
from services.portal.notification_timing import due_for_summary, settle_summaries
from services.portal.push import push_to, ready_keys
from services.settings import get_portal_default_language

logger = logging.getLogger("mediakeeper.portal.notification_summary")

SUMMARY_PAGE: Final[str] = "/portal?open=digest"

# What a member turned off does not come back through the summary.
_CHOICE_BEHIND: Final[dict[str, str]] = {
    FOR_YOU_REQUEST_AVAILABLE: NOTIF_REQUEST_AVAILABLE,
    FOR_YOU_REQUEST_APPROVED: NOTIF_REQUEST_APPROVED,
    FOR_YOU_TICKET_REPLY: NOTIF_TICKET_REPLIED,
}


async def _unread(
    db: AsyncSession, user_id: int, since: datetime, choices: dict | None,
) -> tuple[dict[str, int], set[str]]:
    """How many lines wait on the bell, by family as the settings list them, and the kinds
    of those written since ``since``. Less those their reader turned off meanwhile."""
    rows = (await db.execute(
        select(
            MKNotification.type, func.count(MKNotification.id), func.max(MKNotification.created_at),
        )
        .where(MKNotification.user_id == user_id, MKNotification.read.is_(False))
        .group_by(MKNotification.type)
    )).all()
    # A kind the settings do not list has no family to go by: the bell alone tells it.
    rows = [
        row for row in rows if (situation := SITUATIONS.get(row.type))
        and (situation.mandatory or allows(row.type, choices))
    ]
    counted: Counter[str] = Counter()
    for kind, count, _ in rows:
        counted[SITUATIONS[kind].family] += count
    fresh = {kind for kind, _, last in rows if assume_utc(last) >= since}
    return {family: counted[family] for family in FAMILY_ORDER if family in counted}, fresh


async def _write(
    db: AsyncSession, user_id: int, *, now: datetime, zone: tzinfo, since: datetime,
) -> dict[str, str] | None:
    """This member's summary, or ``None`` when nothing is new: no line of the bell came
    since the last one, still unread and not told on the phone at once."""
    choices = await db.scalar(
        select(UserNotificationSettings.situations).where(UserNotificationSettings.user_id == user_id)
    )
    unread, fresh = await _unread(db, user_id, since, choices)
    if not fresh - CROSSING:
        return None
    profile = await db.scalar(select(UserProfile).where(UserProfile.user_id == user_id))
    told = await headlines(
        db, profile, now=now, zone=zone, since=since, for_you_limit=None,
    )
    counts = Counter(
        item["kind"] for item in told["for_you"] if allows(_CHOICE_BEHIND[item["kind"]], choices)
    )
    counts[NEWS] = await new_news_count(db, user_id)
    # Read or not: the bell keeps a line for each poll left to answer, and for no other. Told again
    # every day, it is a reminder: whoever turned them off only hears of the new ones.
    to_answer = select(func.count(MKNotification.id)).where(
        MKNotification.user_id == user_id, MKNotification.type.in_(POLL_LINES),
    )
    if not allows(NOTIF_POLL_REMINDER, choices):
        to_answer = to_answer.where(
            MKNotification.type == NOTIF_POLL_OPENED, MKNotification.created_at >= since,
        )
    counts[POLL] = await db.scalar(to_answer) or 0
    # From the bell, not from the digest, which repeats it until its page is opened.
    counts[RELEASE] = int(NOTIF_PORTAL_VERSION in fresh)
    if told["expiry"]:
        counts[ENDING] = max(told["expiry"]["days_left"], 1)
    title, body = summary_text(
        profile.language or await get_portal_default_language(db), counts, unread,
    )
    return {"title": title, "body": body, "url": SUMMARY_PAGE}


async def send_due_summaries(db: AsyncSession) -> int:
    """Send theirs to the members whose hour has come: once a day at most, and nothing to
    whom nothing happened. A test instance writes none on its own."""
    if not may_reach_outside():
        return 0
    now = datetime.now(UTC)
    zone = await get_instance_zone(db)
    due = await due_for_summary(db, now, zone)
    if not due or await ready_keys(db) is None:
        return 0
    sent = 0
    for members in batched(due.items(), SUMMARIES_AT_ONCE, strict=False):
        written: dict[int, dict[str, str] | None] = {}
        for user_id, since in members:
            try:
                written[user_id] = await _write(db, user_id, now=now, zone=zone, since=since)
            except Exception as exc:
                # One member's trouble must not cost the others their summary. Settled all
                # the same, theirs is not tried again every minute of the day.
                logger.error("[SUMMARY] None for user %s: %s", user_id, exc)
                await db.rollback()
                written[user_id] = None
        # This commits: no connection waits here while they are sent.
        taken = await settle_summaries(db, written, now, zone)
        messages = {
            user_id: message for user_id, message in written.items()
            if message and user_id in taken
        }
        await push_to(messages)
        sent += len(messages)
    return sent
