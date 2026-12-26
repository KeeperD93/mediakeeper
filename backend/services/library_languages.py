"""The language the media server names its titles in, library by library.

Its settings tell it: they are read with the libraries, every hour, and kept. A page then knows
which titles to ask TMDB for in the language of its reader without asking the media server.
"""
import json
import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Final

import httpx
from sqlalchemy import select, union
from sqlalchemy.ext.asyncio import AsyncSession

from constants.libraries import LISTED_COLLECTION_TYPES
from core.i18n import normalize_locale
from models.library_title import LibraryTitle
from services.settings import get_setting, set_setting
from services.tmdb import LANGUAGE, tmdb_language

logger = logging.getLogger("mediakeeper.library_languages")

LIBRARY_LANGUAGES_SETTING: Final[str] = "library.metadata_languages"


async def ask_library_languages(
    client: httpx.AsyncClient, url: str, headers: Mapping[str, str], libraries: Mapping[str, dict],
) -> dict[str, str] | None:
    """The language of each library of films or series, "" for one nobody gave any. A library without
    its own takes that of the server; None when the server does not say it."""
    languages = {
        library_id: _language_in(library.get("LibraryOptions"))
        for library_id, library in libraries.items()
        if library.get("CollectionType") in LISTED_COLLECTION_TYPES
    }
    if all(languages.values()):
        return languages
    problem: int | str
    try:
        answer = await client.get(f"{url}/System/Configuration", headers=headers, timeout=15.0)
        problem = answer.status_code
        configuration = answer.json() if problem == 200 else None
    except (httpx.RequestError, ValueError) as error:
        problem, configuration = type(error).__name__, None
    if configuration is None:
        logger.warning("[LIBRARIES] language of the media server not read: %s", problem)
        return None
    of_the_server = _language_in(configuration)
    return {library_id: language or of_the_server for library_id, language in languages.items()}


def _language_in(options: dict | None) -> str:
    """As the media server says it, region included: a library in "zh-TW" is not named as one in "zh-CN"."""
    said = (options or {}).get("PreferredMetadataLanguage") or ""
    return said.strip() if normalize_locale(said) else ""


async def keep_library_languages(db: AsyncSession, languages: Mapping[str, str]) -> None:
    """The caller commits."""
    await set_setting(db, LIBRARY_LANGUAGES_SETTING, json.dumps(languages, sort_keys=True), commit=False)


@dataclass(frozen=True)
class NamedIn:
    """What the media server names in one language: all it holds, some of it, or nothing."""
    everywhere: bool
    somewhere: bool
    titles: frozenset[str] = frozenset()

    def has(self, item_id: str | None) -> bool:
        return self.everywhere or item_id in self.titles


async def named_in(db: AsyncSession | None, locale: str, item_ids: Iterable[str | None] = ()) -> NamedIn:
    """``item_ids``: the titles, series included, asked about when only some libraries are in ``locale``."""
    if db is None or not (kept := await get_setting(db, LIBRARY_LANGUAGES_SETTING)):
        # The libraries were not read yet, which takes less than a minute after a start.
        assumed = tmdb_language(locale) == LANGUAGE
        return NamedIn(assumed, assumed)
    languages = json.loads(kept)
    libraries = [library_id for library_id, language in languages.items() if language and normalize_locale(language) == normalize_locale(locale)]
    if not libraries or len(libraries) == len(languages):
        return NamedIn(bool(libraries), bool(libraries))
    asked = {item_id for item_id in item_ids if item_id}
    if not asked:
        return NamedIn(False, True)
    there = LibraryTitle.library_id.in_(libraries)
    titles = await db.scalars(union(
        select(LibraryTitle.item_id).where(there, LibraryTitle.item_id.in_(asked)),
        select(LibraryTitle.series_id).where(there, LibraryTitle.series_id.in_(asked)),
    ))
    return NamedIn(False, True, frozenset(titles))
