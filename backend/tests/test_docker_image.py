"""The image is built from fixed parts: a rebuild of the same commit gives the same application."""
import os
import re
import shutil
from pathlib import Path

import pytest
import yaml

from api.changelog import APP_VERSION
from tests._git_sandbox import git, run_script

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCKERFILE = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
WORKFLOWS = REPO_ROOT / ".github" / "workflows"
SCRIPTS = REPO_ROOT / ".github" / "scripts"


def test_every_base_image_is_pinned_by_digest():
    images = re.findall(r"^FROM (\S+)", DOCKERFILE, re.MULTILINE)
    assert images
    assert [image for image in images if not re.search(r":\S+@sha256:[0-9a-f]{64}$", image)] == []


def test_a_lock_file_that_does_not_match_stops_the_build():
    # Any fallback after "npm ci" would install other versions without a word.
    assert re.findall(r"^RUN (npm (?:ci|i|install)\b.*)$", DOCKERFILE, re.MULTILINE) == ["npm ci --no-audit --no-fund"]


def test_a_long_update_is_not_taken_for_a_failure():
    """The three ways to start it: the image alone, and each compose file."""
    [options] = re.findall(r"^HEALTHCHECK (.*)$", DOCKERFILE, re.MULTILINE)
    assert "--start-period=5m" in options.split()
    for name in ("docker-compose.yml", "docker-compose.prod.yml"):
        services = yaml.safe_load((REPO_ROOT / name).read_text(encoding="utf-8"))["services"]
        assert services["mediakeeper"]["healthcheck"]["start_period"] == "5m", name


def test_a_release_only_publishes_what_was_checked():
    text = (WORKFLOWS / "release.yml").read_text(encoding="utf-8")
    jobs = yaml.safe_load(text)["jobs"]
    checks = [name for name, job in jobs.items() if job.get("uses") == "./.github/workflows/image.yml"]
    assert [jobs[name]["with"] for name in checks] == [{"tag": "${{ needs.prepare.outputs.tag }}"}]
    assert "build-push-action" not in text
    for name, job in jobs.items():
        if "write" in job.get("permissions", {}).values():
            assert set(checks) <= set(job["needs"]), name


def _steps(file: str, job: str) -> list[dict]:
    return yaml.safe_load((WORKFLOWS / file).read_text(encoding="utf-8"))["jobs"][job]["steps"]


def _tag_folders(steps: list[dict], tag: str) -> set[str]:
    """Where the steps check out the version to publish, rather than the commit they run from."""
    return {step["with"]["path"] for step in steps if tag in step.get("with", {}).get("ref", "")}


def test_a_release_run_by_hand_builds_its_tag():
    build = _steps("image.yml", "build")
    [folder] = _tag_folders(build, "inputs.tag")
    assert [step["with"]["context"] for step in build if "build-push-action" in step.get("uses", "")] == [folder]
    assert f'check-image.py install "$IMAGE" {folder}/docker-compose.prod.yml' in "".join(step.get("run", "") for step in build)
    prepare = _steps("release.yml", "prepare")
    [folder] = _tag_folders(prepare, "steps.meta.outputs.tag")
    notes = "".join(step.get("run", "") for step in prepare)
    assert re.findall(r"^ *extract_section (\S+)", notes, re.MULTILINE) == [
        f"{folder}/backend/CHANGELOG_EN.md", f"{folder}/backend/CHANGELOG_PORTAL_EN.md",
    ]


def test_nothing_excuses_a_step_of_the_image_check():
    build = _steps("image.yml", "build")
    runs = "".join(step.get("run", "") for step in build)
    assert 'check-image.py update \\\n  "$IMAGE" "ghcr.io/${GITHUB_REPOSITORY,,}:$tag"' in runs
    assert [step["name"] for step in build if "if" in step] == []
    [scan] = [step for step in build if "continue-on-error" in step]  # Judged by the next step.
    assert (scan["with"]["image-ref"], scan["with"]["severity"]) == ("${{ env.IMAGE }}", "CRITICAL,HIGH")


@pytest.mark.parametrize(("build", "rehearsal", "skip", "code"), [
    ("success", "success", "", 0),
    ("skipped", "skipped", "true", 0),
    ("skipped", "skipped", "", 1),  # The comparison failed: nobody said it is useless.
    ("failure", "skipped", "", 1),
    ("cancelled", "skipped", "", 1),
    ("success", "failure", "", 1),
    ("success", "skipped", "", 1),
])
def test_the_required_check_passes_only_with_all_the_others(tmp_path, build, rehearsal, skip, code):
    [step] = _steps("image.yml", "image")
    results = step["env"]["RESULTS"].replace("${{ needs.build.result }}", build).replace("${{ needs.rehearsal.result }}", rehearsal)
    (tmp_path / "step.sh").write_text(step["run"], encoding="utf-8", newline="\n")
    assert run_script(tmp_path, tmp_path / "step.sh", RESULTS=results, SKIP=skip).returncode == code


@pytest.mark.parametrize(("file", "job"), [("image.yml", "rehearsal"), ("release.yml", "release")])
def test_every_architecture_is_published(file, job):
    matrix = yaml.safe_load((WORKFLOWS / "image.yml").read_text(encoding="utf-8"))["jobs"]["build"]["strategy"]["matrix"]
    [command] = [step["run"] for step in _steps(file, job) if "publish-image.sh" in step.get("run", "")]
    assert re.findall(r'"\$RUNNER_TEMP/image-(\w+)"', command) == [entry["arch"] for entry in matrix["include"]]


def _concurrency(file: str, **values: str) -> tuple[str, str]:
    """The group of a run, and whether a newer run of that group stops it, once the expressions are given a value."""
    concurrency = yaml.safe_load((WORKFLOWS / file).read_text(encoding="utf-8"))["concurrency"]
    group = concurrency["group"]
    for expression, value in values.items():
        group = group.replace("${{ " + expression + " }}", value)
    assert "${{" not in group, group
    return group, str(concurrency["cancel-in-progress"])


def test_a_merge_and_a_release_never_stop_each_other():
    def image(workflow: str, tag_or_ref: str) -> str:
        return _concurrency("image.yml", **{"github.workflow": workflow, "inputs.tag || github.ref": tag_or_ref})[0]

    release = "inputs.version && format('v{0}', inputs.version) || github.ref_name"
    groups = [
        image("Docker image", "refs/heads/main"),  # A merge.
        image("Release", "v1.2.3"),
        image("Release", "v1.2.4"),
        _concurrency("release.yml", **{release: "v1.2.3"})[0],  # The run that called the second one.
    ]
    assert len(set(groups)) == len(groups)
    assert _concurrency("image.yml", **{"github.workflow": "", "inputs.tag || github.ref": ""})[1] == "${{ !inputs.tag }}"
    assert _concurrency("release.yml", **{release: ""})[1] == "False"


@pytest.mark.parametrize("job", ["prepare", "release"])
def test_a_version_is_checked_before_anything_is_named_or_published(job):
    commands = [step["run"] for step in _steps("release.yml", job) if "run" in step]
    assert "check-version.sh" in commands[0].split("publish-image.sh")[0]


@pytest.mark.parametrize(("outcome", "report", "tag", "code", "told"), [
    ("success", "Total: 0", "", 0, "No critical or high vulnerability has a fix."),
    ("success", "Total: 0", "v1.2.3", 0, "No critical or high vulnerability has a fix."),
    ("failure", "Total: 1", "", 0, "::warning::A critical or high vulnerability of the image has a fix"),
    ("failure", "Total: 1", "v1.2.3", 1, "::error::A critical or high vulnerability of the image has a fix"),
    ("failure", None, "", 0, "::warning::The image was not scanned"),
    ("failure", None, "v1.2.3", 1, "::error::The image was not scanned"),
])
def test_only_a_release_is_stopped_by_its_scan(tmp_path, outcome, report, tag, code, told):
    if report:
        (tmp_path / "scan.txt").write_text(f"{report}\n", encoding="utf-8")
    result = run_script(tmp_path, SCRIPTS / "judge-scan.sh", outcome, "scan.txt", tag)
    assert result.returncode == code, result.stderr
    assert told in result.stdout
    assert (f"{report}\n" in result.stdout) is (outcome == "failure" and bool(report))


def test_the_scan_is_judged_whatever_it_gives():
    build = _steps("image.yml", "build")
    [at] = [index for index, step in enumerate(build) if "trivy-action" in step.get("uses", "")]
    scan, judge = build[at], build[at + 1]
    assert (scan["continue-on-error"], scan["with"]["exit-code"]) == (True, "1")
    assert scan["with"]["output"] == "${{ runner.temp }}/scan.txt"
    assert judge["env"] == {"OUTCOME": "${{ steps.scan.outcome }}", "TAG": "${{ inputs.tag }}"}
    assert "if" not in judge


@pytest.mark.parametrize(("version", "tag", "answers", "code", "told"), [
    ("1.2.3", "", True, 0, "::warning::A critical or high vulnerability of the image has a fix"),
    ("1.2.4", "", True, 1, "v1.2.4 cannot be published."),  # Its pull request, or "main" before its tag.
    ("1.2.3", "v1.2.2", True, 1, "v1.2.2 cannot be published."),  # A release, whatever "main" is at.
    ("1.2.3", "", False, 1, "GitHub does not tell"),
    (None, "", True, 1, "No version"),
])
def test_a_vulnerable_version_is_stopped_before_its_tag(tmp_path, version, tag, answers, code, told):
    """The very step of the workflow, in a clone of a repository where only v1.2.3 has its tag."""
    source, clone = tmp_path / "source", tmp_path / "clone"
    shutil.copytree(SCRIPTS, source / ".github" / "scripts")
    git(source, "init", "--quiet", "--initial-branch=main")
    git(source, "add", ".")
    git(source, "commit", "--quiet", "--message=base")
    git(source, "tag", "v1.2.3")
    git(tmp_path, "clone", "--quiet", source.as_uri(), "clone")
    if not answers:
        git(clone, "remote", "set-url", "origin", (tmp_path / "nowhere").as_uri())
    held = clone / "version" / "backend" / "api" / "changelog.py"
    held.parent.mkdir(parents=True)
    held.write_text(f'APP_VERSION = "{version}"\n' if version else "", encoding="utf-8")
    (tmp_path / "scan.txt").write_text("Total: 1\n", encoding="utf-8")

    [step] = [step["run"] for step in _steps("image.yml", "build") if "judge-scan.sh" in step.get("run", "")]
    (tmp_path / "step.sh").write_text(f"set -e\n{step}\n", encoding="utf-8", newline="\n")
    result = run_script(clone, tmp_path / "step.sh", OUTCOME="failure", TAG=tag, RUNNER_TEMP=tmp_path.as_posix())
    assert (result.returncode, told in result.stdout + result.stderr) == (code, True), result.stdout + result.stderr


def test_the_version_to_come_is_read_where_the_application_reads_it(tmp_path):
    git(tmp_path, "init", "--quiet", "--bare", "origin.git")
    git(tmp_path, "clone", "--quiet", "origin.git", "clone")
    result = run_script(tmp_path / "clone", SCRIPTS / "version-to-come.sh", REPO_ROOT.as_posix())
    assert result.stdout == f"v{APP_VERSION}\n", result.stderr


@pytest.fixture
def check_version(tmp_path):
    """Run the script in a clone of a repository with two tags, one of them published."""
    source = tmp_path / "source"
    source.mkdir()
    (source / "README.md").write_text("Test\n", encoding="utf-8")
    git(source, "init", "--quiet", "--initial-branch=main")
    git(source, "add", ".")
    git(source, "commit", "--quiet", "--message=base")
    for tag in ("v1.2.3-rc.1", "v1.2.3-rc.10", "v1.2"):
        git(source, "tag", tag)
    git(tmp_path, "clone", "--quiet", source.as_uri(), "checkout")
    gh = tmp_path / "bin" / "gh"
    gh.parent.mkdir()

    def run(tag: str, answer: str = "echo v1.2.3-rc.1"):
        gh.write_text(f"#!/bin/sh\n{answer}\n", encoding="utf-8", newline="\n")
        gh.chmod(0o755)
        path = f"{gh.parent}{os.pathsep}{os.environ['PATH']}"
        return run_script(tmp_path / "checkout", SCRIPTS / "check-version.sh", tag, PATH=path)

    return run


def test_a_tag_that_is_not_out_can_be_published(check_version):
    result = check_version("v1.2.3-rc.10", "echo v1.2.3-rc.1; echo v1.2.3-rc.100")
    assert (result.returncode, result.stdout) == (0, "v1.2.3-rc.10 can be published.\n"), result.stderr


@pytest.mark.parametrize(("tag", "answer", "reason"), [
    ("v1.2.3-rc.1", "echo v1.2.3-rc.1", "is published already"),
    ("v1.2.3-rc.10", "exit 1", "does not tell which versions are published"),
    ("v1.2.4", "echo v1.2.3-rc.1", "has no git tag"),
    ("v1.2", "echo v1.2.3-rc.1", "is no version"),
    ("vv1.2.3-rc.10", "echo v1.2.3-rc.1", "is no version"),
    ("v1.2.3-rc.10\nv1.2.3", "echo v1.2.3-rc.1", "is no version"),
    ("v1.2.3-rc.10; echo", "echo v1.2.3-rc.1", "is no version"),
    ("v1.2.3-rc.*", "echo v1.2.3-rc.1", "is no version"),
])
def test_any_other_version_is_refused_with_its_reason(check_version, tag, answer, reason):
    result = check_version(tag, answer)
    assert result.returncode == 1
    assert "::error::" in result.stderr
    assert reason in result.stderr
    assert "Nothing is published." in result.stderr
