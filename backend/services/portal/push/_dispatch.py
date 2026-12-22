"""Following a bell notification out to the devices of whoever it was written for.

One graft point, the bell itself: whatever writes a notification queues it here,
and nothing else in the project knows about sending. The send waits for the
transaction that wrote the row — a notification the database refuses must never
reach a phone — so it rides on the session's commit, then runs detached on a
session of its own, the request's session closing with its response.
"""
import asyncio
import logging
from dataclasses import dataclass

from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.push import GONE, PUSH_ENABLED_SETTING, SENT
from core.async_utils import safe_create_task
from core.database import AsyncSessionLocal
from models.portal.profile import UserProfile
from services.portal.admin_settings import get_portal_flag
from services.portal.push._keys import VapidKeys, read_keys
from services.portal.push._messages import is_pushed, payload_for, seconds_left
from services.portal.push._send import send_to_device
from services.portal.push._store import (
    devices_of,
    drop_gone_device,
    stamp_failed,
    stamp_reached,
)
from services.settings import get_portal_default_language

logger = logging.getLogger("mediakeeper.portal.push")

# Where a session keeps what it owes the devices until it commits.
_PENDING_KEY = "portal_push_pending"


@dataclass(frozen=True)
class _Queued:
    """One bell notification waiting for its transaction to land."""

    user_id: int
    kind: str
    payload: dict


def queue_for_devices(db: AsyncSession, user_id: int, kind: str, payload: dict) -> None:
    """Send this notification to the account's devices once ``db`` commits.

    Does nothing for a type no device is told about.
    """
    if not is_pushed(kind):
        return
    pending: list[_Queued] | None = db.info.get(_PENDING_KEY)
    if pending is None:
        pending = []
        db.info[_PENDING_KEY] = pending
        # Attached once per session, and the handlers empty the list in place:
        # a second queue on the same session must not pile a second handler.
        event.listen(db.sync_session, "after_commit", _on_commit)
        event.listen(db.sync_session, "after_rollback", _on_rollback)
    pending.append(_Queued(user_id=user_id, kind=kind, payload=payload))


def _take(session) -> list[_Queued]:
    """Empty the session's queue, in place, and hand over what it held."""
    pending: list[_Queued] = session.info.get(_PENDING_KEY) or []
    taken = list(pending)
    pending.clear()
    return taken


def _on_commit(session) -> None:
    queued = _take(session)
    if queued:
        safe_create_task(_deliver(queued), name="portal.push.deliver", logger=logger)


def _on_rollback(session) -> None:
    # The bell row went away with the transaction: so does its notification.
    _take(session)


async def ready_keys(db: AsyncSession) -> VapidKeys | None:
    """This instance's keys, or ``None`` when it cannot or must not send.

    The one answer to "can a message leave this instance": the administrator's
    switch, a key pair, and a contact to sign with. Never generates a pair — an
    instance whose members never turned notifications on holds none, and a
    notification is no reason to create one.
    """
    if not await get_portal_flag(db, PUSH_ENABLED_SETTING):
        return None
    keys = await read_keys(db)
    if keys is None:
        return None
    if not keys.subject:
        logger.warning("[PUSH] No contact set and no portal origin: nothing sent")
        return None
    return keys


async def _deliver(queued: list[_Queued]) -> None:
    """Push every queued notification, on a session of this task's own.

    One reader whose send breaks — an unreadable instance key, a database that
    went away — must not take the rest of the batch with it: a public event
    writes one notification per member.
    """
    async with AsyncSessionLocal() as db:
        keys = await ready_keys(db)
        if keys is None:
            return
        for item in queued:
            try:
                await _deliver_one(db, item, keys)
            except Exception as exc:
                logger.error("[PUSH] Could not send a %s notification: %s", item.kind, exc)
                # Whatever it had written stays out of the next reader's commit.
                await db.rollback()


async def _language_of(db: AsyncSession, user_id: int) -> str:
    """The reader's own language, the instance default standing in for a blank."""
    chosen = (await db.execute(
        select(UserProfile.language).where(UserProfile.user_id == user_id)
    )).scalar_one_or_none()
    return chosen or await get_portal_default_language(db)


async def _deliver_one(db: AsyncSession, item: _Queued, keys: VapidKeys) -> None:
    """Push one notification to every device of its reader, then record what came
    of each: a device its service reported gone is forgotten, one that took the
    message has its date moved on, and a failure is kept for the admin screen."""
    devices = await devices_of(db, item.user_id)
    if not devices:
        return
    payload = payload_for(item.kind, await _language_of(db, item.user_id), item.payload)
    if payload is None:
        logger.warning("[PUSH] A %s notification carries too little to be sent", item.kind)
        return

    expires_in = seconds_left(item.kind, item.payload)
    if expires_in is not None and expires_in <= 0:
        return
    # Read the columns before any write below, and send side by side: one slow
    # push service must not hold the others behind its own timeout.
    boxes = [(d.endpoint, d.p256dh, d.auth) for d in devices]
    outcomes = await asyncio.gather(*(
        send_to_device(
            endpoint, p256dh=p256dh, auth=auth, payload=payload, keys=keys,
            expires_in=expires_in,
        )
        for endpoint, p256dh, auth in boxes
    ))

    reached: list[str] = []
    failed: list[str] = []
    for (endpoint, _p256dh, _auth), outcome in zip(boxes, outcomes, strict=True):
        if outcome == SENT:
            reached.append(endpoint)
        elif outcome == GONE:
            await drop_gone_device(db, endpoint=endpoint)
        else:
            failed.append(endpoint)
    await stamp_reached(db, reached)
    await stamp_failed(db, failed)
    await db.commit()
