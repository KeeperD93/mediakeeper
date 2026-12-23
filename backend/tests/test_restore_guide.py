"""The command of the restore guide, played as it is written there: an older dump on a newer database."""
import asyncio
import re
import shlex
import subprocess
from pathlib import Path

from sqlalchemy import make_url, text

from tests._postgres_database import POSTGRES, needs_postgres
from tests._real_tools import needs_tools

pytestmark = [needs_postgres, needs_tools("psql")]

GUIDE = Path(__file__).resolve().parents[2] / "docs/operations/backup-restore.md"
DUMP = "/restore/pg_dump.sql"
OLDER = """
DROP TABLE IF EXISTS public.alembic_version;
CREATE TABLE public.alembic_version (version_num character varying(64) NOT NULL);
INSERT INTO public.alembic_version VALUES ('older');
CREATE TABLE public.users (id integer NOT NULL);
"""


def _arguments(dump: Path) -> list[str]:
    """What the guide gives psql after the name of the database, the dump being this one."""
    [command] = re.findall(r"docker exec mediakeeper psql (?:.*\\\n)+.*" + re.escape(DUMP), GUIDE.read_text(encoding="utf-8"))
    words = shlex.split(command.replace("\\\n", " "))
    return [str(dump) if word == DUMP else word for word in words[words.index("mediakeeper_db") + 1:]]


async def _tables(db) -> set[str]:
    """Read by the session of the test: a database none opened is handed as it is to the next one."""
    names = set(await db.scalars(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")))
    await db.close()  # The guide stops the application first.
    return names


def _replay(url: str, dump: Path) -> int:
    return subprocess.run(["psql", "-d", url, *_arguments(dump)], capture_output=True, timeout=60, check=False).returncode


async def test_an_older_dump_takes_the_place_of_all_there_was(db_session, tmp_path):
    url = make_url(POSTGRES.url).set(drivername="postgresql").render_as_string(hide_password=False)
    dump, held = tmp_path / "pg_dump.sql", await _tables(db_session)
    assert len(held) > 50

    dump.write_text(OLDER + "NOT A STATEMENT;\n", encoding="utf-8")
    assert await asyncio.to_thread(_replay, url, dump) != 0
    assert await _tables(db_session) == held, "a dump that breaks off must change nothing"

    dump.write_text(OLDER, encoding="utf-8")
    assert await asyncio.to_thread(_replay, url, dump) == 0
    assert await _tables(db_session) == {"alembic_version", "users"}, "a newer table left behind stops the next start"
