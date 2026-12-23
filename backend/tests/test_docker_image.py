"""The image is built from fixed parts: a rebuild of the same commit gives the same application."""
import os
import re
from pathlib import Path

import pytest
import yaml

from tests._git_sandbox import git, run_script

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCKERFILE = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
WORKFLOWS = REPO_ROOT / ".github" / "workflows"
CHECK_VERSION = REPO_ROOT / ".github" / "scripts" / "check-version.sh"


def test_every_base_image_is_pinned_by_digest():
    images = re.findall(r"^FROM (\S+)", DOCKERFILE, re.MULTILINE)
    assert images
    assert [image for image in images if not re.search(r":\S+@sha256:[0-9a-f]{64}$", image)] == []


def test_a_lock_file_that_does_not_match_stops_the_build():
    # Any fallback after "npm ci" would install other versions without a word.
    assert re.findall(r"^RUN (npm (?:ci|i|install)\b.*)$", DOCKERFILE, re.MULTILINE) == ["npm ci --no-audit --no-fund"]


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


@pytest.mark.parametrize("job", ["prepare", "release"])
def test_a_version_is_checked_before_anything_is_named_or_published(job):
    commands = [step["run"] for step in _steps("release.yml", job) if "run" in step]
    assert "check-version.sh" in commands[0].split("publish-image.sh")[0]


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
        return run_script(tmp_path / "checkout", CHECK_VERSION, tag, PATH=path)

    return run


def test_a_tag_that_is_not_out_can_be_published(check_version):
    result = check_version("v1.2.3-rc.10")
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
