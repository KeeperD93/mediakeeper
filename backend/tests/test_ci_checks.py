"""A check that the protection of ``main`` requires reports a result on every pull request.

One that never starts blocks the pull request for good, and one skipped by mistake counts
as passed: both are ruled out here, by reading the workflows and by running the script
that lets them skip what a pull request does not touch."""
import re
import shlex
from pathlib import Path

import pytest
import yaml

from tests._git_sandbox import git, run_script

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
# Advisories no published version fixes: what would reach the flaw, that nothing here may use.
IGNORED_ADVISORIES = {"GHSA-g75f-g53v-794x": r"linkif|\bLinker\b|parse_email"}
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


def test_an_advisory_is_ignored_only_while_nothing_reaches_it():
    steps = WORKFLOWS["security.yml"]["jobs"]["pip-audit"]["steps"]
    ignored = re.findall(r"--ignore-vuln[ =](\S+)", "\n".join(step.get("run", "") for step in steps))
    assert sorted(ignored) == sorted(IGNORED_ADVISORIES)

    backend = REPO_ROOT / "backend"
    code = {
        path.as_posix(): file.read_text(encoding="utf-8") for file in backend.rglob("*.py")
        if not {"tests", ".pytest-temp", ".venv"} & set((path := file.relative_to(backend)).parts)
    }
    assert "bleach.clean(" in code["services/portal/_html_sanitize.py"]
    reached = {path for flaw in IGNORED_ADVISORIES.values() for path, text in code.items() if re.search(flaw, text)}
    assert reached == set()


def test_a_workflow_runs_when_it_changes_itself():
    for file, workflow in WORKFLOWS.items():
        if "changes" in workflow["jobs"]:
            command = workflow["jobs"]["changes"]["steps"][-1]["run"].split()
            assert {".github", f".github/workflows/{file}"} & set(command), file


def _compared(file: str) -> list[str]:
    """What the first job of a workflow compares, as its shell hands it to the script."""
    return shlex.split(WORKFLOWS[file]["jobs"]["changes"]["steps"][-1]["run"])[2:]


def test_all_that_the_image_is_made_of_starts_its_check():
    dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    copied = [
        source for sources in re.findall(r"^COPY (?!--from)(.+) \S+$", dockerfile, re.MULTILINE)
        for source in sources.split()
    ]
    assert {"backend/", "frontend/", "entrypoint.sh"} <= set(copied)
    compared = [path for path in _compared("image.yml") if not path.startswith(":(exclude)")]
    assert [source for source in copied if not any(Path(source).is_relative_to(path) for path in compared)] == []


@pytest.fixture
def skips(tmp_path):
    """Run the script on a checkout of the merge commit GitHub builds, and tell whether it skips."""
    source = tmp_path / "source"
    (source / "backend").mkdir(parents=True)
    for path in ("backend/example.py", "backend/other.py", "README.md"):
        (source / path).write_text(f"{path}\n" * 20, encoding="utf-8")
    git(source, "init", "--quiet", "--initial-branch=main")
    git(source, "add", ".")
    git(source, "commit", "--quiet", "--message=base")

    def run(change, *, event: str = "pull_request", depth: int = 2, branch: str = "main", paths=("backend", "pytest.ini")) -> bool:
        git(source, "switch", "--quiet", "--create=topic")
        change(source)
        git(source, "add", "--all")
        git(source, "commit", "--quiet", "--message=topic")
        # The target branch moved on meanwhile, in the very folder the jobs check.
        git(source, "switch", "--quiet", "main")
        (source / "backend" / "later.py").write_text("Y = 1\n", encoding="utf-8")
        git(source, "add", "--all")
        git(source, "commit", "--quiet", "--message=later")
        git(source, "merge", "--quiet", "--no-ff", "--message=merge", "topic")
        git(tmp_path, "clone", "--quiet", f"--depth={depth}", f"--branch={branch}", source.as_uri(), "checkout")
        output = tmp_path / "output"
        output.touch()
        ran = run_script(
            tmp_path / "checkout", SCRIPT, *paths, GITHUB_EVENT_NAME=event, GITHUB_OUTPUT=output.as_posix(),
        )
        assert ran.returncode == 0, ran.stderr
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


@pytest.mark.parametrize(("path", "skipped"), [
    ("Dockerfile", False),
    ("backend/core/encryption.py", False),
    ("backend/a_new_folder/example.py", False),
    ("backend/tests/_filled_database.py", False),
    ("frontend/vite.config.js", False),
    ("backend/tests/test_example.py", True),
    ("backend/CHANGELOG_EN.md", True),
    ("frontend/src/views/Example.vue", True),
    ("docs/example.md", True),
])
def test_the_image_is_tried_on_what_it_is_made_of(skips, path, skipped):
    assert skips(_write(path), paths=_compared("image.yml")) is skipped


@pytest.mark.parametrize("path", [".env.example", "docs/operations/backup-restore.md"])
def test_what_an_installer_follows_starts_the_server_tests(skips, path):
    """One of them compares the settings with what the server reads, another plays the commands."""
    assert not skips(_write(path), paths=_compared("backend.yml"))


def test_a_file_moved_out_of_the_folder_runs_the_jobs(skips):
    assert not skips(lambda folder: (folder / "backend" / "example.py").rename(folder / "example.py"))


def test_another_event_runs_the_jobs(skips):
    assert not skips(_write("README.md"), event="push")


def test_a_history_too_short_to_compare_runs_the_jobs(skips):
    assert not skips(_write("README.md"), depth=1)


def test_a_checkout_that_is_not_the_merge_commit_runs_the_jobs(skips):
    # Its last commit says nothing of the others.
    assert not skips(_write("README.md"), branch="topic")
