"""Chat system: rooms, messages, mutes."""
import logging
from datetime import datetime, timezone

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import NOTIF_CHAT_MENTION, NOTIF_CHAT_MESSAGE_REPORTED
from core.datetimes import assume_utc
from core.pagination import build_cursor_response, decode_cursor
from models.portal.chat import ChatMessage, ChatRoom
from models.portal.profile import UserProfile
from services.portal import notifications as notifs
from services.portal import strip_tags_and_trim
from services.portal.admin_users_constants import ROLE_ADMIN, ROLE_MODERATOR
from services.portal.chat_mentions import members_named_in
from services.portal.chat_mutes import is_muted
from services.portal.chat_presenters import chat_authors, serialize_message

logger = logging.getLogger("mediakeeper.portal.chat")

# Room types every chat-enabled user is allowed to read/write into.
# ``lounge`` is the only type currently seeded, but the schema supports
# request-linked and event-linked rooms. Membership for those types
# must be enforced explicitly at call sites that create them — the
# default policy here errs on the side of refusing access.
PUBLIC_ROOM_TYPES = frozenset({"lounge"})


async def user_can_access_room(
    db: AsyncSession, room_id: int, user_id: int,
) -> bool:
    """Return True iff the caller may read or post into ``room_id``.

    Today the lounge is shared by every chat-enabled user, so the default
    answer is permissive for ``type='lounge'``. Future room types
    (``event`` party rooms with invitation, ``request`` per-thread rooms)
    should branch here so the membership check stays in one place rather
    than being duplicated on every call site.
    """
    room = await db.get(ChatRoom, room_id)
    if room is None:
        return False
    if room.type in PUBLIC_ROOM_TYPES:
        return True
    return False


async def get_or_create_room(
    db: AsyncSession,
    room_type: str,
    name: str,
    linked_request_id: int | None = None,
) -> ChatRoom:
    """Get existing room or create one."""
    query = select(ChatRoom).where(ChatRoom.type == room_type, ChatRoom.name == name)
    if linked_request_id:
        query = query.where(ChatRoom.linked_request_id == linked_request_id)
    result = await db.execute(query)
    room = result.scalar_one_or_none()
    if room:
        return room

    room = ChatRoom(
        type=room_type, name=name,
        linked_request_id=linked_request_id,
    )
    db.add(room)
    await db.commit()
    await db.refresh(room)
    return room


DEFAULT_LOUNGE_NAME = "lounge"


async def _ensure_default_lounge(db: AsyncSession) -> None:
    """Make sure a global lounge room exists.

    Without it the FAB chat can't bind to anything (``rooms`` is empty),
    so the user only ever sees "no messages" and can't even send one.
    Creating it on first read is idempotent and keeps the migration
    layer free of seed data.
    """
    existing = (
        await db.execute(
            select(ChatRoom).where(
                ChatRoom.type == "lounge",
                ChatRoom.name == DEFAULT_LOUNGE_NAME,
            )
        )
    ).scalar_one_or_none()
    if existing:
        return
    db.add(ChatRoom(type="lounge", name=DEFAULT_LOUNGE_NAME))
    await db.commit()


async def list_rooms(db: AsyncSession) -> list[dict]:
    """List all chat rooms (creating the default lounge on first call)."""
    await _ensure_default_lounge(db)
    result = await db.execute(
        select(ChatRoom).order_by(ChatRoom.id)
    )
    return [{
        "id": r.id, "type": r.type, "name": r.name,
        "linked_request_id": r.linked_request_id,
    } for r in result.scalars().all()]


async def get_unread_count(db: AsyncSession, user_id: int) -> dict:
    """Return the number of chat messages unread by ``user_id``.

    "Unread" = not authored by the user, not deleted, and with an id
    greater than the user's persisted ``chat_last_read_message_id``.
    Authored messages are excluded so a user's own posts never bump
    their own badge.
    """
    profile = (
        await db.execute(
            select(UserProfile).where(UserProfile.user_id == user_id)
        )
    ).scalar_one_or_none()
    last_read = (profile.chat_last_read_message_id if profile else None) or 0

    count_q = select(func.count(ChatMessage.id)).where(
        ChatMessage.id > last_read,
        ChatMessage.user_id != user_id,
        ChatMessage.deleted == False,  # noqa: E712
    )
    unread = (await db.execute(count_q)).scalar() or 0

    latest_id = (
        await db.execute(select(func.max(ChatMessage.id)))
    ).scalar() or 0

    return {"unread": int(unread), "latest_message_id": int(latest_id)}


async def mark_room_read(db: AsyncSession, user_id: int, up_to: int | None = None) -> dict:
    """Move ``user_id``'s read pointer forward, never back.

    ``up_to`` is the newest message the chat panel displayed: anything later
    stays unread, even if it landed before this call. Without it the pointer
    snaps to the current ``MAX(chat_messages.id)``.
    """
    latest_id = (
        await db.execute(select(func.max(ChatMessage.id)))
    ).scalar() or 0

    has_profile = (
        await db.execute(select(UserProfile.id).where(UserProfile.user_id == user_id))
    ).scalar_one_or_none()
    if has_profile is None:
        return {"success": False, "error": "profile_not_found"}

    target = int(latest_id if up_to is None else min(up_to, latest_id))
    # One conditional statement: two calls racing can never move the pointer back.
    await db.execute(
        update(UserProfile)
        .where(
            UserProfile.user_id == user_id,
            or_(
                UserProfile.chat_last_read_message_id.is_(None),
                UserProfile.chat_last_read_message_id < target,
            ),
        )
        .values(chat_last_read_message_id=target)
        .execution_options(synchronize_session="fetch")
    )
    await db.commit()
    return {"success": True, "latest_message_id": int(latest_id)}


async def send_message(
    db: AsyncSession,
    room_id: int,
    user_id: int,
    content: str,
    lang: str = "fr",
) -> dict:
    """Send a message to a room."""
    if not await user_can_access_room(db, room_id, user_id):
        return {"error": "forbidden"}
    if await is_muted(db, user_id):
        return {"error": "muted"}

    msg = ChatMessage(
        room_id=room_id,
        user_id=user_id,
        content=strip_tags_and_trim(content, 2000),
    )
    db.add(msg)
    # Eagerly resolve the author's display name and badge so the websocket
    # broadcast already carries them — clients don't have to do a second
    # lookup per message.
    name, badge = (await chat_authors(db, [user_id], lang))[user_id]
    async with notifs.best_effort(db, NOTIF_CHAT_MENTION):
        await _tell_the_named(db, msg, author_name=name)
    await db.commit()
    await db.refresh(msg)
    return {
        "success": True,
        "message": serialize_message(msg, user_name=name, badge=badge),
    }


async def _tell_the_named(db: AsyncSession, msg: ChatMessage, *, author_name: str) -> None:
    """Tell whoever the message names, if the room is theirs to read.

    Who wrote, never what: the message can be deleted a moment later."""
    named = await members_named_in(db, msg.content, author_id=msg.user_id)
    readers = [uid for uid in named if await user_can_access_room(db, msg.room_id, uid)]
    await notifs.create_many(db, readers, NOTIF_CHAT_MENTION, {"from": author_name})


async def get_messages(
    db: AsyncSession,
    room_id: int,
    user_id: int,
    cursor: str | None = None,
    limit: int = 50,
    lang: str = "fr",
) -> dict:
    """Get messages for a room with cursor pagination."""
    if not await user_can_access_room(db, room_id, user_id):
        return {"error": "forbidden"}
    query = (
        select(ChatMessage)
        .where(ChatMessage.room_id == room_id, ChatMessage.deleted == False)  # noqa: E712
        .order_by(ChatMessage.id.desc())
    )
    count_q = select(func.count(ChatMessage.id)).where(
        ChatMessage.room_id == room_id,
        ChatMessage.deleted == False,  # noqa: E712
    )

    cursor_data = decode_cursor(cursor)
    if cursor_data and cursor_data.get("id"):
        query = query.where(ChatMessage.id < cursor_data["id"])

    total = (await db.execute(count_q)).scalar() or 0
    raw = (await db.execute(query.limit(limit))).scalars().all()

    # Resolve every author in a single SELECT rather than N+1 lookups while
    # serialising. ``user_id`` may be NULL after a GDPR purge (migration 040,
    # ``ON DELETE SET NULL``): the serializer flags those via ``user_deleted``.
    authors = await chat_authors(
        db, (m.user_id for m in raw if m.user_id is not None), lang
    )
    items = [
        serialize_message(m, *authors.get(m.user_id, (None, None))) for m in raw
    ]
    return build_cursor_response(items, total, limit)


async def delete_message(
    db: AsyncSession, message_id: int, user_id: int, is_admin: bool = False
) -> dict:
    """
    Soft-delete a message.

    Rules:
    - Admins can delete any message at any time.
    - Regular users can only delete their own messages, and only within
      a 60-second window after posting. This matches the UX contract
      shown in the FAB chat (countdown on the delete button).
    """
    msg = await db.get(ChatMessage, message_id)
    if not msg:
        return {"error": "not_found"}
    if is_admin:
        msg.deleted = True
        db.add(msg)
        await db.commit()
        return {"success": True}
    if msg.user_id != user_id:
        return {"error": "forbidden"}
    # 60-second grace window for self-delete.
    now = datetime.now(timezone.utc)
    created = assume_utc(msg.created_at)
    if created and (now - created).total_seconds() > 60:
        return {"error": "delete_window_expired"}
    msg.deleted = True
    db.add(msg)
    await db.commit()
    return {"success": True}


async def report_message(
    db: AsyncSession, message_id: int, reporter_id: int, reason: str | None = None
) -> dict:
    """
    Flag a chat message for moderator attention.

    - Silently idempotent: if the same user already reported this
      message, we don't create a second row (avoid spam).
    - Fires a notification to MediaKeeper admins through the shared
      notifications table (the bell on the dashboard).
    """
    from models.portal.chat import ChatReport

    msg = await db.get(ChatMessage, message_id)
    if not msg:
        return {"error": "not_found"}

    existing = (
        await db.execute(
            select(ChatReport).where(
                ChatReport.message_id == message_id,
                ChatReport.reporter_id == reporter_id,
                ChatReport.handled.is_(False),
            )
        )
    ).scalar_one_or_none()
    if existing:
        return {"success": True, "already_reported": True}

    report = ChatReport(
        message_id=message_id,
        reporter_id=reporter_id,
        reason=reason,
    )
    db.add(report)
    await db.flush()

    # Push a Portal-bell notification to every admin and moderator so
    # the report shows up next to event/request notifs without forcing
    # them to open the MediaKeeper admin dashboard. The MK admin bell
    # still polls ``/chat/reports`` for a global moderation queue —
    # this addition mirrors the alert into the Portal bell only.
    reporter_profile = (
        await db.execute(
            select(UserProfile).where(UserProfile.user_id == reporter_id)
        )
    ).scalar_one_or_none()
    mod_ids_q = await db.execute(
        select(UserProfile.user_id).where(
            UserProfile.role.in_((ROLE_ADMIN, ROLE_MODERATOR)),
            UserProfile.account_active.is_(True),
        )
    )
    mod_ids = [uid for (uid,) in mod_ids_q.all() if uid != reporter_id]
    if mod_ids:
        await notifs.create_many(
            db,
            mod_ids,
            NOTIF_CHAT_MESSAGE_REPORTED,
            payload={
                "report_id": report.id,
                "message_id": message_id,
                "reporter_name": (reporter_profile.display_name
                                  if reporter_profile else None),
                "excerpt": (msg.content or "")[:120],
            },
        )

    await db.commit()
    return {"success": True, "report_id": report.id}
