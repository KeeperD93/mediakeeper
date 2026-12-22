"""Whose name comes up in a chat message."""
import re
import unicodedata

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.profile import UserProfile
from models.user import User
from services.portal._display_name import public_display_name
from services.portal.account_state import ACTIVE_ACCOUNT
from services.portal.admin_users_constants import ROLE_ADMIN

# A member who has not picked a name shows a provisional one, which each viewer
# reads in their own language: either form is them.
_NAME_LANGUAGES = ("fr", "en")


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


async def _names_in_the_chat(db: AsyncSession, author_id: int) -> dict[str, set[int]]:
    """Every folded name a message can hold, with the accounts showing it: those
    let into the chat, all but the author."""
    rows = await db.execute(
        select(UserProfile.user_id, UserProfile.display_name, UserProfile.display_name_must_set)
        .join(User, User.id == UserProfile.user_id)
        .where(
            ACTIVE_ACCOUNT,
            UserProfile.account_active.is_(True),
            UserProfile.chat_enabled.is_(True),
            or_(UserProfile.can_chat.is_(True), UserProfile.role == ROLE_ADMIN),
            UserProfile.user_id != author_id,
        )
    )
    names: dict[str, set[int]] = {}
    for user_id, display_name, must_set in rows:
        for lang in _NAME_LANGUAGES:
            name = _fold(public_display_name(display_name, must_set, user_id, lang))
            if name:
                names.setdefault(name, set()).add(user_id)
    return names


async def members_named_in(db: AsyncSession, text: str, *, author_id: int) -> list[int]:
    """The members ``text`` names, by their whole name as the chat shows it.

    The longest names are looked for first and taken out as they are found, so
    « Alice-Rose » does not name « Alice » along the way.
    """
    left = _fold(text)
    named: set[int] = set()
    names = await _names_in_the_chat(db, author_id)
    for name in sorted(names, key=len, reverse=True):
        if name not in left:
            continue
        left, found = _whole(name).subn("\0", left)
        if found:
            named |= names[name]
    return sorted(named)
