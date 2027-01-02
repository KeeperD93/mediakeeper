"""Backup archives like the ones the backup service writes, for the tests of the clean-up."""
import json
import os
import time
import zipfile
from collections.abc import Collection
from pathlib import Path

from services.settings import set_settings_map

DATABASE_DUMP = "-- PostgreSQL database dump complete\n"


def write_archive(
    folder: Path,
    name: str,
    *,
    age_days: float = 0,
    failed: Collection[str] | None = (),
    database: bool = True,
    key: bool = False,
) -> Path:
    """``failed=None``: an archive made before the manifest listed the parts that failed; it
    said it held everything asked for, the database included, whether it did or not."""
    path = folder / f"mediakeeper_backup_{name}.zip"
    database = database and "pg_dump" not in (failed or ())
    manifest = {"version": "1.1", "label": "", "components": {"pg_dump": database or failed is None}}
    if failed is not None:
        manifest["failed"] = list(failed)
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("settings.json", "{}")
        if database:
            zf.writestr("pg_dump.sql", DATABASE_DUMP)
        if key:
            zf.writestr("secrets/.encryption_key", "A" * 43 + "=")
        zf.writestr("manifest.json", json.dumps(manifest))
    return aged(path, age_days)


def aged(path: Path, age_days: float) -> Path:
    if age_days:
        os.utime(path, (time.time() - age_days * 86400,) * 2)
    return path


def remaining(folder: Path) -> set[str]:
    """The names left in the folder, without what every backup name starts and ends with."""
    return {
        p.name.removeprefix("mediakeeper_backup_").removesuffix(".zip")
        for p in folder.glob("mediakeeper_backup_*.zip")
    }


async def keep_only(db, count: int) -> None:
    """The most recent ones alone, as many as said: without the box that keeps the last three complete ones."""
    await set_settings_map(db, {"backup.retention_days": str(-count), "backup.keep_last_complete": "false"})
