"""Following a bell notification out to the devices of whoever it was written for.

One graft point, the bell itself: whatever writes a notification queues it here,
and nothing else in the project knows about sending. The send waits for the
transaction that wrote the row — a notification the database refuses must never
reach a phone — so it rides on the session's commit, then runs detached: read
what to send on a session of its own, close it, send, and open another to write
down what came of it. No database connection waits on a push service, of which
there are as many as the members care to name.

What may leave then, and what waits to leave with others, is settled by :mod:`._rules`
and :mod:`._windows`.
"""
import asyncio
import logging
from dataclasses import dataclass, replace
from datetime import UTC, datetime

from sqlalchemy import ColumnElement, event, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from constants.notification_timing import DAILY_SUMMARY
from constants.notifications import (
    NOTIF_PASSWORD_CHANGED,
    TICKET_NEWS_WINDOW_SECONDS,
)
from core.async_utils import safe_create_task
from core.database import AsyncSessionLocal
from core.instance_role import may_reach_outside
from models.portal.event import MKNotification
from models.portal.push_subscription import PushSubscription
from models.portal.push_window import PushWindow
from services.portal.push._audience import Audience, audience_of
from services.portal.push._destinations import HELD_BACK
from services.portal.push._grouped import and_more, worth_sending
from services.portal.push._keys import VapidKeys, ready_keys
from services.portal.push._lanes import place_for
from services.portal.push._messages import is_pushed, payload_for, seconds_left
from services.portal.push._rules import Rule
from services.portal.push._secret_titles import secret_titles
from services.portal.push._send import send_to_device
from services.portal.push._store import ready_devices, record_outcomes
from services.portal.push._windows import Group, admit, left_behind, take
from services.portal.push._wordings import WITHOUT_TITLE

logger = logging.getLogger("mediakeeper.portal.push")

# Lines of the bell, by reader and kind besides their number: a database put back from a
# backup gives the same numbers again, to anybody.
type _Unread = dict[tuple[int, str, int], dict]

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


@dataclass(frozen=True)
class _Letter:
    """One message to one device, everything it takes to send it read already."""

    queued: _Queued
    endpoint: str
    p256dh: str
    auth: str
    message: dict[str, str]


async def _deliver_later(queued: list[_Queued]) -> None:
    """Send what nothing took the place of meanwhile: the lines still on the bell, and not
    read there since. Whether their reader turned them off is read as they leave."""
    await asyncio.sleep(TICKET_NEWS_WINDOW_SECONDS)
    async with AsyncSessionLocal() as db:
        unread = await _unread(db, [q.row_id for q in queued])
    if still := [q for q in queued if (q.user_id, q.kind, q.row_id) in unread]:
        await _deliver(still)


async def _unread(db: AsyncSession, row_ids: list[int]) -> _Unread:
    """Of these lines, those still on the bell and not read there, each with what it says."""
    rows = await db.execute(
        select(
            MKNotification.user_id, MKNotification.type, MKNotification.id, MKNotification.payload,
        ).where(MKNotification.id.in_(row_ids), MKNotification.read.is_(False))
    )
    return {(user_id, kind, row_id): payload or {} for user_id, kind, row_id, payload in rows.all()}


async def _deliver(queued: list[_Queued]) -> None:
    """Push the queued notifications whose turn it is to every device of their reader."""
    async with AsyncSessionLocal() as db:
        keys = await ready_keys(db)
        letters, to_close = await _letters(db, queued) if keys else ([], {})
        await db.commit()
    # One wait for all that end together, as those of an announcement do: one for each
    # member would take every connection of the instance at that moment.
    for closes_at, window_ids in to_close.items():
        safe_create_task(
            _close_later(closes_at, window_ids), name="portal.push.close_later", logger=logger,
        )
    await _post(letters, keys)


async def _close_later(closes_at: datetime, window_ids: list[int]) -> None:
    await asyncio.sleep((closes_at - datetime.now(UTC)).total_seconds())
    # Their end as well: closed by somebody else, one may be open again by now.
    await close_windows(PushWindow.id.in_(window_ids), PushWindow.closes_at == closes_at)


async def close_windows(*which: ColumnElement[bool]) -> int:
    """Send what waits in these windows, one message for each, and say how many had any.
    By default those a restart left behind: the others are awaited where they opened."""
    now = datetime.now(UTC)
    async with AsyncSessionLocal() as db:
        groups = await take(db, *(which or left_behind(now)))
        keys = await ready_keys(db) if groups else None
        letters = await _group_letters(db, groups, now) if keys else []
        await db.commit()
    await _post(letters, keys)
    return len(groups)


async def push_to(messages: dict[int, dict[str, str]]) -> None:
    """Send each of these members the message written for them, on every device. No rule
    is read here: whoever writes the message answers for its hour."""
    async with AsyncSessionLocal() as db:
        keys = await ready_keys(db) if messages else None
        devices = await ready_devices(db, messages) if keys else {}
    await _post([
        letter for user_id, boxes in devices.items()
        for letter in _addressed(_Queued(user_id, DAILY_SUMMARY, {}), messages[user_id], boxes)
    ], keys)


async def _post(letters: list[_Letter], keys: VapidKeys | None) -> None:
    """Send these letters, and write down what came of each."""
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


def _addressed(item: _Queued, message: dict[str, str], boxes: list[PushSubscription]) -> list[_Letter]:
    return [_Letter(item, d.endpoint, d.p256dh, d.auth, message) for d in boxes]


async def _written(db: AsyncSession, audience: Audience, items: list[_Queued]) -> list[_Letter]:
    """What each of these says, for every device of its reader. Whatever was locked is let
    go: checking a title may ask elsewhere, and gives the connection back meanwhile."""
    secrets = await secret_titles(
        db, [item.payload if item.kind in WITHOUT_TITLE else {} for item in items],
    )
    letters: list[_Letter] = []
    for item, secret in zip(items, secrets, strict=True):
        message = payload_for(
            item.kind, audience.languages[item.user_id], item.payload, secret_title=secret,
        )
        if message is None:
            logger.warning("[PUSH] A %s notification carries too little to be sent", item.kind)
            continue
        letters += _addressed(item, message, audience.devices[item.user_id])
    return letters


async def _letters(
    db: AsyncSession, queued: list[_Queued],
) -> tuple[list[_Letter], dict[datetime, list[int]]]:
    """What there is to send now, and the windows to come back to for the rest, by their end.

    A password changed signs every device out, and is the news its owner must hear if it was
    not them: it alone still reaches those."""
    now = datetime.now(UTC)
    audience = await audience_of(
        db, {item.user_id for item in queued}, signed_out=all(item.kind == NOTIF_PASSWORD_CHANGED for item in queued),
    )
    crossing: list[_Queued] = []
    grouped: list[_Queued] = []
    for item in queued:
        if item.user_id not in audience.devices:
            continue
        rule = audience.rule(item.user_id, item.kind, now)
        if rule is Rule.CROSSES:
            crossing.append(item)
        elif rule is Rule.GROUPED:
            grouped.append(item)
    leaving, to_close = await _admitted(db, grouped, now)
    return await _written(db, audience, crossing + leaving), to_close


async def _admitted(
    db: AsyncSession, grouped: list[_Queued], now: datetime,
) -> tuple[list[_Queued], dict[datetime, list[int]]]:
    """What the windows let leave now. All of it when they fail, an account deleted right
    then being enough: a few messages too many are better than none."""
    try:
        # Undone alone: a whole rollback would expire the devices already read.
        async with db.begin_nested():
            return await admit(db, grouped, now)
    except Exception as exc:
        logger.error("[PUSH] %d notification(s) sent without grouping: %s", len(grouped), exc)
        return grouped, {}


async def _group_letters(db: AsyncSession, groups: list[Group], now: datetime) -> list[_Letter]:
    """What these groups leave as, for the readers who may still be told: at the end of
    their window as much as now, which a restart may have put off."""
    audience = await audience_of(db, {group.user_id for group in groups})
    unread = await _unread(db, [row_id for group in groups for row_id in group.waiting])
    letters: list[_Letter] = []
    alone: list[_Queued] = []
    for group in groups:
        try:
            item, message = _left_of(group, audience, unread, now)
        except Exception as exc:
            # A damaged line costs its own group, emptied like the others, and no other.
            logger.error("[PUSH] A group of %s notifications was dropped: %r", group.kind, exc)
            continue
        if message:
            letters += _addressed(item, message, audience.devices[group.user_id])
        elif item:
            alone.append(item)
    return letters + await _written(db, audience, alone)


def _left_of(
    group: Group, audience: Audience, unread: _Unread, now: datetime,
) -> tuple[_Queued | None, dict[str, str] | None]:
    """The line this group goes by, and the message that counts them: no message for a line
    left alone, which says what it is, and no line when there is nobody or nothing to tell."""
    if group.user_id not in audience.devices or any(
        audience.rule(group.user_id, group.kind, at) is not Rule.GROUPED
        for at in (group.closes_at, now)
    ):
        return None, None
    theirs = [(group.user_id, group.kind, row_id) for row_id in group.waiting]
    lines = worth_sending(group.kind, [unread[line] for line in theirs if line in unread])
    if not lines:
        return None, None
    # The group means something for as long as the line that lasts the longest.
    item = _Queued(group.user_id, group.kind, lines[-1])
    if len(lines) == 1:
        return item, None
    return item, and_more(group.kind, audience.languages[group.user_id], len(lines))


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
