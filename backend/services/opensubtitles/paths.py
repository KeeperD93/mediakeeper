"""Path resolution & validation, management of external subtitle files."""
import asyncio
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from constants.subtitle_errors import PATH_OUTSIDE_ZONES
from services.emby.paths import path_names
from services.media_manager._paths import _entry_within_media_roots
from services.path_config import get_configured_path_roots, get_existing_media_path_roots, is_path_within_backup_dir

from ._constants import logger, _SUBTITLE_FILE_EXTENSIONS
from ._lang import short_lang


# What removing tracks made of a file, by the path and the size the media server says:
# it says the size of before until it has read the file again.
_rewritten: dict[tuple[str, int], int] = {}


def note_rewritten(emby_path: str, said: int, size: int) -> None:
    """A file of the library was written again here, and has this size now."""
    _rewritten[emby_path.strip(), said] = size


def sizes_for(emby_path: str, said: int) -> set[int]:
    """The sizes the file may have here when the media server says ``said``, none when it says nothing."""
    return {said, _rewritten.get((emby_path.strip(), said), said)} if said else set()


async def _get_local_path_roots(db: AsyncSession | None) -> list[Path]:
    folders: list[str | None] = []
    if db is not None:
        try:
            from services.media_manager import get_categories

            folders = [category.get("path") for category in await get_categories(db)]
        except Exception as exc:
            logger.debug("[opensubtitles] Unable to read media categories: %s", exc)
    # They are looked at on their disks: a share that froze would hold the whole program.
    return await asyncio.to_thread(_roots_there, folders)


def _roots_there(folders: list[str | None]) -> list[Path]:
    roots: list[Path] = []
    seen: set[str] = set()

    def _add_root(raw_path: str | Path | None):
        if not raw_path:
            return
        try:
            resolved = Path(raw_path).expanduser().resolve(strict=False)
        except (ValueError, OSError, RuntimeError):
            return
        if not resolved.exists() or not resolved.is_dir():
            return
        # Refuse to resolve media files through the backup zone: a backup root
        # configured as a media path root, or a category accidentally pointing
        # at a backup directory, must not become a search base for media
        # resolution.
        if is_path_within_backup_dir(resolved):
            return
        key = str(resolved)
        if key in seen:
            return
        seen.add(key)
        roots.append(resolved)

    for folder in [*get_existing_media_path_roots(), *folders, "/media", "/mnt", "/data/media", "/volume1/medias"]:
        _add_root(folder)

    return roots


def _common_tail(a: tuple[str, ...], b: tuple[str, ...]) -> int:
    """How many names two paths share, counted from the file."""
    count = 0
    for left, right in zip(reversed(a), reversed(b), strict=False):
        if left != right:
            break
        count += 1
    return count


def _place(path: Path) -> Path:
    """Where a file is, under its own name: the subtitles of a link are beside it, not beside the original."""
    return path.parent.resolve(strict=False) / path.name


async def _resolve_local_path(
    db: AsyncSession | None, emby_path: str, roots: list[Path] | None = None, *, size: int,
) -> str:
    """Translate an Emby path to the local path accessible inside the container.

    Two libraries may hold the same folder and file names: the file that shares
    the longest end of path with Emby's is taken, and none when two share as much.
    A link is given as itself: resolve it before replacing what it leads to.

    ``size``: what the media server says of the file, 0 when it says nothing. Names
    are not enough to write in it, beside it, or to show its tracks: the library in
    HD bears those of the one in 4K, which may not be mounted here. Found at another
    path than Emby's, the file must be of that size.

    Returns an empty string when no candidate inside the configured media
    roots matches the Emby path. Callers must treat ``""`` as a refusal
    and not feed it to downstream consumers (ffprobe, unlink…). ``roots`` may
    be passed in to reuse an already-resolved list (avoids a duplicate query).
    """
    raw_path = (emby_path or "").strip()
    if not raw_path:
        return ""
    if roots is None:
        roots = await _get_local_path_roots(db)
    return await asyncio.to_thread(_find_locally, raw_path, roots, size)


def _find_locally(raw_path: str, roots: list[Path], size: int) -> str:
    parts = path_names(raw_path)
    if ".." in parts:  # Would lead out of the media roots.
        logger.warning("[opensubtitles] Path refused: %r", raw_path)
        return ""

    resolved_input: Path | None
    try:
        resolved_input = Path(raw_path).expanduser().resolve(strict=False)
    except (ValueError, OSError, RuntimeError):
        # ``Path(raw_path)`` keeps the NUL byte; ``.exists()`` below would
        # re-raise on POSIX, so we skip the fast-path entirely.
        resolved_input = None

    def _within_roots(candidate: Path) -> bool:
        return any(candidate == r or r in candidate.parents for r in roots)

    # Defence in depth: an Emby path that already exists at the same
    # absolute location inside this container is only trustworthy when
    # it sits under one of the configured media roots. Otherwise a
    # compromised Emby (or a shared mount tree) could feed arbitrary
    # readable files (``/etc/passwd``, ``/proc/*``, secrets in
    # ``/data``) to downstream consumers.
    if (
        resolved_input is not None
        and resolved_input.exists()
        and not is_path_within_backup_dir(resolved_input)
        and _within_roots(resolved_input)
    ):
        return str(_place(Path(raw_path).expanduser()))

    # By real file: two names of one file are no doubt.
    found: dict[Path, int] = {}
    places: dict[Path, Path] = {}
    for root in roots:
        for i in range(1, len(parts)):
            try:
                named = root.joinpath(*parts[i:])
                candidate = named.resolve(strict=False)
            except (ValueError, OSError, RuntimeError):
                continue
            if not candidate.exists():
                continue
            # Defence in depth: even if the root passed the filter, refuse to
            # return a candidate that ended up inside the backup zone.
            if is_path_within_backup_dir(candidate):
                continue
            shared = _common_tail(parts, named.parts)
            if shared > found.get(candidate, 0):
                found[candidate], places[candidate] = shared, _place(named)

    closest = [path for path, shared in found.items() if shared == max(found.values())]
    if closest:
        sizes = sizes_for(raw_path, size)
        alike, closest = closest, [path for path in closest if path.stat().st_size in sizes]
        if not closest:
            logger.warning("[opensubtitles] Not the size of %s (%s), none taken: %s", raw_path, size, alike)
            return ""
        # The library can bear another name here, and a copy of it the one Emby gives: the closest is then the copy.
        closest = [path for path, shared in found.items() if path in closest or shared > 1 and path.stat().st_size in sizes]
        # Two hard links are one file: it is given under the name nearest to Emby's.
        if len({(path.stat().st_dev, path.stat().st_ino) for path in closest}) == 1:
            closest = [max(closest, key=found.__getitem__)]
    if len(closest) == 1:
        return str(places[closest[0]])
    if closest:
        logger.warning("[opensubtitles] Several files could be %s, none taken: %s", raw_path, closest)
    else:
        logger.warning("[opensubtitles] Path not resolved locally: %s", raw_path)
    return ""


def _empty_existing_payload(file_path: str = "", analysis_source: str = "none") -> dict:
    return {
        "streams": [],
        "audio_streams": [],
        "file_path": file_path,
        "analysis_source": analysis_source,
    }


def _normalize_path_validation_error(path_error: str) -> str:
    if path_error == "file_type_not_allowed":
        return "File type not allowed"
    return path_error


def subtitle_beside(video: str, language: str) -> str:
    """Where the subtitle of a local video goes: in its folder, under its name."""
    return str(Path(video).with_suffix(f".{short_lang(language)}.srt"))


def suggest_subtitle_path(media_path: str, language: str) -> str:
    """Compute the subtitle path from the media file (Emby path).
    Example: movie.mkv -> movie.fr.srt
    The returned path must be visible inside the container via the Docker volumes."""
    p = Path(media_path)
    return str(p.with_suffix(f".{short_lang(language)[:2]}.srt"))


def delete_external_subtitle(filepath: str) -> dict:
    """Delete a subtitle file of a media folder, or the link that leads to one."""
    # Not the folders of the media manager: a library may be in none of them.
    entry = _entry_within_media_roots(filepath, get_configured_path_roots())
    if entry is None:
        return {"error": PATH_OUTSIDE_ZONES}
    if entry.suffix.lower() not in _SUBTITLE_FILE_EXTENSIONS:
        return {"error": _normalize_path_validation_error("file_type_not_allowed")}
    try:
        entry.unlink()
    except FileNotFoundError:
        return {"error": "path_not_found"}
    except OSError:
        logger.exception("[opensubtitles] Delete external subtitle failed")
        return {"error": "delete_failed"}
    logger.info("[opensubtitles] Deleted subtitle: %s", entry)
    return {"success": True}
