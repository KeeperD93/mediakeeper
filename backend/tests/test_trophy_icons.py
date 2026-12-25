"""Every trophy of the catalogue has its icon: a screen shows a question mark or a cup for one it does not know."""
import re
from pathlib import Path

from services.portal.achievement_defs import ACHIEVEMENT_DEFS

ICON_MAP = Path(__file__).resolve().parents[2] / "frontend/src/utils/portal/iconMap.js"


def test_the_interface_knows_the_icon_of_every_trophy():
    _, _, table = ICON_MAP.read_text(encoding="utf-8").partition("export const ICON_MAP = {")
    known = set(re.findall(r"^  (\w+),$", table.partition("}")[0], re.MULTILINE))
    assert len(known) > 50
    assert {trophy["icon"] for trophy in ACHIEVEMENT_DEFS} - known == set()
