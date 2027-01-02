"""Path validation and name sanitisation."""
import os
import re
from pathlib import Path

from constants.video_files import LISTED_SUFFIXES

from ._io import _is_link
from .categories import MEDIA_FOLDERS
from services.path_config import (
    get_configured_path_roots,
    holds_backup_dir,
    is_path_within_backup_dir,
    validate_path_in_roots,
)

VIDEO_EXTENSIONS = LISTED_SUFFIXES


def _media_roots() -> list[Path]:
    roots: list[Path] = []
    seen: set[str] = set()

    def _add(path: str | Path | None) -> None:
        if not path:
            return
        try:
            resolved = Path(path).expanduser().resolve(strict=False)
        except (ValueError, OSError, RuntimeError):
            return
        key = str(resolved)
        if key in seen:
            return
        seen.add(key)
        roots.append(resolved)

    for base in MEDIA_FOLDERS.values():
        _add(base)
    if not roots:
        for root in get_configured_path_roots():
            _add(root)
    return roots


def _is_allowed_path(path: str) -> bool:
    """Check that a path lives under an allowed media folder without traversal.

    Also rejects anything that resolves into the backup zone, even when the
    backup directory legitimately lives inside a media root: media-manager
    must never be a vector to read or mutate backup files.
    """
    resolved, error = validate_path_in_roots(
        path,
        allow_missing=True,
        roots=_media_roots(),
        label="Media path",
    )
    if error is not None:
        return False
    if resolved is not None and is_path_within_backup_dir(resolved):
        return False
    return True


def _ensure_within_media_roots(path: str, roots: list[Path] | None = None) -> Path | None:
    """Return the resolved ``Path`` if it lives under a configured media root, else ``None``.

    Containment is ``os.path.realpath`` + a ``startswith(root + os.sep)`` prefix
    check (the root itself is handed back as configured), kept in the string
    domain before the final ``Path()``. CodeQL recognises this as a barrier
    guard for ``py/path-injection``: ``realpath`` is an annotated normaliser and
    the prefix check is the last operation, so no sink survives — including the
    helper's own entry point (no ``Path(input)`` before the guard). This unifies
    the idiom with ``_confine_browse_path``; ``os.path.commonpath`` is not a
    reliable sanitiser and is no longer used.

    Backup-zone exclusion is enforced first: even when the backup directory
    lives under a legitimate media root, paths inside it are refused —
    media-manager must never be a vector to read or mutate backup files.

    ``roots`` replaces the media folders for a caller that has its own: an empty
    list allows nothing, and the backups stay out whatever it holds.

    **Caller contract** — to keep the taint flow broken, callers MUST use the
    returned ``Path`` for every downstream filesystem operation (``exists``,
    ``is_dir``, ``samefile``, ``resolve``, ``rename``, ``iterdir``, ``unlink``,
    etc.) rather than reconstructing a new ``Path(input_string)``.
    """
    try:
        resolved = os.path.realpath(os.path.expanduser(path))
    except (ValueError, OSError, RuntimeError):
        return None
    if is_path_within_backup_dir(resolved):
        return None
    for root in _media_roots() if roots is None else roots:
        try:
            root_real = os.path.realpath(str(root))
        except (ValueError, OSError, RuntimeError):
            continue
        # Two tests, never one ``or``: past an equality, CodeQL still sees the
        # path that was asked for, where only the prefix check clears it.
        if resolved == root_real:
            return Path(root_real)
        if resolved.startswith(root_real + os.sep):
            return Path(resolved)
    return None


def _entry_within_media_roots(path: str, roots: list[Path] | None = None) -> Path | None:
    """Same barrier, for what gets moved, renamed or deleted: a link stands for itself.

    Everything ``_ensure_within_media_roots`` refuses is refused here first,
    what a link leads to included. The place of the entry then goes through a
    barrier of its own: the folders above it are resolved, its name is not, and
    it must be inside a media root, never the root itself, nor among the backups.

    ``roots`` and **Caller contract** — same as above: only the returned ``Path`` is used.
    """
    resolved = _ensure_within_media_roots(path, roots)
    if resolved is None:
        return None
    parent, name = os.path.split(os.path.expanduser(path).rstrip("/" + os.sep))
    if name in {"", os.curdir, os.pardir}:  # names a folder through what it holds
        return None
    entry = os.path.normpath(os.path.join(os.path.realpath(parent), name))
    for root in _media_roots() if roots is None else roots:
        if entry.startswith(os.path.realpath(str(root)) + os.sep):
            place = Path(entry)
            if is_path_within_backup_dir(place.parent):
                return None
            return place if _is_link(place) else resolved
    return None


def _must_stay(entry: Path) -> bool:
    """Whether a media folder or the backups are this very entry, or somewhere inside it."""
    return holds_backup_dir(entry) or any(entry == root or entry in root.parents for root in _media_roots())


def _validate_path(path: str) -> str | None:
    """Validate a path. Return an error code or None if valid.

    All ``path_outside_configured_zones`` / ``invalid_path`` /
    ``no_roots_configured`` outcomes — and any path that lands in the backup
    zone — are normalised to the user-facing code ``path_not_allowed`` so
    callers do not leak filesystem details to API responses.
    """
    resolved, error = validate_path_in_roots(
        path,
        allow_missing=True,
        roots=_media_roots(),
        label="Media path",
    )
    if error in {"invalid_path", "path_outside_configured_zones", "no_roots_configured"}:
        return "path_not_allowed"
    if error:
        return error
    if resolved is not None and is_path_within_backup_dir(resolved):
        return "path_not_allowed"
    return None


def _sanitize_name(name: str) -> str:
    """Sanitise a file/folder name.

    Linear-time rewrite of the previous ``re.sub(r'\\s*:\\s*', ...)`` +
    ``re.sub(r'\\s{2,}', ...)`` combo, which CodeQL flagged as
    polynomial-degree (py/polynomial-redos #143). The ``\\s*X\\s*`` greedy
    pattern is O(n²) on inputs made of unmatched whitespace; ``split``
    + ``join`` is O(n) with the same effective output for well-formed
    inputs. As a side benefit, isolated tabs/newlines in filenames
    (which are anomalous and break shell scripts / display) are now
    normalised to single spaces.
    """
    name = name.replace('/', ' ').replace('\\', ' ').replace(',', '')
    name = re.sub(r'[<>"|?*]', '', name)
    if ':' in name:
        name = ' - '.join(part.strip() for part in name.split(':'))
    return ' '.join(name.split())


def _validate_name(name: str) -> str | None:
    """Validate a file name. Return an error code or None if valid."""
    stripped = name.strip() if name else ""
    if not stripped:
        return "empty_name"
    if '/' in name or '\\' in name:
        return "name_not_allowed"
    # Reject names made only of dots/spaces ('.', '..', '...', '. .'): on Windows
    # the FS strips trailing dots/spaces, so such a name resolves to the parent
    # directory (a merge-into-parent + delete vector). Titles that merely contain
    # an ellipsis keep real text and pass ("Fontaine...mkv".rstrip('. ') is text).
    if not stripped.rstrip('. '):
        return "name_not_allowed"
    return None
