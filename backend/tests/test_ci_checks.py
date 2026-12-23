"""A check that the protection of ``main`` requires reports a result on every pull request.

One that never starts blocks the pull request for good, and one skipped by mistake counts
as passed: both are ruled out here, by reading the workflows and by running the script
that lets them skip what a pull request does not touch."""
import os
import subprocess
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / ".github" / "scripts" / "skip-unless-changed.sh"

# The names asked for by the protection of ``main``. It has to follow a renamed job, or no
# pull request can be merged any more.
REQUIRED = {
    "API routes used by the interface",
    "File sizes",
    "Files changed (backend)",
    "Files changed (end-to-end)",
    "Files changed (frontend)",
    "Files changed (image)",
    "Files changed (security)",
    "Image installs and updates",
    "Lint + typecheck + tests + build",
    "Playwright (Chromium desktop + mobile)",
    "Playwright (WebKit + Firefox)",
    "Server types (basedpyright)",
    "Validate commit messages",
    "alembic replay + model drift",
    "bandit (medium+)",
    "npm audit (high+)",
    "pip-audit (OSV)",
    "pytest + coverage",
    "pytest on PostgreSQL",
    "ruff (S rules only)",
    "semgrep (p/security-audit)",
}

# Runs unless the comparison said it is useless: a comparison that failed skips nothing.
RUN_UNLESS_USELESS = "${{ !cancelled() && needs.changes.outputs.skip != 'true' }}"


def _pull_request_workflows() -> dict[str, dict]:
    workflows = {}
    for path in (REPO_ROOT / ".github" / "workflows").glob("*.yml"):
        workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
        # YAML reads the bare key ``on`` as a boolean.
        workflow["on"] = workflow.pop(True)
        if "pull_request" in workflow["on"]:
            workflows[path.name] = workflow
    return workflows


WORKFLOWS = _pull_request_workflows()
JOBS = [(file, job["name"], job) for file, workflow in WORKFLOWS.items() for job in workflow["jobs"].values()]


def test_no_two_jobs_share_a_name():
    names = [name for _, name, _ in JOBS]
    assert sorted(names) == sorted(set(names))


def test_every_required_check_exists():
    assert REQUIRED <= {name for _, name, _ in JOBS}


def test_a_required_check_starts_on_every_pull_request():
    for file in {file for file, name, _ in JOBS if name in REQUIRED}:
        filters = set(WORKFLOWS[file]["on"]["pull_request"] or {})
        assert not filters, f"{file} waits for {filters}"


def test_a_required_check_only_skips_what_is_surely_useless():
    for file, name, job in JOBS:
        if name in REQUIRED:
            allowed = {RUN_UNLESS_USELESS, "always()"} if "needs" in job else {None}
            assert job.get("if") in allowed, f"{file}: {name}"
            assert "continue-on-error" not in job, f"{file}: {name}"


def test_a_workflow_runs_when_it_changes_itself():
    for file, workflow in WORKFLOWS.items():
        if "changes" in workflow["jobs"]:
            command = workflow["jobs"]["changes"]["steps"][-1]["run"].split()
            assert {".github", f".github/workflows/{file}"} & set(command), file


def _git(folder: Path, *args: str, **env: str) -> None:
    # Run from a git hook, the tests would inherit the repository it works on, and write there.
    clean = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    clean |= {f"GIT_{who}_{what}": "alice@example.com" for who in ("AUTHOR", "COMMITTER") for what in ("NAME", "EMAIL")}
    # The settings of the machine could sign the commits or change the line endings.
    clean |= {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", **env}
    subprocess.run(["git", *args], cwd=folder, env=clean, check=True, capture_output=True, text=True, timeout=60)


@pytest.fixture
def skips(tmp_path):
    """Run the script on a checkout of the merge commit GitHub builds, and tell whether it skips."""
    source = tmp_path / "source"
    (source / "backend").mkdir(parents=True)
    for path in ("backend/example.py", "backend/other.py", "README.md"):
        (source / path).write_text(f"{path}\n" * 20, encoding="utf-8")
    _git(source, "init", "--quiet", "--initial-branch=main")
    _git(source, "add", ".")
    _git(source, "commit", "--quiet", "--message=base")

    def run(change, *, event: str = "pull_request", depth: int = 2, branch: str = "main") -> bool:
        _git(source, "switch", "--quiet", "--create=topic")
        change(source)
        _git(source, "add", "--all")
        _git(source, "commit", "--quiet", "--message=topic")
        # The target branch moved on meanwhile, in the very folder the jobs check.
        _git(source, "switch", "--quiet", "main")
        (source / "backend" / "later.py").write_text("Y = 1\n", encoding="utf-8")
        _git(source, "add", "--all")
        _git(source, "commit", "--quiet", "--message=later")
        _git(source, "merge", "--quiet", "--no-ff", "--message=merge", "topic")
        _git(tmp_path, "clone", "--quiet", f"--depth={depth}", f"--branch={branch}", source.as_uri(), "checkout")
        output = tmp_path / "output"
        output.touch()
        # Through an alias, git runs the script with its own shell: Windows has no other.
        _git(
            tmp_path / "checkout", "-c", f"alias.check=!sh '{SCRIPT.as_posix()}'", "check", "backend", "pytest.ini",
            GITHUB_EVENT_NAME=event, GITHUB_OUTPUT=output.as_posix(),
        )
        return output.read_text(encoding="utf-8") == "skip=true\n"

    return run


def _write(path: str):
    def change(folder: Path) -> None:
        (folder / path).parent.mkdir(parents=True, exist_ok=True)
        (folder / path).write_text("changed\n", encoding="utf-8")
    return change


def test_a_pull_request_elsewhere_skips_the_jobs(skips):
    assert skips(_write("README.md"))


@pytest.mark.parametrize("path", ["backend/new/example.py", "pytest.ini", ".github/scripts/other.sh"])
def test_a_pull_request_on_their_files_runs_the_jobs(skips, path):
    assert not skips(_write(path))


def test_a_file_moved_out_of_the_folder_runs_the_jobs(skips):
    assert not skips(lambda folder: (folder / "backend" / "example.py").rename(folder / "example.py"))


def test_another_event_runs_the_jobs(skips):
    assert not skips(_write("README.md"), event="push")


def test_a_history_too_short_to_compare_runs_the_jobs(skips):
    assert not skips(_write("README.md"), depth=1)


def test_a_checkout_that_is_not_the_merge_commit_runs_the_jobs(skips):
    # Its last commit says nothing of the others.
    assert not skips(_write("README.md"), branch="topic")
