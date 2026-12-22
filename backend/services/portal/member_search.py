"""Finding a member by the name the others see: who can be invited to an event."""
import unicodedata

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.profile import UserProfile
from models.user import User
from services.portal._display_name import public_display_name
from services.portal._rank_tiers import tier_for_level
from services.portal.admin_users_constants import ROLE_ADMIN
from services.portal.avatars import resolve_avatar_url


def _typed(text: str) -> str:
    """``text`` without its accents nor its case, as people type it in a search."""
    folded = unicodedata.normalize("NFKD", text).casefold()
    return "".join(ch for ch in folded if not unicodedata.combining(ch))


async def search_members(
    db: AsyncSession, query: str, *, viewer_id: int, limit: int, lang: str,
) -> list[dict]:
    """The members ``viewer_id`` may invite whose public name holds ``query``.

    The match is made here, on the very name returned: the generated one lives in no
    column, and a name still owed (``display_name_must_set``) may be the sign-in name in
    storage. Matching either in the database would tell who hides behind a pseudo.

    Same visibility as the public profile and the leaderboard (inner join, so a
    soft-deleted account cannot come back through a missing profile).
    """
    rows = (await db.execute(
        select(
            User.id,
            UserProfile.display_name,
            UserProfile.display_name_must_set,
            UserProfile.avatar_url,
            UserProfile.avatar_custom_path,
            UserProfile.level,
        )
        .join(UserProfile, UserProfile.user_id == User.id)
        .where(
            User.id != viewer_id,
            User.is_active.is_(True),
            UserProfile.account_active.is_(True),
            UserProfile.deleted_at.is_(None),
            UserProfile.is_public.is_(True),
            UserProfile.role != ROLE_ADMIN,
        )
    )).all()
    needle = _typed(query.strip())
    found = []
    for row in rows:
        name = public_display_name(row.display_name, row.display_name_must_set, row.id, lang)
        if needle in _typed(name):
            level = row.level or 1
            found.append({
                "id": row.id,
                "display_name": name,
                "avatar_url": resolve_avatar_url(row.avatar_url, row.avatar_custom_path),
                "level": level,
                "tier": tier_for_level(level),
            })
    return sorted(found, key=lambda member: _typed(member["display_name"]))[:limit]
