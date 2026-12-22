"""Service Media Manager — manage media files via the local filesystem.

Package split into focused, single-responsibility modules (target <= 300 lines each).

Media folders are exposed to the container via Docker volumes. Paths are
configured either through the MEDIA_* environment variables or through the
categories saved in the database.
"""
from ._paths import (  # noqa: F401 -- cross-module re-exports consumed by api/media/* and tests
    VIDEO_EXTENSIONS,
    _ensure_within_media_roots,
    _entry_within_media_roots,
    _is_allowed_path,
    _sanitize_name,
    _validate_name,
    _validate_path,
)
from ._scratch import clear_interrupted_copies
from .categories import MEDIA_FOLDERS, get_categories, load_categories, save_categories
from .files import count_files, list_files
from .move import (
    check_move_conflicts,
    create_folders_batch,
    delete_file,
    move_file,
    move_file_overwrite,
)
from .naming import (
    build_episode_name,
    build_movie_name,
    build_season_folder_name,
    build_series_folder_name,
    format_size,
    sanitize_filename,
)
from .release_tags import DEFAULT_TAGS as DEFAULT_RELEASE_TAGS
from .release_tags import get_tags as get_release_tags
from .release_tags import reset_tags as reset_release_tags
from .release_tags import set_tags as set_release_tags
from .rename import apply_rename, apply_rename_batch, preview_rename

__all__ = [
    "MEDIA_FOLDERS",
    "VIDEO_EXTENSIONS",
    "apply_rename",
    "apply_rename_batch",
    "build_episode_name",
    "build_movie_name",
    "build_season_folder_name",
    "build_series_folder_name",
    "check_move_conflicts",
    "clear_interrupted_copies",
    "count_files",
    "create_folders_batch",
    "delete_file",
    "DEFAULT_RELEASE_TAGS",
    "format_size",
    "get_categories",
    "get_release_tags",
    "list_files",
    "load_categories",
    "move_file",
    "move_file_overwrite",
    "preview_rename",
    "reset_release_tags",
    "sanitize_filename",
    "save_categories",
    "set_release_tags",
]
