"""A network share or a USB drive mounted on the folder of the logs or of the backups refuses a
change of owner. That must not keep the application from starting: it says so when it cannot write
there, and goes on."""
import re
from pathlib import Path

import pytest

from tests._git_sandbox import run_script

ENTRYPOINT = Path(__file__).resolve().parents[2] / "entrypoint.sh"
MOUNTED_APART = re.compile(r"/data/(logs|backups)\b|\$PG_LOG|\$folder")

REFUSES = '#!/bin/bash\necho "chown: Operation not permitted" >&2\nexit 1\n'
# In place of "su", which asks whether the account of the application can write in a folder.
SU = '#!/bin/bash\ncase "$*" in *"test -w $READ_ONLY"*) exit 1 ;; esac\n'


def _play(tmp_path: Path, step: str, read_only: str) -> list[str]:
    """What these lines of the script print, where the change of owner is refused."""
    head = '#!/bin/bash\nset -e\nPATH="$PWD:$PATH"\nid() { echo 1000; }\n'
    files = {"chown": REFUSES, "su": SU, "step.sh": f"{head}{step}\n", "run.sh": "exec bash ./step.sh > said\n"}
    for name, text in files.items():
        (tmp_path / name).write_text(text, encoding="utf-8", newline="\n")
        (tmp_path / name).chmod(0o755)
    assert run_script(tmp_path, tmp_path / "run.sh", READ_ONLY=read_only).returncode == 0
    return (tmp_path / "said").read_text(encoding="utf-8").splitlines()


def _start(tmp_path: Path, read_only: str) -> list[str]:
    script = ENTRYPOINT.read_text(encoding="utf-8")
    step = script.split("\n# Logs and backups dir permissions", 1)[1].split("\n# 4b.", 1)[0]
    return _play(tmp_path, f"#{step}\necho started", read_only)


@pytest.mark.parametrize("read_only", ["/data/logs", "/data/backups"])
def test_it_starts_and_names_the_folder_it_cannot_write_in(tmp_path, read_only):
    warning, started = _start(tmp_path, read_only)

    assert f"cannot write in {read_only}: give UID 1000" in warning
    assert started == "started"


def test_it_says_nothing_of_a_folder_it_can_write_in(tmp_path):
    assert _start(tmp_path, "/nowhere") == ["started"]


@pytest.mark.parametrize(("read_only", "where"), [("./logs/postgresql.log", "./pg/postgresql.log"), ("/nowhere", "./logs/postgresql.log")])
def test_postgresql_writes_its_log_where_it_can(tmp_path, read_only, where):
    """It does not start without one."""
    (tmp_path / "logs").mkdir()
    script = ENTRYPOINT.read_text(encoding="utf-8")
    step = "choose_pg_log() {" + script.split("\nchoose_pg_log() {", 1)[1].split("\n}\n", 1)[0] + "\n}\n"

    said = _play(tmp_path, f'PG_DATA=./pg\nPG_LOG=./logs/postgresql.log\n{step}choose_pg_log\necho "$PG_LOG"', read_only)

    assert said == [where]


def test_postgresql_never_starts_before_its_log_has_a_place():
    lines = [line.strip() for line in ENTRYPOINT.read_text(encoding="utf-8").splitlines()]
    starts = [i for i, line in enumerate(lines) if "pg_ctl" in line and " start " in line]

    assert len(starts) == 2
    assert all("choose_pg_log" in lines[i - 2 : i] for i in starts)


def test_no_change_of_owner_there_stops_the_start():
    lines = [line.strip() for line in ENTRYPOINT.read_text(encoding="utf-8").splitlines()]
    changes = [line for line in lines if re.match(r"chown\b", line) and MOUNTED_APART.search(line)]

    assert changes
    assert [line for line in changes if not line.endswith("|| true")] == []
