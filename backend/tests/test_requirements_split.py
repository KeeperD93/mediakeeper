"""What the image, the CI and the security audit install: locked files, written from the ``.in`` ones.

``requirements.txt`` alone goes into the image, so test-only tooling must stay out of it, and
the tests must run on the very versions it holds.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

_BACKEND = Path(__file__).resolve().parent.parent
_RUNTIME = _BACKEND / "requirements.txt"
_DEV = _BACKEND / "requirements-dev.txt"

_TEST_ONLY = {"pytest", "pytest-asyncio", "pytest-cov", "pytest-randomly", "aiosqlite"}
_COMPILE = "Run the two commands of \"Adding a dependency\" in CONTRIBUTING.md."


def _pins(path: Path) -> dict[str, str]:
    # "pkg[extra]==1.2.3 ; marker" -> "pkg": "1.2.3"
    pins = re.findall(r"^([\w.-]+)(?:\[[\w,-]+\])?==([^\s;]+)", path.read_text(encoding="utf-8"), re.MULTILINE)
    return {re.sub(r"[-_.]+", "-", name).lower(): version for name, version in pins}


def test_runtime_requirements_have_no_test_tooling():
    leaked = _pins(_RUNTIME).keys() & _TEST_ONLY
    assert not leaked, f"test-only deps must move to requirements-dev.in: {leaked}"


def test_dev_requirements_carry_the_test_tooling():
    missing = _TEST_ONLY - _pins(_DEV).keys()
    assert not missing, f"requirements-dev.in is missing test deps: {missing}"


@pytest.mark.parametrize("locked", [_RUNTIME, _DEV])
def test_the_locked_file_follows_its_source(locked):
    source = _pins(locked.with_suffix(".in"))
    assert source
    assert source.items() <= _pins(locked).items(), _COMPILE


def test_the_tests_run_on_the_versions_of_the_image():
    assert _pins(_RUNTIME).items() <= _pins(_DEV).items(), _COMPILE


@pytest.mark.parametrize("locked", [_RUNTIME, _DEV])
def test_every_locked_version_has_a_hash(locked):
    # An entry goes on until the next one.
    entries = re.split(r"^(?=[\w.-]+(?:\[|==))", locked.read_text(encoding="utf-8"), flags=re.MULTILINE)[1:]
    assert len(entries) == len(_pins(locked))
    assert [entry.split()[0] for entry in entries if "--hash=sha256:" not in entry] == []
