"""In-memory caches of the collector (library name, series genres, file name) + normalization."""
from collections import Counter
from collections.abc import Iterable

from services.title_evidence import plain

_MAX_CACHE = 10_000
# Library of an item, by Emby item id: its name and its own id, the id being None
# on a library whose ancestry gave only a name.
_item_lib_cache: dict[str, tuple[str, str | None]] = {}
# Genres of a series, by Emby series id. "" means Emby answered that the series
# has no genre — worth remembering, so it is not asked again at every poll.
_series_genre_cache: dict[str, str] = {}
# Name of the played file, by Emby item id. "" means Emby answered without any
# path for it — remembered too, so the item is not asked again at every poll.
_item_file_cache: dict[str, str] = {}


def _normalize_library_name(name: str) -> str:
    """What a library name and the name of its folder share, in any alphabet. Empty for a name of symbols."""
    return plain((name or "").replace("&", "et"))


def libraries_by_name(names: Iterable[str | None]) -> dict[str, str]:
    """The libraries by their very name, then by what it shares with that of their folder: « Disney » and
    « Disney+ » share it, and a folder « disney » is then said to be of neither."""
    held = {name for name in names if name}
    borne = Counter(map(_normalize_library_name, held))
    return {key: name for name in held if borne[key := _normalize_library_name(name)] == 1 and key} | {name: name for name in held}


def _remember(cache: dict, key: str, value) -> None:
    """Add to a cache, evicting the oldest quarter if it grows too large."""
    if len(cache) >= _MAX_CACHE:
        for k in list(cache.keys())[: _MAX_CACHE // 4]:
            del cache[k]
    cache[key] = value


def _cache_lib(item_id: str, lib_name: str, lib_id: str | None = None):
    _remember(_item_lib_cache, item_id, (lib_name, lib_id))


def _cache_series_genres(series_id: str, genre_csv: str):
    _remember(_series_genre_cache, series_id, genre_csv)


def _cache_item_file(item_id: str, file_name: str):
    _remember(_item_file_cache, item_id, file_name)
