"""Fail when ruff reports more issues than the committed baseline allows.

Issues that predate the ruff configuration are counted per file and per rule
in ``ruff-baseline.json`` and tolerated. The check fails as soon as a file's
count for a rule goes up, so fixing an old issue in the same change can hide a
new one of that rule. Counting instead of pinning line numbers keeps the
baseline valid when code moves within a file.

    python backend/scripts/ruff_baseline.py            # whole backend (CI)
    python backend/scripts/ruff_baseline.py FILE...    # those files (commit hook)
    python backend/scripts/ruff_baseline.py --update   # rewrite the baseline

Run ``--update`` after fixing old issues, so they cannot come back, after moving
or splitting a file, whose path is its key here, or after changing a rule or the
ruff version. An increase in its diff that no move explains means new debt.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts._issue_baseline import REPO_ROOT, Issue, compare, relative_path, rewrite  # noqa: E402

BASELINE_PATH = REPO_ROOT / "ruff-baseline.json"


def run_ruff(paths: list[str]) -> list[Issue]:
    result = subprocess.run(  # noqa: S603 -- fixed command, paths come from CI or the commit hook
        [sys.executable, "-m", "ruff", "check", "--no-cache", "--output-format=json", *paths],
        cwd=REPO_ROOT,
        capture_output=True,
        check=False,
        text=True,
        encoding="utf-8",
    )
    # Ruff prints a JSON list whenever it ran, even with nothing to report;
    # exit code 1 alone also covers "No module named ruff".
    if result.returncode not in (0, 1) or not result.stdout:
        sys.exit(f"[ruff] could not run: {result.stderr.strip()}")
    return [
        Issue(
            path=relative_path(issue["filename"]),
            rule=issue["code"],
            line=issue["location"]["row"],
            column=issue["location"]["column"],
            message=issue["message"],
        )
        for issue in json.loads(result.stdout)
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare ruff issues with the committed baseline.")
    parser.add_argument("files", nargs="*", help="limit the check to these files")
    parser.add_argument("--update", action="store_true", help="rewrite the baseline for the whole backend")
    args = parser.parse_args(argv)
    if args.update and args.files:
        parser.error("--update always covers the whole backend")
    issues = run_ruff(args.files or ["backend"])
    if args.update:
        return rewrite("ruff", BASELINE_PATH, issues)
    return compare(
        "ruff", BASELINE_PATH, issues,
        advice="Import order: python -m ruff check --fix --select I FILE.",
    )


if __name__ == "__main__":
    sys.exit(main())
