"""What a ticket tells its author, and the administrators.

Each is told on the transaction of the action itself, which goes through whatever
becomes of the notification.
"""
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import (
    NOTIF_TICKET_ANSWERED,
    NOTIF_TICKET_CREATED,
    NOTIF_TICKET_REPLIED,
    NOTIF_TICKET_RESOLVED,
    TICKET_NEWS_WINDOW_SECONDS,
)
from models.portal.event import MKNotification
from models.portal.ticket import Ticket, TicketReply
from services.portal import notifications as notifs
from services.portal.notification_audience import portal_admins


def _about(ticket: Ticket) -> dict:
    return {
        "ticket_id": ticket.id,
        "title": ticket.media_title,
        "tmdb_id": ticket.tmdb_id,
        "media_type": ticket.media_type,
    }


async def _tell_the_team(db: AsyncSession, ticket: Ticket, kind: str, payload: dict) -> None:
    """Every administrator, but the one whose ticket it is."""
    team = [admin for admin in await portal_admins(db) if admin != ticket.user_id]
    await notifs.create_many(db, team, kind, payload)


async def tell_new_ticket(db: AsyncSession, ticket: Ticket) -> None:
    async with notifs.best_effort(db, "a new ticket"):
        await _tell_the_team(db, ticket, NOTIF_TICKET_CREATED, {
            **_about(ticket),
            "issue_type": ticket.issue_type,
            "priority": ticket.priority,
            "requester_id": ticket.user_id,
        })


async def tell_ticket_answer(db: AsyncSession, ticket: Ticket) -> None:
    """Its author wrote on it again: the administrators hear of it."""
    async with notifs.best_effort(db, "an answer on a ticket"):
        await _tell_the_team(db, ticket, NOTIF_TICKET_ANSWERED, _about(ticket))


async def _just_told(db: AsyncSession, ticket: Ticket, kind: str) -> list[int]:
    """The lines of ``kind`` its author was just written about this very ticket, and has
    not read: no phone was sent them yet, and what comes next can stand for them."""
    since = datetime.now(UTC) - timedelta(seconds=TICKET_NEWS_WINDOW_SECONDS)
    rows = await db.scalars(
        select(MKNotification.id).where(
            MKNotification.user_id == ticket.user_id,
            MKNotification.type == kind,
            MKNotification.read.is_(False),
            MKNotification.created_at >= since,
            MKNotification.payload["ticket_id"].as_integer() == ticket.id,
        )
    )
    return list(rows)


async def tell_ticket_reply(db: AsyncSession, ticket: Ticket) -> None:
    """Its author hears of an answer, unless the news that the ticket is settled still
    waits for them: one notification for both, and it opens the same page."""
    async with notifs.best_effort(db, "a ticket reply"):
        if not await _just_told(db, ticket, NOTIF_TICKET_RESOLVED):
            await notifs.create(db, ticket.user_id, NOTIF_TICKET_REPLIED, _about(ticket))


async def tell_ticket_settled(db: AsyncSession, ticket: Ticket) -> None:
    """Its author hears the ticket is resolved or closed. That takes the place of the
    answer that came with it."""
    async with notifs.best_effort(db, "a settled ticket"):
        replies = await _just_told(db, ticket, NOTIF_TICKET_REPLIED)
        told = await notifs.create(
            db, ticket.user_id, NOTIF_TICKET_RESOLVED,
            {**_about(ticket), "status": ticket.status},
        )
        # Somebody who turned this one off keeps the news of the answer.
        if told:
            await _take_back(db, replies)


async def tell_ticket_reopened(db: AsyncSession, ticket: Ticket) -> None:
    """Settled by mistake, and put right before its author heard: the news goes, or
    what is written to them next would pass for already told. The answer it had stood
    for comes back."""
    async with notifs.best_effort(db, "a reopened ticket"):
        await _take_back(db, await _just_told(db, ticket, NOTIF_TICKET_RESOLVED))
        if await _has_untold_answer(db, ticket):
            await notifs.create(db, ticket.user_id, NOTIF_TICKET_REPLIED, _about(ticket))


async def _has_untold_answer(db: AsyncSession, ticket: Ticket) -> bool:
    """Whether somebody else wrote on it lately and its author holds no line since."""
    # Twice the window: written that long before the ticket was settled, itself that
    # long ago at most.
    since = datetime.now(UTC) - timedelta(seconds=2 * TICKET_NEWS_WINDOW_SECONDS)
    told = exists().where(
        MKNotification.user_id == ticket.user_id,
        MKNotification.type == NOTIF_TICKET_REPLIED,
        MKNotification.created_at >= TicketReply.created_at,
        MKNotification.payload["ticket_id"].as_integer() == ticket.id,
    )
    return await db.scalar(
        select(TicketReply.id).where(
            TicketReply.ticket_id == ticket.id,
            TicketReply.user_id.is_distinct_from(ticket.user_id),
            TicketReply.created_at >= since,
            ~told,
        ).limit(1)
    ) is not None


async def _take_back(db: AsyncSession, lines: list[int]) -> None:
    if lines:
        await db.execute(delete(MKNotification).where(MKNotification.id.in_(lines)))
