"""When a player's lists opened to the others and filled up, played back from their log."""
from collections import defaultdict
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.datetimes import to_utc
from models.portal.social import (
    PRIVACY_COLLABORATIVE,
    PRIVACY_PUBLIC_READONLY,
    UserList,
    UserListHistory,
    UserListItem,
)

from ._progress import Moments

SHARED = (PRIVACY_PUBLIC_READONLY, PRIVACY_COLLABORATIVE)


@dataclass
class _List:
    is_shared: bool = False
    is_deleted: bool = False
    items: int = 0

    def goes_through(self, action: str, extra: dict | None) -> None:
        extra = extra or {}
        match action:
            case "created":
                self.is_shared = extra.get("privacy") in SHARED
            case "updated" if "privacy" in extra:
                self.is_shared = extra["privacy"]["to"] in SHARED
            case "deleted" | "admin_undeleted":
                self.is_deleted = action == "deleted"
            case "added":
                self.items += 1
            case "removed":
                self.items -= 1


def _shared(lists: dict[int, _List]) -> int:
    return sum(one.is_shared and not one.is_deleted for one in lists.values())


def _fullest(lists: dict[int, _List]) -> int:
    return max((one.items for one in lists.values() if not one.is_deleted), default=0)


async def list_moments(db: AsyncSession, user_id: int) -> tuple[Moments, Moments]:
    """When the number of shared lists, then the items of the fullest one, first reached each value
    up to today's. A log that does not lead to what is there now dates nothing: a list can be older
    than its log, and a copy comes with items the log does not name."""
    items = select(func.count()).where(UserListItem.list_id == UserList.id).scalar_subquery()
    today = {
        list_id: _List(privacy in SHARED, is_deleted, size)
        for list_id, privacy, is_deleted, size in (await db.execute(
            select(UserList.id, UserList.privacy, UserList.is_deleted, items).where(UserList.user_id == user_id)
        )).all()
    }
    log = (await db.execute(
        select(UserListHistory.list_id, UserListHistory.action, UserListHistory.extra, UserListHistory.created_at)
        .join(UserList, UserList.id == UserListHistory.list_id)
        .where(UserList.user_id == user_id)
        .order_by(UserListHistory.created_at, UserListHistory.id)
    )).all()
    lists: dict[int, _List] = defaultdict(_List)
    shared, fullest = [], []
    for list_id, action, extra, moment in log:
        lists[list_id].goes_through(action, extra)
        # Several steps at once when a list comes back with all it holds.
        shared += [to_utc(moment)] * (_shared(lists) - len(shared))
        fullest += [to_utc(moment)] * (_fullest(lists) - len(fullest))
    if any(lists[list_id] != one for list_id, one in today.items()):
        shared, fullest = [None] * len(shared), [None] * len(fullest)
    return _up_to(shared, _shared(today)), _up_to(fullest, _fullest(today))


def _up_to(moments: list, value: int) -> Moments:
    return (moments + [None] * value)[:value]
