"""Country of the instance: whose age ratings, streaming platforms and release dates its members see.

An instance set up before the setting existed has none saved. It keeps France, which it showed
until then, when its portal speaks French; any other is to choose, and shows nothing meanwhile:
never the data of another country.
"""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.countries import COUNTRY_SETTING, FRANCE
from core.i18n import GIVEN_LOCALE
from models.settings import Setting
from services.settings import get_portal_default_language, get_setting


async def get_saved_country(db: AsyncSession) -> str | None:
    """What was saved, "" for a country still to choose; None when nothing ever was."""
    return (await db.execute(
        select(Setting.value).where(Setting.key == COUNTRY_SETTING)
    )).scalar_one_or_none()


async def get_instance_country(db: AsyncSession) -> str:
    """The country in force, "" while it is to choose."""
    saved = await get_saved_country(db)
    if saved is not None:
        return saved
    return FRANCE if await get_portal_default_language(db) == "fr" else ""


async def is_country_guessed(db: AsyncSession) -> bool:
    """France is in force, but nobody ever gave this instance a country or a language: French is
    only what the server falls back on."""
    return (
        await get_saved_country(db) is None and not GIVEN_LOCALE
        and not await get_setting(db, "portal.default_language")
    )
