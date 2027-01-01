"""library_name resolution via the Emby /Items/{id}/Ancestors API."""
import logging
from urllib.parse import quote

from core.http_client import get_internal_client

from ._cache import _cache_lib, _item_lib_cache, _normalize_library_name

logger = logging.getLogger("mediakeeper.stats.collector")

# It restarts, or the proxy in front of it waits for it: that says nothing of the title asked about.
_AWAY = frozenset({502, 503, 504})


async def _fetch_ancestors(
    item_id: str, url: str, api_key: str, user_id: str | None = None
) -> list | None:
    """Raw Emby /Items/{id}/Ancestors list, empty for a title it cannot place; None on
    missing args, when it does not answer, or on a non-list payload.

    ``user_id`` queries the ancestry *as that user*, which exposes the virtual
    CollectionFolder (the real library name) instead of the physical folder slug
    — without it Emby returns e.g. ``Folder 'filmsdanimation'`` rather than
    ``CollectionFolder "Films d'Animation"``.
    """
    if not item_id or not url:
        return None
    try:
        client = get_internal_client()
        query = f"{url}/Items/{quote(item_id, safe='')}/Ancestors"
        if user_id:
            query += f"?UserId={quote(user_id, safe='')}"
        res = await client.get(
            query,
            headers={"X-Emby-Token": api_key},
            timeout=5.0,
        )
        if res.status_code == 200:
            data = res.json()
            return data if isinstance(data, list) else None
        # Not found, or an error of its own on a title it no longer holds.
        return None if res.status_code in _AWAY else []
    except Exception as e:
        logger.warning("Error _fetch_ancestors(%s): %s", item_id, e)
    return None


def _match_library_name(
    ancestors: list, library_aliases: dict | None = None
) -> tuple[str | None, str | None, bool]:
    """Pick the library name and its own id from an Ancestors list.

    Returns ``(name, lib_id, resolved)``: ``resolved=True`` means a real Emby
    library (a CollectionFolder, or a folder whose id/name maps to a known
    library). A name with ``resolved=False`` means we fell back to a raw
    sub-folder name (the wrong label); ``(None, None, False)`` means nothing
    usable was found. ``lib_id`` is None when only a name could be matched: a
    rename then moves it, which is why the id is kept wherever it is known.
    """
    for a in ancestors:
        if a.get("Type") == "CollectionFolder":
            lib_name = a.get("Name", "")
            if lib_name:
                return lib_name, str(a.get("Id", "")) or None, True
    for a in ancestors:
        if a.get("Type") == "Folder" and a.get("Name") != "root":
            folder_name = a.get("Name", "")
            folder_id = str(a.get("Id", ""))
            if library_aliases and folder_id:
                match = library_aliases["by_id"].get(folder_id)
                if match:
                    return match, folder_id, True
            if library_aliases:
                by_name = library_aliases["by_name"]
                match = by_name.get(folder_name) or by_name.get(_normalize_library_name(folder_name))
                if match:
                    return match, _id_of_known_name(library_aliases, match), True
            return folder_name, None, False
    return None, None, False


def _id_of_known_name(library_aliases: dict, name: str) -> str | None:
    """The id the aliases hold for ``name``; None when two libraries share it.

    ``library_cache.name`` carries no unique constraint, so a name can stand for
    two libraries. Keeping no id at all is then the honest answer — the caller
    falls back to the name, exactly as before.
    """
    found = [lib_id for lib_id, known in library_aliases["by_id"].items() if known == name]
    return found[0] if len(found) == 1 else None


async def _resolve_library(
    item_id: str,
    url: str,
    api_key: str,
    library_aliases: dict | None = None,
    user_id: str | None = None,
) -> tuple[str | None, str | None]:
    """The library of an item, ``(name, id)``, via the Emby /Items/{id}/Ancestors API."""
    if not item_id or not url:
        return None, None
    if item_id in _item_lib_cache:
        return _item_lib_cache[item_id]
    ancestors = await _fetch_ancestors(item_id, url, api_key, user_id)
    if ancestors is None:
        return None, None
    name, lib_id, resolved = _match_library_name(ancestors, library_aliases)
    if name and not resolved:
        # Diagnostic: no CollectionFolder ancestor and no known library among the
        # folders — we fall back to a sub-folder name (the wrong label). Log the
        # ancestry so the cause can be identified from an install where this
        # happens.
        logger.warning(
            "library_name unresolved for item %s: no CollectionFolder ancestor, "
            "using folder %r. ancestors=%s",
            item_id, name,
            [(anc.get("Type"), anc.get("Name")) for anc in ancestors],
        )
    # Cache only a REAL library (resolved): the raw sub-folder fallback is
    # view-dependent (a no-user query returns a physical-folder slug), so caching
    # it by item_id alone would poison a later correct per-user resolution.
    if name and resolved:
        _cache_lib(item_id, name, lib_id)
    return name, lib_id


async def _session_library(
    np: dict,
    item_id: str,
    url: str,
    api_key: str,
    library_aliases: dict | None = None,
    user_id: str | None = None,
) -> tuple[str | None, str | None]:
    """Best Emby library (CollectionFolder) of a playing session item, ``(name, id)``.

    Order: Emby's own ``LibraryName`` → resolve via the Ancestors API (walks
    up to the CollectionFolder, correct even for items nested in a sub-folder)
    → ``ParentName`` only as a last resort. ParentName is the immediate parent
    (a sub-folder, or a season for episodes), not the library — using it before
    the resolver was the "sub-folder shown instead of library" bug.

    ``user_id`` (the session's Emby user) is forwarded so the Ancestors query
    runs as that user and returns the virtual CollectionFolder.
    """
    # Emby's own LibraryName comes without an id, so the id is looked up among the
    # known libraries by that name — no extra call, and none when two libraries
    # share the name (the caller then falls back to the name, as before).
    own = np.get("LibraryName")
    if own:
        return own, _id_of_known_name(library_aliases, own) if library_aliases else None
    name, lib_id = await _resolve_library(item_id, url, api_key, library_aliases, user_id)
    return name or np.get("ParentName") or None, lib_id


async def _emby_admin_user_id(url: str, api_key: str) -> str | None:
    """An Emby user id to query the ancestry 'as a user' — that view exposes the
    virtual CollectionFolder (real library name). Prefer an administrator (sees
    every library); fall back to the first user, or None. Used by the repair
    routine, which has no session user of its own.
    """
    if not url:
        return None
    try:
        client = get_internal_client()
        res = await client.get(
            f"{url}/Users", headers={"X-Emby-Token": api_key}, timeout=5.0
        )
        if res.status_code == 200:
            users = res.json()
            if isinstance(users, list) and users:
                chosen = next(
                    (u for u in users if u.get("Policy", {}).get("IsAdministrator")),
                    users[0],
                )
                return str(chosen.get("Id", "")) or None
    except Exception as e:
        logger.warning("Error _emby_admin_user_id: %s", e)
    return None
