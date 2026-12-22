"""The actions an XP bonus can be limited to vs the actions that pay.

The bonus form offers a list of its own, in frontend/src/constants/xpActions.ts: a name
the server never grants would sell the admin a bonus that pays nothing, a missing one
would hide an action that does.
"""
import re
from pathlib import Path

from services.portal.xp._grants import ACHIEVEMENT_XP_ACTION, ACTIVITY_XP_ACTIONS
from services.portal.xp._watch import WATCH_XP_ACTIONS

_FRONT_CONSTANTS = Path(__file__).resolve().parents[2] / "frontend/src/constants/xpActions.ts"


def _offered(name: str) -> set[str]:
    source = _FRONT_CONSTANTS.read_text(encoding="utf-8")
    block = re.search(rf"\b{name}: readonly string\[\] = Object\.freeze\(\[(.+?)\]\)", source, re.S)
    assert block, f"{name} missing from the XP action constants"
    return set(re.findall(r"'(\w+)'", block.group(1)))


def test_a_bonus_offers_exactly_the_actions_that_pay() -> None:
    assert _offered("XP_ACTIONS") == {ACHIEVEMENT_XP_ACTION, *ACTIVITY_XP_ACTIONS}


def test_a_library_leaves_exactly_the_watch_actions() -> None:
    assert _offered("WATCH_XP_ACTIONS") == set(WATCH_XP_ACTIONS.values())
