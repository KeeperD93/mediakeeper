"""Renaming of files/folders + merge of same-named folders."""
import asyncio
import logging
from pathlib import Path

from services.path_config import is_in_trash

from ._claims import claim, in_use, is_claimed
from ._io import MoveStopped, _is_link, _name_taken, _remove_emptied
from ._paths import (
    _ensure_within_media_roots,
    _entry_within_media_roots,
    _must_stay,
    _validate_name,
    _validate_path,
)
from ._scratch import _visible_names
from ._transfer import _fast_move
from .categories import MEDIA_FOLDERS
from .naming import sanitize_filename

logger = logging.getLogger("mediakeeper.media_manager")


async def _merge_subfolder(item: Path, target: Path, claimed: tuple[Path, ...]) -> dict:
    """Merge a folder into the one that has its name, or into the place a link of that name leads to."""
    linked = _ensure_within_media_roots(str(target))
    if linked is None:
        return {"error": "path_not_allowed"}
    if in_use(linked, but=claimed):
        return {"error": "item_busy"}
    with claim(linked):
        return await _merge_folder_into(str(item), str(target), (*claimed, linked))


async def _merge_folder_into(src_path: str, dest_path: str, claimed: tuple[Path, ...] = ()) -> dict:
    """Merge src into dest, then delete src — only if every move succeeded.

    Nothing in ``dest`` is ever replaced: what carries a name already taken
    there stays in ``src``, and the answer says so (``merge_kept_same_names``).
    ``claimed`` is what the caller keeps to itself, both folders included.

    Defense-in-depth: ``_ensure_within_media_roots`` validates and returns
    the resolved ``Path`` for both src and dest. All downstream filesystem
    sinks (``is_dir``, ``samefile``, ``iterdir``, ``_remove_emptied``, etc.)
    operate on the *returned* ``Path`` rather than on a freshly-built
    ``Path(input_string)``. The taint flow from the user-controlled string
    is therefore broken at the function boundary via ``os.path.realpath`` +
    prefix containment, which CodeQL recognises as a barrier guard for
    ``py/path-injection``.
    """
    src = _ensure_within_media_roots(src_path)
    dest = _ensure_within_media_roots(dest_path)
    if src is None or dest is None:
        logger.error("[MERGE] Containment rejected: src=%s dest=%s", src_path, dest_path)
        return {"error": "path_not_allowed"}

    if not src.is_dir():
        logger.error("[MERGE] Source is not a directory: %s", src_path)
        return {"error": "source_not_a_directory"}
    if not dest.is_dir():
        logger.error("[MERGE] Destination is not a directory: %s", dest_path)
        return {"error": "destination_not_a_directory"}

    # SAFETY: refuse self-merge — would nuke the source after a no-op loop.
    # src and dest are already resolved by _ensure_within_media_roots,
    # so the equality check is a direct comparison; samefile() is the
    # cross-filesystem fallback (handles hardlinks pointing to the same
    # inode despite different paths).
    if src == dest:
        logger.error(
            "[MERGE] Self-merge refused: resolved paths are identical: %s",
            src_path,
        )
        return {"error": "self_merge_refused"}
    try:
        if src.samefile(dest):
            logger.error(
                "[MERGE] Self-merge refused: src and dest point to the same inode: %s",
                src_path,
            )
            return {"error": "self_merge_refused"}
    except Exception:  # noqa: S110 -- intentional best-effort fallback, silently degrades to default behaviour
        pass

    try:
        moved = 0
        failed = 0
        for item in src.iterdir():
            target = dest / item.name
            # A link is never opened: its content belongs to another folder.
            if item.is_dir() and not _is_link(item) and target.is_dir():
                sub = await _merge_subfolder(item, target, claimed)
                moved += sub.get("moved", 0)
                if sub.get("error") not in (None, "merge_kept_same_names"):
                    failed += 1
                    logger.error(
                        "[MERGE] sub-merge failed %s → %s: %s",
                        item, target, sub.get("error"),
                    )
            elif _name_taken(target):
                logger.warning("[MERGE] Name already taken, left in place: %s", item)
            else:
                try:
                    await _fast_move(str(item), str(target), with_neighbours=True)
                    moved += 1
                except MoveStopped as stopped:
                    # A name taken meanwhile is no failure: the file stays in the source.
                    failed += stopped.code != "destination_exists"
                    logger.warning("[MERGE] Stopped (%s): %s → %s", stopped.code, item, target)
                except Exception as e:
                    failed += 1
                    logger.error("[MERGE] mv failed %s → %s: %s", item, target, e)

        # Delete the source ONLY if everything was moved successfully.
        if failed > 0:
            logger.error(
                "[MERGE] %s failure(s) — source kept: %s", failed, src_path,
            )
            return {"error": "partial_merge_failed", "moved": moved, "failed": failed}
        # Read again rather than counted: a file that landed here while the
        # others were moving must not go away with the folder either.
        if not await _remove_emptied(src):
            return {"error": "merge_kept_same_names", "moved": moved}

        logger.info(
            "[MERGE] %s items merged from %s → %s", moved, src_path, dest_path,
        )
        return {"success": True, "moved": moved}

    except Exception:
        logger.exception("[MERGE] Failed: src=%s dest=%s", src_path, dest_path)
        return {"error": "merge_failed"}


async def _change_capitals(src: Path, dest: Path) -> None:
    """Give a name that only differs by its capitals, where a disk takes the two for one: by another name on the way,
    one that can be seen, should it stop there."""
    names = _visible_names(src, folder=await asyncio.to_thread(src.is_dir), marked=True)
    aside = next(name for name in names if not _name_taken(name))
    await _fast_move(str(src), str(aside))
    try:
        await _fast_move(str(aside), str(dest))
    except Exception:
        await _fast_move(str(aside), str(src))
        raise


async def apply_rename(old_path: str, new_name: str, merge: bool = False) -> dict:
    """Rename a file, a folder or a link. A folder joins the one that has the name already
    when ``merge`` says that the user agreed to it."""
    src = _entry_within_media_roots(old_path)
    if src is None or _must_stay(src):
        logger.error("[RENAME] Containment rejected: old=%s", old_path)
        return {"error": "path_not_allowed"}

    name_err = _validate_name(new_name)
    if name_err:
        return {"error": name_err}
    new_name = sanitize_filename(new_name)
    # Re-validate after sanitisation: a name of only strippable chars ("<>",
    # "***", ",") collapses to "" (or "..," to ".."), making dest == src.parent
    # and silently merging+deleting the folder into its parent. Fail closed.
    name_err = _validate_name(new_name)
    if name_err:
        logger.warning("[RENAME] Name rejected after sanitisation: old=%s", old_path)
        return {"error": name_err}

    if not _name_taken(src):
        logger.error("[RENAME] File or directory not found: %s", old_path)
        return {"error": "file_or_directory_not_found"}

    # ``dest`` is built from ``src`` (already sanitised by the helper) and
    # ``new_name`` (validated by ``_validate_name`` + sanitised by
    # ``sanitize_filename``). Fed back through the realpath+prefix barrier all the
    # same: something of that name may lead out of the roots or to the backups.
    dest = _entry_within_media_roots(str(src.parent / new_name))
    if dest is None or is_in_trash(dest):
        logger.error("[RENAME] Containment rejected dest: old=%s new=%s", old_path, new_name)
        return {"error": "path_not_allowed"}

    # SAFETY: never merge/delete when src and dest are the SAME path. Renaming
    # a folder to its own name used to trigger _merge_folder_into(src=dest)
    # which no-op'd then deleted the only copy on disk.
    if src == dest and src.name == new_name:
        logger.info("[RENAME] Skipped no-op rename: %s → %s", old_path, new_name)
        return {"success": True, "new_path": old_path, "noop": True}

    # No await between these checks and the claim: the look at ``dest`` and the
    # rename must not let another operation take the name in between (TOCTOU,
    # CWE-367).
    if is_claimed(dest):
        return {"error": "destination_exists"}
    # When a link has the name, a merge fills the folder it leads to.
    places = (src, dest, dest.resolve())
    if in_use(*places):
        return {"error": "item_busy"}
    try:
        with claim(*places):
            if src.name.casefold() == new_name.casefold() and dest.exists() and dest.samefile(src):
                # Windows gave ``dest`` the capitals of what is there already.
                renamed = dest.with_name(new_name)
                await _change_capitals(src, renamed)
                return {"success": True, "new_path": str(renamed)}
            if dest.exists():
                # Even if dest.exists() is true, reject the merge when
                # dest points to the same inode as src.
                try:
                    if dest.samefile(src):
                        logger.warning(
                            "[RENAME] Refused self-merge — dest is the same file as src: %s",
                            old_path,
                        )
                        return {"error": "self_merge_refused"}
                except Exception:  # noqa: S110 -- intentional best-effort fallback, silently degrades to default behaviour
                    pass
                if src.is_dir() and not _is_link(src) and dest.is_dir():
                    # Nothing takes two merged folders apart again: only on request.
                    if not merge:
                        return {
                            "error": "merge_not_agreed",
                            "source_path": str(src),
                            "existing_path": str(dest),
                            "filled_path": str(places[-1]),  # another folder when a link has the name
                        }
                    merge_result = await _merge_folder_into(str(src), str(dest), places)
                    if merge_result.get("success"):
                        logger.info("[RENAME] Merge succeeded: %s → %s", old_path, dest)
                        return {"success": True, "new_path": str(dest), "merged": True}
                    if merge_result.get("error") == "merge_kept_same_names":
                        return {"error": "merge_kept_same_names"}
                    logger.error(
                        "[RENAME] Destination exists, merge failed: old=%s new=%s sub_error=%s",
                        old_path, new_name, merge_result.get("error"),
                    )
                    return {"error": "destination_exists_merge_failed", "merge_error": merge_result.get("error")}
                else:
                    logger.warning("[RENAME] Destination exists: old=%s new=%s", old_path, new_name)
                    return {"error": "destination_exists"}

            await _fast_move(str(src), str(dest))
            return {"success": True, "new_path": str(dest)}

    except MoveStopped as stopped:
        logger.warning("[RENAME] Stopped (%s): old=%s new=%s", stopped.code, old_path, new_name)
        return {"error": stopped.code}
    except Exception:
        logger.exception("[RENAME] Failed: old=%s new=%s", old_path, new_name)
        return {"error": "rename_failed"}


async def apply_rename_batch(items: list[dict], cat: str = "") -> list[dict]:
    if not items:
        return []

    def make_absolute(path: str, cat: str = "") -> str:
        if path.startswith("/"):
            return path
        if cat and cat in MEDIA_FOLDERS:
            return str(Path(MEDIA_FOLDERS[cat]) / path.strip("/\\"))
        logger.error("[RENAME] Unable to resolve relative path: %s", path)
        return path

    results = []
    for item in items:
        abs_path = make_absolute(item["old_path"], cat)

        err = _validate_path(abs_path)
        if err:
            results.append({"old_path": item["old_path"], "error": err})
            continue

        name_err = _validate_name(item["new_name"])
        if name_err:
            results.append({"old_path": item["old_path"], "error": name_err})
            continue

        clean_name = sanitize_filename(item["new_name"])
        r = await apply_rename(abs_path, clean_name, merge=item.get("merge", False))
        r["old_path"] = item["old_path"]
        results.append(r)

    return results


def preview_rename(old_path: str, new_name: str) -> dict:
    """Format-only preview of the rename target.

    INTENTIONALLY performs no path/name validation: this is a pure display
    helper that never touches the filesystem. ``apply_rename`` revalidates
    (``_validate_name`` + ``sanitize_filename`` + containment) before any real
    operation, so a preview may legitimately show a target the rename would
    later reject.
    """
    parts    = old_path.rsplit("/", 1)
    parent   = parts[0] if len(parts) > 1 else ""
    new_path = f"{parent}/{new_name}"
    return {
        "old_name": old_path.split("/")[-1],
        "new_name": new_name,
        "old_path": old_path,
        "new_path": new_path,
    }
