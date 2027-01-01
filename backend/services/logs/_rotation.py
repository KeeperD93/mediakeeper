"""Weekly rotation + cleanup of old archived files."""
from datetime import datetime, timezone

from core.datetimes import assume_utc

from ._config import (
    EMBY_LOG,
    LOG_DIR,
    MAX_LOG_BYTES,
    MAX_LOG_FILES,
    MAX_LOG_LINES,
    MEDIAKEEPER_LOG,
    ensure_log_dir,
    logger,
)


def _cleanup_old_log_files(base_name: str):
    """Let go of the oldest files put away, beyond ``MAX_LOG_FILES`` with the one being written."""
    ensure_log_dir()
    archives = sorted(
        [f for f in LOG_DIR.iterdir() if f.is_file() and f.name.startswith(base_name + "_") and f.suffix == ".txt"],
        key=lambda f: f.stat().st_mtime,
        reverse=True,
    )
    for old_file in archives[MAX_LOG_FILES - 1:]:
        try:
            old_file.unlink()
            logger.info("Old log deleted : %s", old_file.name)
        except Exception as e:
            logger.error("Error deletion %s: %s", old_file.name, e)


def rotate_logs_if_needed():
    """
    Put away each file that is a week old, too big or too long, under the first and the last
    day it holds, and begin another. Called at startup and periodically.
    """
    ensure_log_dir()
    now = datetime.now(timezone.utc)

    for active_name in [MEDIAKEEPER_LOG, EMBY_LOG]:
        filepath = LOG_DIR / active_name
        if not filepath.is_file():
            continue

        stat = filepath.stat()
        created = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)

        marker_path = LOG_DIR / f".{active_name}.start"
        if marker_path.is_file():
            try:
                start_date = assume_utc(datetime.fromisoformat(marker_path.read_text().strip()))
            except Exception:
                start_date = created
        else:
            start_date = created

        age_days = (now - start_date).days
        needs_rotate = age_days >= 7

        # Before its lines are counted: that reads the whole file.
        if not needs_rotate and stat.st_size >= MAX_LOG_BYTES:
            needs_rotate = True
            logger.info("Rotation %s : %s bytes (max %s)", active_name, stat.st_size, MAX_LOG_BYTES)

        if not needs_rotate:
            try:
                with open(filepath, "r", encoding="utf-8", errors="replace") as f:
                    line_count = sum(1 for _ in f)
                if line_count >= MAX_LOG_LINES:
                    needs_rotate = True
                    logger.info("Rotation %s : %s lines (max %s)", active_name, line_count, MAX_LOG_LINES)
            except Exception:  # noqa: S110 -- intentional best-effort fallback, silently degrades to default behaviour
                pass

        if needs_rotate:
            base_name = active_name.replace(".txt", "")
            archive_name = f"{base_name}_{start_date.strftime('%Y-%m-%d')}_{now.strftime('%Y-%m-%d')}.txt"
            archive_path = LOG_DIR / archive_name

            counter = 1
            while archive_path.is_file():
                archive_name = f"{base_name}_{start_date.strftime('%Y-%m-%d')}_{now.strftime('%Y-%m-%d')}_{counter}.txt"
                archive_path = LOG_DIR / archive_name
                counter += 1

            try:
                filepath.rename(archive_path)
                logger.info("Log rotated : %s → %s", active_name, archive_name)
                _cleanup_old_log_files(base_name)
            except Exception as e:
                logger.error("Error rotation %s: %s", active_name, e)
                continue

            filepath.touch()
            marker_path.write_text(now.isoformat())
        elif not marker_path.is_file():
            marker_path.write_text(start_date.isoformat())
