"""What the administrators are told: a request to settle, an account that just
closed, and what the scans of the library turn up.

A scan finds the same things every time it runs. Only what the one before did
not have is news, and several things new at once make one line that counts them.
"""
import json
import logging
from collections.abc import Iterable
from typing import Final

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import (
    DUPLICATES_KNOWN_SETTING,
    HEALTH_BASELINE_SETTING,
    NOTIF_ACCOUNT_EXPIRED,
    NOTIF_DUPLICATE_FOUND,
    NOTIF_HEALTH_PROBLEM,
    NOTIF_NEW_REQUEST,
)
from models.healthcheck import HealthCheckResult
from models.ignored_duplicate import IgnoredDoublon
from models.portal.profile import UserProfile
from models.portal.request import MediaRequest
from models.settings import Setting
from models.user import User
from services.portal import notifications as notifs
from services.portal.notification_audience import backoffice_admins, portal_admins
from services.settings import set_setting

logger = logging.getLogger("mediakeeper.portal.staff_notifications")

# The page lists remarks too (a large file, a low resolution): only what is
# wrong with a file is worth a notification.
PROBLEM_SEVERITIES: Final[frozenset[str]] = frozenset({"critical", "warning"})

# One thing wrong with one file: the media server's id, and what it is.
Problem = tuple[str, str]


async def tell_new_request(db: AsyncSession, request: MediaRequest) -> None:
    """A request waits for an answer; not from whoever made it, or made it for them."""
    involved = {request.user_id, request.requested_by_admin}
    await notifs.create_many(
        db,
        [admin for admin in await portal_admins(db) if admin not in involved],
        NOTIF_NEW_REQUEST,
        {
            "request_id": request.id,
            "tmdb_id": request.tmdb_id,
            "media_type": request.media_type,
            "title": request.title,
        },
    )


async def tell_account_expired(db: AsyncSession, profile: UserProfile, user: User) -> None:
    """A member just lost their access. They cannot read it: the administrator does."""
    await notifs.create_many(
        db,
        await backoffice_admins(db, but=user.id),
        NOTIF_ACCOUNT_EXPIRED,
        {"user_id": user.id, "name": profile.display_name or user.username},
    )


async def _held_setting(db: AsyncSession, key: str) -> str | None:
    """A setting, locked: a scan ending meanwhile in another process waits for this one."""
    return await db.scalar(select(Setting.value).where(Setting.key == key).with_for_update())


def _batch(titles: list[str]) -> dict:
    """One thing is named, several are counted."""
    return {"count": len(titles), "title": titles[0] if len(titles) == 1 else ""}


async def tell_new_duplicates(db: AsyncSession, duplicates: list[dict]) -> int:
    """Tell of the duplicates this scan holds and the previous one did not.

    A scan that finds none is left out: it answers the same when the media
    server is out of reach, and forgetting what is known would tell it all again.
    """
    if not duplicates:
        return 0
    held = await _held_setting(db, DUPLICATES_KNOWN_SETTING)
    groups = [entry["group"] for entry in duplicates]
    await set_setting(db, DUPLICATES_KNOWN_SETTING, json.dumps(groups), commit=False)

    titles: list[str] = []
    if held is not None:
        known = set(json.loads(held))
        ignored = set(await db.scalars(select(IgnoredDoublon.doublon_key)))
        titles = [
            entry["title"] for entry in duplicates
            if entry["group"] not in known
            # The key the duplicates page ignores an entry by.
            and f"{entry['id']}_{len(entry['sources'])}" not in ignored
        ]
    if titles:
        await notifs.create_many(
            db, await backoffice_admins(db), NOTIF_DUPLICATE_FOUND, _batch(titles),
        )
    await db.commit()
    return len(titles)


def _problems(item_id: str, issues: str) -> set[Problem]:
    return {
        (item_id, issue["type"]) for issue in json.loads(issues)
        if issue["severity"] in PROBLEM_SEVERITIES
    }


async def known_health_problems(db: AsyncSession) -> set[Problem] | None:
    """What the stored results already hold, or ``None`` when nothing can be
    compared with them: no scan yet, or one that missed part of the library.

    To be read before the results are replaced.
    """
    if await _held_setting(db, HEALTH_BASELINE_SETTING) != "true":
        return None
    rows = await db.execute(select(HealthCheckResult.item_id, HealthCheckResult.issues))
    return {problem for item_id, issues in rows for problem in _problems(item_id, issues)}


async def tell_new_health_problems(
    db: AsyncSession, results: Iterable[dict], known: set[Problem] | None, *, complete: bool,
) -> None:
    """Tell of the files with a problem the previous results did not hold.

    Writes on the caller's transaction, along with the results themselves.
    """
    await set_setting(
        db, HEALTH_BASELINE_SETTING, "true" if complete else "false", commit=False,
    )
    if known is None:
        return
    titles = [
        row["series_name"] or row["item_name"] for row in results
        if _problems(row["item_id"], row["issues"]) - known
    ]
    if titles:
        await notifs.create_many(
            db, await backoffice_admins(db), NOTIF_HEALTH_PROBLEM, _batch(titles),
        )
