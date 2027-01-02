"""How the files are named, the same for every administrator."""
import logging
from typing import Final, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from constants.db_locks import LOCK_NAMING
from constants.media_names import MOVIE_MODEL, NAME_WORDS, SERIES_MODEL
from core.database import lock_until_commit
from services.settings import get_setting, set_setting

from ._write import Rule, is_safe_expression

logger = logging.getLogger("mediakeeper.media_names")

NAMING_SETTING: Final[str] = "media_manager.naming"

_MODEL_MAX_CHARS = 200
_TEXT_MAX_CHARS = 120


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SavedRule(_Strict):
    """A text to replace in every new name."""
    find: str = Field(min_length=1, max_length=_TEXT_MAX_CHARS)
    replace: str = Field("", max_length=_TEXT_MAX_CHARS)
    is_expression: bool = False
    is_on: bool = True


class SavedModel(_Strict):
    """A pair of models kept under a name, to go from one to the other."""
    name: str = Field(min_length=1, max_length=60)
    series: str = Field(max_length=_MODEL_MAX_CHARS)
    movie: str = Field(max_length=_MODEL_MAX_CHARS)
    language: str = ""


class NamingSettings(_Strict):
    """The models in use, and what is asked of every name."""
    # Empty: the language of whoever looks at the page.
    language: str = ""
    digits: Literal[2, 3] = 2
    series: str = Field(default=SERIES_MODEL, max_length=_MODEL_MAX_CHARS)
    movie: str = Field(default=MOVIE_MODEL, max_length=_MODEL_MAX_CHARS)
    rules: list[SavedRule] = Field(default_factory=list, max_length=100)
    saved: list[SavedModel] = Field(default_factory=list, max_length=50)

    def rules_on(self) -> list[Rule]:
        """The rules as the writer takes them."""
        return [Rule(**rule.model_dump()) for rule in self.rules if rule.is_on]


def why_refused(settings: NamingSettings) -> str | None:
    """The code of what would name files wrongly, ``None`` when nothing would."""
    for kept in (settings, *settings.saved):
        if kept.language and kept.language not in NAME_WORDS:
            return "naming_language_unknown"
        # Without them, all the files of a season would want one name.
        if "{episode}" not in kept.series and "{date}" not in kept.series:
            return "naming_model_without_episode"
        if "{title}" not in kept.movie:
            return "naming_model_without_title"
    if any(rule.is_expression and not is_safe_expression(rule.find) for rule in settings.rules):
        return "naming_rule_not_safe"
    return None


async def get_naming(db: AsyncSession) -> NamingSettings:
    """What was saved, or the usual names when nothing was, or nothing that can be read."""
    raw = await get_setting(db, NAMING_SETTING)
    if raw:
        try:
            return NamingSettings.model_validate_json(raw)
        except ValidationError:
            logger.warning("[NAMES] Saved settings unreadable, the usual names are given")
    return NamingSettings()


async def save_naming(db: AsyncSession, settings: NamingSettings, replaces: NamingSettings) -> bool:
    """Save these settings in place of those the page showed, ``False`` when others were saved since."""
    # Held until saved: of two administrators at the same instant, the second is told.
    await lock_until_commit(db, LOCK_NAMING)
    if await get_naming(db) != replaces:
        await db.rollback()
        return False
    await set_setting(db, NAMING_SETTING, settings.model_dump_json())
    return True
