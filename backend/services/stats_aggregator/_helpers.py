"""Shared helpers: library name normalization, languages, genres, SQL filters."""
from collections import Counter, defaultdict
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.playback_stats import LibraryCache, PlaybackSession
from services.portal.personal_utils import genres_by_number
from services.stats_collector._cache import _normalize_library_name as library_key
from services.stats_collector._cache import libraries_by_name


async def _get_library_name_map(db: AsyncSession) -> dict[str, str]:
    """
    Build a mapping to normalize library names.
    Merge folder names (e.g. 'mangasetanimes') with
    the real Emby names (e.g. 'Mangas & Animes') via LibraryCache.
    """
    return libraries_by_name((await db.scalars(select(LibraryCache.name))).all())


def _normalize_library_name(name: str, lib_map: dict[str, str]) -> str:
    """Normalize a library name via the LibraryCache mapping."""
    if not name:
        return name
    if name in lib_map:
        return lib_map[name]
    return lib_map.get(library_key(name), name)


async def _names_shown_as(db: AsyncSession, library_name: str) -> list[str]:
    """What the plays the page shows in this library call it: its name, or that of its folder."""
    lib_map = await _get_library_name_map(db)
    said = await db.scalars(select(PlaybackSession.library_name).where(PlaybackSession.library_name.is_not(None)).distinct())
    return [name for name in said if _normalize_library_name(name, lib_map) == library_name]


def _merge_by_name(items: list[dict], name_key: str = "name", val_key: str = "plays") -> list[dict]:
    """Merge entries that share the same normalized name."""
    merged = {}
    for item in items:
        key = item[name_key]
        if key in merged:
            merged[key][val_key] += item[val_key]
        else:
            merged[key] = dict(item)
    return sorted(merged.values(), key=lambda x: x[val_key], reverse=True)


def plays_by_genre(said: Iterable[tuple[str | None, int]]) -> dict[int | str, tuple[str, int]]:
    """The plays of each genre, under the word most of them have for it: the media server can name it in two languages.

    ``said``: the genres of some plays, and how many bear them."""
    borne: dict[int | str, Counter[str]] = defaultdict(Counter)
    for genres, plays in said:
        for genre, word in genres_by_number(genres).items():
            borne[genre][word] += plays
    return {genre: (min(words, key=lambda word: (-words[word], word)), words.total()) for genre, words in borne.items()}


def top_genres(said: Iterable[tuple[str | None, int]], most: int) -> list[dict]:
    """The most played ones, ready for a chart."""
    genres = sorted(plays_by_genre(said).values(), key=lambda genre: genre[1], reverse=True)
    return [{"name": name, "plays": plays} for name, plays in genres[:most]]


def _apply_filters(query, filters: list):
    """Apply a list of SQLAlchemy filters to a query."""
    for filter_ in filters:
        query = query.where(filter_)
    return query


_LANG_MAP = {
    "fre": "French", "fra": "French", "fr": "French",
    "eng": "English", "en": "English",
    "jpn": "Japanese", "ja": "Japanese",
    "ger": "German", "deu": "German", "de": "German",
    "spa": "Spanish", "es": "Spanish",
    "ita": "Italian", "it": "Italian",
    "por": "Portuguese", "pt": "Portuguese",
    "rus": "Russian", "ru": "Russian",
    "kor": "Korean", "ko": "Korean",
    "chi": "Chinese", "zho": "Chinese", "zh": "Chinese",
    "ara": "Arabic", "ar": "Arabic",
    "hin": "Hindi", "hi": "Hindi",
    "tha": "Thai", "th": "Thai",
    "pol": "Polish", "pl": "Polish",
    "dut": "Dutch", "nld": "Dutch", "nl": "Dutch",
    "swe": "Swedish", "sv": "Swedish",
    "nor": "Norwegian", "no": "Norwegian",
    "dan": "Danish", "da": "Danish",
    "fin": "Finnish", "fi": "Finnish",
    "tur": "Turkish", "tr": "Turkish",
    "ces": "Czech", "cze": "Czech", "cs": "Czech",
    "ron": "Romanian", "rum": "Romanian", "ro": "Romanian",
    "hun": "Hungarian", "hu": "Hungarian",
    "ell": "Greek", "gre": "Greek", "el": "Greek",
    "heb": "Hebrew", "he": "Hebrew",
    "vie": "Vietnamese", "vi": "Vietnamese",
    "ind": "Indonesian", "id": "Indonesian",
    "ukr": "Ukrainian", "uk": "Ukrainian",
    "und": "Undetermined",
}


def _lang_display(code: str) -> str:
    """Convert an ISO 639 language code to a readable name."""
    if not code:
        return "Unknown"
    return _LANG_MAP.get(code.lower(), code.upper())
