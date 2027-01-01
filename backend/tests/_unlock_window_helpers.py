"""Trophies won, and what the "Trophy unlocked!" window still owes for them."""
from datetime import UTC, datetime

from sqlalchemy import select

from models.portal.achievement import UserAchievement

UNLOCKS = "/api/portal/achievements/unlocks"
SHOWN = "/api/portal/achievements/unlocks/shown"
COUNT = "/api/portal/notifications/count"


async def owe(db, user_id: int, *trophies: str, notified: bool = False) -> None:
    """These trophies are won, and the next check finds them untold unless ``notified``."""
    held = {
        row.achievement_id: row
        for row in await db.scalars(select(UserAchievement).where(UserAchievement.user_id == user_id))
    }
    for trophy in trophies:
        row = held.get(trophy) or UserAchievement(user_id=user_id, achievement_id=trophy)
        row.progress, row.unlocked, row.unlocked_at, row.notified = 1, True, datetime(2026, 1, 1, tzinfo=UTC), notified
        db.add(row)
    await db.commit()


async def due(db, user_id: int) -> set[str]:
    rows = await db.scalars(select(UserAchievement.achievement_id).where(
        UserAchievement.user_id == user_id, UserAchievement.window_due.is_(True),
    ))
    return set(rows)


async def waiting(client) -> list[dict]:
    """What the window of the signed-in member would show."""
    answer = await client.get(UNLOCKS)
    assert answer.status_code == 200, answer.text
    return answer.json()["items"]
