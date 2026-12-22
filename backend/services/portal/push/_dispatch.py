"""Following a bell notification out to the devices of whoever it was written for.

One graft point, the bell itself: whatever writes a notification queues it here,
and nothing else in the project knows about sending. The send waits for the
transaction that wrote the row — a notification the database refuses must never
reach a phone — so it rides on the session's commit, then runs detached: read
what to send on a session of its own, close it, send, and open another to write
down what came of it. No database connection waits on a push service, of which
there are as many as the members care to name.
"""
import asyncio
import logging
from dataclasses import dataclass, replace

from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from constants.notifications import TICKET_NEWS_WINDOW_SECONDS
from constants.push import PUSH_ENABLED_SETTING
from core.async_utils import safe_create_task
from core.database import AsyncSessionLocal
from core.instance_role import may_reach_outside
from models.portal.event import MKNotification
from models.portal.profile import UserProfile
from services.portal.admin_settings import get_portal_flag
from services.portal.notification_prefs import readers_of
from services.portal.push._destinations import HELD_BACK
from services.portal.push._keys import VapidKeys, read_keys
from services.portal.push._lanes import place_for
from services.portal.push._messages import is_pushed, payload_for, seconds_left
from services.portal.push._secret_titles import secret_titles
from services.portal.push._send import send_to_device
from services.portal.push._store import ready_devices, record_outcomes
from services.portal.push._wordings import WITHOUT_TITLE
from services.settings import get_portal_default_language

logger = logging.getLogger("mediakeeper.portal.push")

# Where a session keeps what it owes the devices until it commits.
_PENDING_KEY = "portal_push_pending"


@dataclass(frozen=True)
class _Queued:
    """One bell notification waiting for its transaction to land.

    ``row_id`` is its line on the bell. ``depth`` counts the savepoints it was
    written under: undoing one of them undoes the row, hence the message.
    """

    user_id: int
    kind: str
    payload: dict
    row_id: int | None = None
    depth: int = 0


def queue_for_devices(db: AsyncSession, line: MKNotification) -> None:
    """Send this line of the bell to its reader's devices once ``db`` commits.

    Does nothing for a type no device is told about, nor for what a test instance
    writes on its own: the devices it holds were copied from the real one.
    """
    if not is_pushed(line.type) or not may_reach_outside():
        return
    pending: list[_Queued] | None = db.info.get(_PENDING_KEY)
    if pending is None:
        pending = []
        db.info[_PENDING_KEY] = pending
        # Attached once per session, and the handlers empty the list in place:
        # a second queue on the same session must not pile a second handler.
        event.listen(db.sync_session, "after_commit", _on_commit)
        event.listen(db.sync_session, "after_rollback", _on_rollback)
    pending.append(_Queued(
        line.user_id, line.type, line.payload, line.id, depth=_savepoints(db.sync_session),
    ))


def _savepoints(session: Session) -> int:
    """How many savepoints the session stands in, the one ending included."""
    count, transaction = 0, session.get_nested_transaction()
    while transaction is not None:
        count += transaction.nested
        transaction = transaction.parent
    return count


def _on_commit(session: Session) -> None:
    """Send what waits, once the whole transaction landed.

    The signal also fires for a savepoint that is released: what was written
    under it now hangs on the transaction around it.
    """
    pending: list[_Queued] = session.info[_PENDING_KEY]
    depth = _savepoints(session)
    if depth:
        pending[:] = [replace(q, depth=min(q.depth, depth - 1)) for q in pending]
        return
    at_once = [q for q in pending if q.kind not in HELD_BACK]
    held = [q for q in pending if q.kind in HELD_BACK]
    pending.clear()
    if at_once:
        safe_create_task(_deliver(at_once), name="portal.push.deliver", logger=logger)
    if held:
        safe_create_task(_deliver_later(held), name="portal.push.deliver_later", logger=logger)


def _on_rollback(session: Session) -> None:
    """Drop the notifications whose bell row just went away: all of them, or those
    of the one savepoint that was undone."""
    pending: list[_Queued] = session.info[_PENDING_KEY]
    depth = _savepoints(session)
    pending[:] = [q for q in pending if q.depth < depth]


async def ready_keys(db: AsyncSession) -> VapidKeys | None:
    """This instance's keys, or ``None`` when it cannot or must not send.

    The one answer to "can a message leave this instance": the administrator's
    switch, a key pair, and a contact to sign with. Never generates a pair: an
    instance no browser asked yet has no device to send to either.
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


@dataclass(frozen=True)
class _Letter:
    """One message to one device, everything it takes to send it read already."""

    queued: _Queued
    endpoint: str
    p256dh: str
    auth: str
    message: dict[str, str]


async def _deliver_later(queued: list[_Queued]) -> None:
    """Send what nothing took the place of meanwhile: the lines still on the bell, not
    read there since, and that their reader did not turn off either."""
    await asyncio.sleep(TICKET_NEWS_WINDOW_SECONDS)
    async with AsyncSessionLocal() as db:
        waiting = set(await db.scalars(
            select(MKNotification.id).where(
                MKNotification.id.in_([q.row_id for q in queued]),
                MKNotification.read.is_(False),
            )
        ))
        still = [
            q for q in queued
            if q.row_id in waiting and await readers_of(db, [q.user_id], q.kind)
        ]
    if still:
        await _deliver(still)


async def _deliver(queued: list[_Queued]) -> None:
    """Push every queued notification to every device of its reader."""
    async with AsyncSessionLocal() as db:
        keys = await ready_keys(db)
        letters = await _letters(db, queued) if keys else []
    if not letters:
        return

    outcomes = await asyncio.gather(*(_send(letter, keys) for letter in letters))
    came_of = [
        (letter.endpoint, outcome)
        for letter, outcome in zip(letters, outcomes, strict=True) if outcome
    ]
    async with AsyncSessionLocal() as db:
        await record_outcomes(db, came_of)
        await db.commit()


async def _letters(db: AsyncSession, queued: list[_Queued]) -> list[_Letter]:
    """What there is to send, read in one go however many readers there are."""
    readers = {item.user_id for item in queued}
    devices = await ready_devices(db, readers)
    if not devices:
        return []
    languages = await _languages_of(db, readers)
    queued = [item for item in queued if item.user_id in devices]
    secrets = await secret_titles(
        db, [item.payload if item.kind in WITHOUT_TITLE else {} for item in queued],
    )
    letters: list[_Letter] = []
    for item, secret in zip(queued, secrets, strict=True):
        message = payload_for(
            item.kind, languages[item.user_id], item.payload, secret_title=secret,
        )
        if message is None:
            logger.warning("[PUSH] A %s notification carries too little to be sent", item.kind)
            continue
        letters += [
            _Letter(item, d.endpoint, d.p256dh, d.auth, message) for d in devices[item.user_id]
        ]
    return letters


async def _languages_of(db: AsyncSession, user_ids: set[int]) -> dict[int, str]:
    """Each reader's own language, the instance default standing in for a blank."""
    default = await get_portal_default_language(db)
    chosen = (await db.execute(
        select(UserProfile.user_id, UserProfile.language).where(UserProfile.user_id.in_(user_ids))
    )).all()
    return dict.fromkeys(user_ids, default) | {
        user_id: language for user_id, language in chosen if language
    }


async def _send(letter: _Letter, keys: VapidKeys) -> str | None:
    """Send one letter when its turn comes. ``None`` when there is nothing to
    write down: it no longer meant anything by then, or the fault is ours, which
    must not take the other letters along."""
    item = letter.queued
    async with place_for(item.user_id):
        try:
            expires_in = seconds_left(item.kind, item.payload)
            if expires_in is not None and expires_in <= 0:
                return None
            return await send_to_device(
                letter.endpoint, p256dh=letter.p256dh, auth=letter.auth,
                payload=letter.message, keys=keys, expires_in=expires_in,
            )
        except Exception as exc:
            logger.error("[PUSH] Could not send a %s notification: %s", item.kind, exc)
            return None
