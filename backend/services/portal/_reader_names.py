"""The name of a member in what is written once and read later, by readers of several
languages: a bell line, a message to a phone."""
from collections.abc import Collection

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.profile import UserProfile
from services.portal._display_name import public_display_name
from services.settings import get_portal_default_language


async def languages_of(db: AsyncSession, user_ids: Collection[int]) -> dict[int, str]:
    """Each reader's own language, the instance default standing in for a blank."""
    default = await get_portal_default_language(db)
    chosen = (await db.execute(
        select(UserProfile.user_id, UserProfile.language).where(UserProfile.user_id.in_(user_ids))
    )).all()
    return dict.fromkeys(user_ids, default) | {
        user_id: language for user_id, language in chosen if language
    }


async def readers_by_name(
    db: AsyncSession, user_id: int, readers: Collection[int],
) -> dict[str, list[int]]:
    """Every public name ``user_id`` goes by among ``readers``, with who reads it: a
    chosen name is the same for all, a generated pseudo follows each one's language."""
    row = (await db.execute(
        select(UserProfile.display_name, UserProfile.display_name_must_set)
        .where(UserProfile.user_id == user_id)
    )).first()
    display_name, must_set = row or (None, True)
    names: dict[str, list[int]] = {}
    for reader, language in (await languages_of(db, readers)).items():
        name = public_display_name(display_name, must_set, user_id, language)
        names.setdefault(name, []).append(reader)
    return names
