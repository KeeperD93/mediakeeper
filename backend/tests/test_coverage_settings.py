"""`pytest --cov` must measure the server code only, from the repository root."""
from pathlib import Path

import coverage

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_tests_and_migrations_are_left_out_of_the_measure(monkeypatch):
    monkeypatch.chdir(REPO_ROOT)

    settings = coverage.Coverage(data_file=None)

    assert settings.get_option("run:source") == ["backend"]
    assert {"backend/tests/*", "backend/alembic/*"} <= set(settings.get_option("run:omit") or [])
