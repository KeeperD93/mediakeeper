"""Whose name comes up in a chat message, and telling them."""
import re
import unicodedata
from collections.abc import Awaitable, Callable

from sqlalchemy import and_, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import NOTIF_CHAT_MENTION
from models.portal.chat import ChatMessage
from models.portal.event import MKNotification
from models.portal.profile import UserProfile
from models.user import User
from services.portal import notifications as notifs
from services.portal._display_name import public_display_name
from services.portal._pseudo_words import PSEUDO_LANGUAGES
from services.portal._reader_names import readers_by_name
from services.portal.account_state import ACTIVE_ACCOUNT
from services.portal.admin_users_constants import ROLE_ADMIN


def _fold(text: str) -> str:
    """``text`` without its case, accents and width.

    Lighter than a name's skeleton, which also merges look-alike letters and
    drops the separators: a mention has to be the name, not resemble it.
    """
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).casefold()


def _whole(name: str) -> re.Pattern[str]:
    """``name`` standing on its own, not inside a longer word."""
    before = r"(?<!\w)" if re.match(r"\w", name) else ""
    after = r"(?!\w)" if re.search(r"\w$", name) else ""
    return re.compile(f"{before}{re.escape(name)}{after}")


async def _names_shown(db: AsyncSession, author_id: int) -> dict[str, set[int]]:
    """Every folded name a message can hold, each with who is to be told of it:
    those let into the chat, all but the author. The names of the others stand
    there with nobody, so that a shorter one is not read inside them."""
    in_the_chat = and_(
        ACTIVE_ACCOUNT,
        UserProfile.account_active.is_(True),
        UserProfile.chat_enabled.is_(True),
        or_(UserProfile.can_chat.is_(True), UserProfile.role == ROLE_ADMIN),
        UserProfile.user_id != author_id,
    )
    rows = await db.execute(
        select(
            UserProfile.user_id, UserProfile.display_name,
            UserProfile.display_name_must_set, in_the_chat,
        ).join(User, User.id == UserProfile.user_id)
    )
    names: dict[str, set[int]] = {}
    for user_id, display_name, must_set, told in rows:
        # A provisional name reads in the language of each viewer: either form is them.
        for lang in PSEUDO_LANGUAGES:
            name = _fold(public_display_name(display_name, must_set, user_id, lang))
            if name:
                names.setdefault(name, set()).update({user_id} if told else ())
    return names


async def members_named_in(db: AsyncSession, text: str, *, author_id: int) -> list[int]:
    """The members ``text`` names, by their whole name as the chat shows it.

    The longest names are looked for first and taken out as they are found, so
    « Alice-Rose » does not name « Alice » along the way.
    """
    left = _fold(text)
    named: set[int] = set()
    names = await _names_shown(db, author_id)
    for name in sorted(names, key=len, reverse=True):
        if name not in left:
            continue
        left, found = _whole(name).subn("\0", left)
        if found:
            named |= names[name]
    return sorted(named)


async def tell_the_named(
    db: AsyncSession, msg: ChatMessage, *,
    may_read: Callable[[AsyncSession, int, int], Awaitable[bool]],
) -> None:
    """Tell whoever the message names, if the room is theirs to read.

    Who wrote, never what: the message can be deleted a moment later. And once
    until they read it, in the bell or in the chat: the chat holds the rest, and
    nobody can bury the bell of somebody else under their messages.
    """
    named = await members_named_in(db, msg.content, author_id=msg.user_id)
    readers = [user_id for user_id in named if await may_read(db, msg.room_id, user_id)]
    if not readers:
        return
    # Two messages of one author at once: the second waits, then reads the first.
    # The key stays shared: each message holds it already, pointing at its author, and
    # two that wanted the row to themselves would wait for each other.
    await db.execute(
        select(User.id).where(User.id == msg.user_id).with_for_update(key_share=True)
    )
    waiting = (await db.scalars(
        select(MKNotification)
        .where(
            MKNotification.user_id.in_(readers),
            MKNotification.type == NOTIF_CHAT_MENTION,
            MKNotification.read.is_(False),
            MKNotification.payload["author_id"].as_integer() == msg.user_id,
            MKNotification.payload["room_id"].as_integer() == msg.room_id,
        )
        # Whoever is reading the chat at this moment marks these same lines.
        .with_for_update()
    )).all()
    for line in waiting:
        line.payload = {**line.payload, "message_id": msg.id}
    told = {line.user_id for line in waiting}
    new = [user_id for user_id in readers if user_id not in told]
    for author_name, named_to in (await readers_by_name(db, msg.user_id, new)).items():
        await notifs.create_many(db, named_to, NOTIF_CHAT_MENTION, {
            "from": author_name, "author_id": msg.user_id,
            "room_id": msg.room_id, "message_id": msg.id,
        })


async def mark_mentions_read(db: AsyncSession, user_id: int, *, up_to: int) -> None:
    """The bell lines of whoever read the chat up to this message are read too, or
    their next mention would stay silent behind them."""
    await db.execute(
        update(MKNotification)
        .where(
            MKNotification.user_id == user_id,
            MKNotification.type == NOTIF_CHAT_MENTION,
            MKNotification.read.is_(False),
            MKNotification.payload["message_id"].as_integer() <= up_to,
        )
        .values(read=True)
        .execution_options(synchronize_session="fetch")
    )
