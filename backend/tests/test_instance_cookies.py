"""A browser keeps one set of cookies for an address, whatever the port: a test instance beside
the main one has names of its own, and signing in to one never signs out of the other."""
import os
import subprocess
import sys

import pytest

from constants.auth import COOKIE_NAME, CSRF_COOKIE_NAME, PORTAL_COOKIE_NAME
from constants.env_vars import MK_INSTANCE_ROLE
from core.instance_role import cookie_suffix
from tests.conftest import BACKEND_ROOT


def test_the_main_instance_keeps_the_names_it_has():
    """Changed, everyone would have to sign in again."""
    assert (COOKIE_NAME, PORTAL_COOKIE_NAME, CSRF_COOKIE_NAME) == ("mk_token", "rq_token", "mk_csrf")


@pytest.mark.parametrize(("role", "suffix"), [
    ("", ""), ("production", ""), (" 'PROD' ", ""), ("dev", "_dev"), ("PreProd", "_preprod"), ("my-copy", "_my-copy"),
    ("copie; Path=/", "_copiepath"), ("préprod 2", "_prprod2"), ("été", "_t"), ("?!", "_test"),
])
def test_a_role_only_gives_a_name_a_cookie_may_bear(monkeypatch, role, suffix):
    monkeypatch.setenv(MK_INSTANCE_ROLE, role)
    assert cookie_suffix() == suffix


def test_two_instances_live_in_one_browser():
    worker = f"{os.getenv('PYTEST_XDIST_WORKER', 'main')}_dev"  # On PostgreSQL, a database of its own.
    played = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:xdist", "-p", "no:cacheprovider", "tests/_dev_instance_browser.py"],
        cwd=BACKEND_ROOT, env={**os.environ, MK_INSTANCE_ROLE: "dev", "PYTEST_XDIST_WORKER": worker},
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=110, check=False,
    )
    assert played.returncode == 0, played.stdout[-3000:]
    assert "4 passed" in played.stdout
