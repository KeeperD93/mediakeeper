"""Compare the issues a tool reports with those a committed baseline tolerates.

Only the number of issues of each rule in each file is compared, not which ones:
fixing an old issue in the same change can hide a new one of that rule. Counting
instead of pinning line numbers keeps a baseline valid when code moves within a file.
"""
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Issue:
    path: str
    rule: str
    line: int
    column: int
    message: str

    @property
    def key(self) -> tuple[str, str]:
        return self.path, self.rule


def relative_path(filename: str) -> str:
    return Path(filename).resolve().relative_to(REPO_ROOT).as_posix()


def rewrite(tool: str, baseline: Path, issues: list[Issue]) -> int:
    counts = Counter(issue.key for issue in issues)
    table: defaultdict[str, dict[str, int]] = defaultdict(dict)
    for (path, rule), count in sorted(counts.items()):
        table[path][rule] = count
    baseline.write_text(json.dumps(table, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"[{tool}] baseline rewritten: {counts.total()} issues in {len(table)} files.")
    return 0


def compare(tool: str, baseline: Path, issues: list[Issue], *, advice: str) -> int:
    table = json.loads(baseline.read_text(encoding="utf-8"))
    allowed = Counter({(path, rule): n for path, rules in table.items() for rule, n in rules.items()})
    current = Counter(issue.key for issue in issues)
    over_baseline = {key for key, count in current.items() if count > allowed[key]}
    if not over_baseline:
        print(f"[{tool}] OK - no new issue.")
        return 0

    print(f"[{tool}] FAIL - more issues than the baseline allows. Fix the new ones among those listed below.")
    print(f"  {advice} Moved file: run with --update.")
    for issue in issues:
        if issue.key in over_baseline:
            print(f"  {issue.path}:{issue.line}:{issue.column}: {issue.rule} {issue.message}")
    for path, rule in sorted(over_baseline):
        print(f"  {path} {rule}: {current[path, rule]} found, {allowed[path, rule]} allowed")
    return 1
