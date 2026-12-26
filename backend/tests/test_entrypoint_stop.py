"""The container stops as a whole: when the pages or the background tasks end by themselves, the
other one is asked to stop, then PostgreSQL, before Docker starts it all again.

The end of the script itself runs here, on programs that only write down what they are asked."""
from pathlib import Path

import pytest

from tests._git_sandbox import run_script

ENTRYPOINT = Path(__file__).resolve().parents[2] / "entrypoint.sh"

# In place of "su", which starts every program of the container.
SU = """#!/bin/bash
play() {
    if [ "$1" = "$DIES" ]; then sleep 0.3; exit "$CODE"; fi
    trap "echo $1 stopped >> trace; exit 0" TERM
    for _ in $(seq 100); do sleep 0.1; done
    echo "$1 never stopped" >> trace
}
case "$*" in
    *"pg_ctl"*"stop"*) echo "postgresql stopped" >> trace ;;
    *run_worker.py*) play tasks ;;
    *uvicorn*) play pages ;;
esac
"""


@pytest.fixture
def container(tmp_path):
    script = ENTRYPOINT.read_text(encoding="utf-8")
    end = "MK_DEBUG=" + script.split("\nMK_DEBUG=", 1)[1]
    head = '#!/bin/bash\nset -e\nPATH="$PWD:$PATH"\nPG_BIN=/pg/bin\nPG_DATA=/data/pg\n'
    files = {"su": SU, "end.sh": head + end, "run.sh": "exec bash ./end.sh\n"}
    for name, text in files.items():
        (tmp_path / name).write_text(text, encoding="utf-8", newline="\n")
        (tmp_path / name).chmod(0o755)

    def run(**env: str) -> tuple[int, list[str]]:
        code = run_script(tmp_path, tmp_path / "run.sh", MK_DEBUG="", MK_SEPARATE_BACKGROUND_WORKER="", **env).returncode
        return code, (tmp_path / "trace").read_text(encoding="utf-8").splitlines()

    return run


@pytest.mark.parametrize(("dies", "other"), [("pages", "tasks"), ("tasks", "pages")])
@pytest.mark.parametrize("code", [0, 3])
def test_postgresql_is_stopped_when_a_program_ends(container, dies, other, code):
    assert container(DIES=dies, CODE=str(code)) == (code, [f"{other} stopped", "postgresql stopped"])
