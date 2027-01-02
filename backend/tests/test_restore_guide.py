"""The commands of the restore guide, played as they are written there: what they refuse leaves the
database as it was, and an older dump takes the place of a newer database."""
import asyncio
import re
import subprocess
import zipfile
from pathlib import Path

import pytest
from sqlalchemy import make_url, text

from tests._migration_helpers import BACKEND_ROOT
from tests._postgres_database import POSTGRES, needs_postgres
from tests._real_tools import needs_tools

GUIDE = BACKEND_ROOT.parent / "docs/operations/backup-restore.md"
ARCHIVE = "mediakeeper_backup_YYYYMMDD_HHMMSS.zip"
# As pg_dump writes them.
OLDER = """
DROP TABLE IF EXISTS public.alembic_version;
CREATE TABLE public.alembic_version (version_num character varying(64) NOT NULL);
COPY public.alembic_version (version_num) FROM stdin;
005_scheduler_tasks
\\.
CREATE TABLE public.users (id integer NOT NULL);
COPY public.users (id) FROM stdin;
1
2
\\.
"""
END = "--\n-- PostgreSQL database dump complete\n--\n"


class Host:
    """The computer of the operator, in a folder: ``container`` holds what the guide puts in the container."""

    def __init__(self, folder: Path, url: str = "") -> None:
        self.folder, self.url = folder, url
        self.container = folder / "container"
        self.container.mkdir()
        part = GUIDE.read_text(encoding="utf-8").split("### 5.2 ")[1].split("### 5.3 ")[0]
        self.check, _, self.replay, _ = re.findall(r"```bash\n(.*?)```", part, re.DOTALL)

    def play(self, block: str) -> subprocess.CompletedProcess[str]:
        container = self.container.as_posix()
        for written, played in (
            (r"docker cp (\S+) mediakeeper:", r"cp \1 "),
            (r"docker restart mediakeeper", f"touch '{container}/restarted'"),
            (r"docker exec mediakeeper ", ""),
            (r"-U mediakeeper -d mediakeeper_db", f"-d '{self.url}'"),
            (r"(?<![\w.])/(?:restore|data)\b", container),
            (r"/app/backend/alembic", (BACKEND_ROOT / "alembic").as_posix()),
        ):
            block = re.sub(written, played, block)
        assert "docker" not in block
        return subprocess.run(
            ["sh", "-c", block], cwd=self.folder, capture_output=True, encoding="utf-8", timeout=60, check=False,
        )

    def archive(self, dump: str) -> Path:
        path = self.folder / ARCHIVE
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr("pg_dump.sql", dump)
            zf.writestr("secrets/.encryption_key", "the key of the backup")
        return path


@needs_tools("awk", "sh", "unzip")
def test_a_damaged_archive_never_reaches_the_container(tmp_path):
    host = Host(tmp_path)
    archive = host.archive(OLDER + END)
    assert "2 accounts in this backup" in host.play(host.check).stdout
    assert (host.container / "pg_dump.sql").exists()

    damaged = bytearray(archive.read_bytes())
    damaged[damaged.find(b"scheduler_tasks")] ^= 0xFF
    archive.write_bytes(damaged)

    assert "accounts" not in host.play(host.check).stdout
    assert not (host.container / "pg_dump.sql").exists(), "the one of the try before would be replayed"


async def _tables(db) -> set[str]:
    """Read by the session of the test: a database none opened is handed as it is to the next one."""
    names = set(await db.scalars(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")))
    await db.close()  # The guide stops the application first.
    return names


@pytest.fixture
def host(tmp_path):
    url = make_url(POSTGRES.url).set(drivername="postgresql").render_as_string(hide_password=False)
    return Host(tmp_path, url)


@needs_postgres
@needs_tools("awk", "grep", "psql", "sed", "sh", "unzip")
async def test_an_older_dump_takes_the_place_of_all_there_was(db_session, host):
    held = await _tables(db_session)
    assert len(held) > 50

    async def restore(dump: str) -> subprocess.CompletedProcess[str]:
        host.archive(dump)
        await asyncio.to_thread(host.play, host.check)
        return await asyncio.to_thread(host.play, host.replay)

    newer = OLDER.replace("005_scheduler_tasks", "999_from_a_later_version")
    for refused in ("", OLDER, OLDER + "NOT A STATEMENT;\n" + END, newer + END):
        answer = await restore(refused)
        assert answer.returncode != 0
        assert await _tables(db_session) == held, "an empty, cut, faulty or newer dump must change nothing"
    assert "does not know the database of this backup" in answer.stdout
    assert not (host.container / ".encryption_key").exists()

    assert (await restore(OLDER + END)).returncode == 0
    assert await _tables(db_session) == {"alembic_version", "users"}, "a newer table left behind stops the next start"
    assert (host.container / ".encryption_key").read_text(encoding="utf-8") == "the key of the backup"
    assert (host.container / "restarted").exists()
