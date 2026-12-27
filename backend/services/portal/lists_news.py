"""What the owner of a shared list is told of the titles others put in: one line of the bell,
brought up to date for as long as it is not read, and gone with the last of them."""
from __future__ import annotations

from typing import cast

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import NOTIF_LIST_TITLE_ADDED
from models.portal.event import MKNotification
from models.portal.social import UserList, UserListItem
from services.portal import notifications as notif_svc
from services.portal.adult_in_lists import shown_to

_NEWS = "titles in a shared list"


async def _others_put_in(db: AsyncSession, lst: UserList, first: int) -> int:
    """How many titles of the others its owner sees in the list, from the one numbered ``first`` on."""
    return await db.scalar(select(func.count(UserListItem.id)).where(
        UserListItem.list_id == lst.id,
        UserListItem.id >= first,
        UserListItem.added_by_user_id != lst.user_id,
        await shown_to(db, cast(int, lst.user_id)),
    )) or 0


async def recount(db: AsyncSession, lst: UserList) -> bool:
    """Bring the unread line about a list that is held up to date. False when there is none."""
    line = await db.scalar(select(MKNotification).where(
        MKNotification.user_id == lst.user_id,
        MKNotification.type == NOTIF_LIST_TITLE_ADDED,
        MKNotification.read.is_(False),
        MKNotification.payload["list_id"].as_integer() == lst.id,
    ).order_by(MKNotification.id.desc()).limit(1).with_for_update())
    if line is None:
        return False
    said = cast(dict, line.payload)
    if count := await _others_put_in(db, lst, said["first"]):
        # A new value: a JSON one changed in place would not be written.
        line.payload = said | {"title": lst.name, "count": count}
    else:
        await db.delete(line)
    return True


async def tell_owner(db: AsyncSession, lst: UserList, first: int) -> None:
    """Somebody else put titles in a list that is held, the one numbered ``first`` before the
    others. A phone rings for the first line only: what follows joins it until it is read."""
    async with notif_svc.best_effort(db, _NEWS):
        if not await recount(db, lst) and (count := await _others_put_in(db, lst, first)):
            await notif_svc.create(db, cast(int, lst.user_id), NOTIF_LIST_TITLE_ADDED, {
                "list_id": lst.id, "title": lst.name, "first": first, "count": count,
            })


async def titles_left(db: AsyncSession, lst: UserList) -> None:
    async with notif_svc.best_effort(db, _NEWS):
        await recount(db, lst)
