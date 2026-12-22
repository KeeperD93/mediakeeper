"""Fail when the server code has more type errors than the committed baseline.

The errors that predate the check are counted in ``type-baseline.json``, like
those of ruff in ``ruff-baseline.json``. Settings: ``pyrightconfig.json``.

    python backend/scripts/type_baseline.py            # whole backend (CI)
    python backend/scripts/type_baseline.py --update   # rewrite the baseline

Run ``--update`` after fixing old errors, so they cannot come back, after moving
or splitting a file, whose path is its key here, or after changing the version of
the checker or of a library. An increase that none of these explains means new debt.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts._issue_baseline import REPO_ROOT, Issue, compare, relative_path, rewrite  # noqa: E402

BASELINE_PATH = REPO_ROOT / "type-baseline.json"

# Reported on correct SQLAlchemy code: the models declare ``Column(...)``, which the
# checker still reads as a column on a loaded row, and ``rowcount`` only exists on the
# result of a write, which the type of a result does not tell.
_SQLALCHEMY_LIMITS = re.compile(r"\bColumn(Element)?\[|\browcount\b")


def run_checker() -> list[Issue]:
    result = subprocess.run(  # noqa: S603 -- fixed command
        [sys.executable, "-m", "basedpyright", "--outputjson", "--pythonpath", sys.executable],
        cwd=REPO_ROOT,
        capture_output=True,
        check=False,
        text=True,
        encoding="utf-8",
    )
    # 0 and 1 mean it ran; 1 alone also covers "No module named basedpyright".
    if result.returncode not in (0, 1) or not result.stdout:
        sys.exit(f"[types] could not run: {result.stderr.strip()}")
    report = json.loads(result.stdout)
    if not report["summary"]["filesAnalyzed"]:
        sys.exit("[types] no file was read: check the paths of pyrightconfig.json")
    return [
        Issue(
            path=relative_path(error["file"]),
            # A syntax error has no rule.
            rule=error.get("rule", "syntax"),
            line=error["range"]["start"]["line"] + 1,
            column=error["range"]["start"]["character"] + 1,
            message=error["message"],
        )
        for error in report["generalDiagnostics"]
        if error["severity"] == "error" and not _SQLALCHEMY_LIMITS.search(error["message"])
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare type errors with the committed baseline.")
    parser.add_argument("--update", action="store_true", help="rewrite the baseline")
    args = parser.parse_args(argv)
    errors = run_checker()
    if args.update:
        return rewrite("types", BASELINE_PATH, errors)
    return compare(
        "types", BASELINE_PATH, errors,
        advice="Unresolved import: install backend/requirements-dev.txt.",
    )


if __name__ == "__main__":
    sys.exit(main())
