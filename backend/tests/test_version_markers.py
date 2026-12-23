"""Release version markers must move together: the portal Credits page shows
the frontend package version while the admin surfaces read ``APP_VERSION``."""
import json
import re
from pathlib import Path

import pytest

from api.changelog import APP_VERSION
from api.portal_changelog import PORTAL_VERSION

_BACKEND = Path(__file__).resolve().parents[1]
_PACKAGE_JSON = _BACKEND.parent / "frontend" / "package.json"


def test_frontend_package_version_matches_app_version():
    package = json.loads(_PACKAGE_JSON.read_text(encoding="utf-8"))
    assert package["version"] == APP_VERSION


@pytest.mark.parametrize(("file", "version"), [
    ("CHANGELOG_EN.md", APP_VERSION),
    ("CHANGELOG_FR.md", APP_VERSION),
    ("CHANGELOG_PORTAL_EN.md", PORTAL_VERSION),
    ("CHANGELOG_PORTAL_FR.md", PORTAL_VERSION),
])
def test_the_last_dated_notes_are_those_of_the_version(file, version):
    """A release takes its notes from its tag, where a forgotten title cannot be added any more."""
    text = (_BACKEND / file).read_text(encoding="utf-8")
    [last, *_] = re.findall(r"^## \[(.+)\] - \d{4}-\d\d-\d\d$", text, re.MULTILINE)
    assert last == version
