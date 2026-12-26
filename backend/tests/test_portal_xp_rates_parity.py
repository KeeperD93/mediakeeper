"""The amounts the first-login wizard shows vs the amounts the server pays.

The wizard's « How you move up » step spells figures (XP per hour watched, XP per
request, the day's cap, XP per day visited). They live once, in frontend/src/constants/portal.ts, and
this test is what keeps that copy honest: change a rule here and the step follows,
or this fails. A text that spells its own figure is what made the old « rating
earns XP » line wrong for months.
"""
import re
from pathlib import Path

import pytest

from api.portal.admin_debug import GrantXpRequest
from services.portal.xp._grants import DAILY_REQUEST_XP_CAP, XP_TABLE
from services.portal.xp._watch import WATCH_XP_PER_HOUR

_FRONT = Path(__file__).resolve().parents[2] / "frontend/src/constants"
_FRONT_CONSTANTS = _FRONT / "portal.ts"


def _rate(name: str) -> int:
    """Read one entry of the front's PORTAL_XP_RATES, e.g. ``WATCH_PER_HOUR: 20``."""
    source = _FRONT_CONSTANTS.read_text(encoding="utf-8")
    block = re.search(r"PORTAL_XP_RATES = Object\.freeze\(\{(.+?)\}\s*as const\)", source, re.S)
    assert block, "PORTAL_XP_RATES missing from the portal constants"
    match = re.search(rf"^\s*{name}: (\d+),", block.group(1), re.M)
    assert match, f"{name} missing from PORTAL_XP_RATES"
    return int(match.group(1))


@pytest.mark.parametrize(
    ("name", "served"),
    [
        ("WATCH_PER_HOUR", WATCH_XP_PER_HOUR),
        ("REQUEST", XP_TABLE["request_created"]),
        ("REQUEST_DAILY_CAP", DAILY_REQUEST_XP_CAP),
        ("DAILY_VISIT", XP_TABLE["daily_login"]),
        ("POLL_ANSWER", XP_TABLE["poll_answered"]),
    ],
)
def test_the_wizard_reads_the_amounts_the_server_pays(name: str, served: int) -> None:
    assert _rate(name) == served


def test_the_debug_page_sends_no_more_xp_than_the_server_takes() -> None:
    told = re.search(r"MAX_XP_CHANGE = (\d+)", (_FRONT / "adminDebug.ts").read_text(encoding="utf-8"))
    assert told
    bounds = GrantXpRequest.model_json_schema()["properties"]["amount"]
    assert (bounds["minimum"], bounds["maximum"]) == (-int(told[1]), int(told[1]))
