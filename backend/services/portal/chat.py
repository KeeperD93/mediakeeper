"""Chat system: rooms and messages."""
import logging
from datetime import datetime, timezone

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.db_locks import LOCK_LOUNGE
from core.database import lock_until_commit
from core.datetimes import assume_utc
from core.pagination import build_cursor_response, decode_cursor
from models.portal.chat import ChatMessage, ChatRoom
from models.portal.profile import UserProfile
from services.portal import notifications as notifs
from services.portal import strip_tags_and_trim
from services.portal.chat_mentions import mark_mentions_read, tell_the_named
from services.portal.chat_presenters import ChatAuthor, chat_authors, serialize_message
from services.portal.chat_reports import delete_as_admin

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
    layer free of seed data. An installation may hold two: the chat opens the oldest.
    """
    lounge = select(ChatRoom.id).where(ChatRoom.type == "lounge", ChatRoom.name == DEFAULT_LOUNGE_NAME).limit(1)
    if await db.scalar(lounge):
        return
    await lock_until_commit(db, LOCK_LOUNGE)
    if not await db.scalar(lounge):  # another first visit may have made it meanwhile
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
    await mark_mentions_read(db, user_id, up_to=target)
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

    msg = ChatMessage(
        room_id=room_id,
        user_id=user_id,
        content=strip_tags_and_trim(content, 2000),
    )
    db.add(msg)
    # Eagerly resolve the author's display name and badge so the websocket
    # broadcast already carries them — clients don't have to do a second
    # lookup per message.
    author = (await chat_authors(db, [user_id], lang))[user_id]
    async with notifs.best_effort(db, "a chat mention"):
        await tell_the_named(db, msg, may_read=user_can_access_room)
    await db.commit()
    await db.refresh(msg)
    return {
        "success": True,
        "message": serialize_message(msg, *author),
    }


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
        serialize_message(m, *authors.get(m.user_id, ChatAuthor())) for m in raw
    ]
    return build_cursor_response(items, total, limit)


async def delete_message(
    db: AsyncSession, message_id: int, user_id: int, is_admin: bool = False
) -> dict:
    """
    Soft-delete a message.

    Rules:
    - Admins can delete any message at any time, which settles its reports.
    - Regular users can only delete their own messages, and only within
      a 60-second window after posting. This matches the UX contract
      shown in the FAB chat (countdown on the delete button).
    """
    msg = await db.get(ChatMessage, message_id)
    if not msg:
        return {"error": "not_found"}
    room_id = msg.room_id
    if is_admin:
        await delete_as_admin(db, msg, user_id)
        return {"success": True, "room_id": room_id}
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
    return {"success": True, "room_id": room_id}
