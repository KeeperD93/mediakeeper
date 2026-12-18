"""The name of the file a session plays, read from Emby when the session omits it.

Renaming a folder makes Emby drop a title and add it again under a new id, and
the fresh identification sometimes renumbers the special episodes on the way:
the season and episode numbers then pair the history with the wrong episode, or
with none. The file name pairs it right, being the one thing a folder rename
leaves alone — as long as the play kept it, which is what this reads.

Emby leaves the path out of a session's ``NowPlayingItem``, just as it leaves out
an episode's genres: the item itself is asked for it, once, and remembered.
"""
import logging

from core.http_client import get_internal_client

from ._cache import _cache_item_file, _item_file_cache

logger = logging.getLogger("mediakeeper.stats.collector")

_EMBY_TIMEOUT_SECONDS = 5.0


def _basename(path: str | None) -> str:
    """The file's own name, without its folders — the part a folder rename keeps.

    The server answers with its own separator, which is not the container's: both
    are cut, so a media server running on Windows stays readable from here.
    """
    if not path:
        return ""
    return path.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]


def _path_of(item: dict) -> str:
    """Where Emby says the file of this item sits.

    Its first media source carries the path of what is really played; the item's
    own ``Path`` answers for the titles Emby describes without media sources.
    """
    sources = item.get("MediaSources") or []
    first = sources[0].get("Path") if sources else None
    return first or item.get("Path") or ""


async def _fetch_file_name(item_id: str, url: str, api_key: str) -> str | None:
    """The file name of one Emby item.

    Returns ``""`` when Emby answered without any path — a real answer, worth
    caching so the item is never asked again — and ``None`` when the call itself
    failed or the item is gone, which is never cached so the next poll retries.
    """
    try:
        client = get_internal_client()
        res = await client.get(
            f"{url}/Items",
            params={"Ids": item_id, "Fields": "Path,MediaSources"},
            headers={"X-Emby-Token": api_key},
            timeout=_EMBY_TIMEOUT_SECONDS,
        )
        if res.status_code != 200:
            return None
        items = res.json().get("Items", [])
        if not items:  # the title is gone from Emby: no answer about its file
            return None
        return _basename(_path_of(items[0]))
    except Exception as e:
        logger.warning("Error _fetch_file_name(%s): %s", item_id, e)
        return None


async def session_file_name(now_playing: dict, item_id: str, url: str, api_key: str) -> str | None:
    """The name of the file this session plays, or None when Emby does not say.

    Cached by item id: a title is read once however many times it is played, and
    one Emby reports without a path is remembered as such, so it costs one call
    and not one per poll. A session that already carries its path costs none.
    """
    carried = _basename(_path_of(now_playing))
    if carried:
        return carried
    if not item_id or not url:
        return None
    if item_id in _item_file_cache:
        return _item_file_cache[item_id] or None

    found = await _fetch_file_name(item_id, url, api_key)
    if found is None:  # the call failed — retry on the next poll
        return None
    _cache_item_file(item_id, found)
    return found or None
