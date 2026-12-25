"""« Today » and « this month » come from the clock of the instance, never from a day cut by hand in UTC."""
import re
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[1]
# A day or a month taken straight off the current time: `now` alone is one in UTC.
_CUT_BY_HAND = re.compile(
    r"""(?:\bnow|now\((?:UTC|timezone\.utc)\))\s*
        \.(?:date\(\)|replace\((?:day|hour)=|strftime\(["']%Y-%m(?:-%d)?["']\))""", re.X,
)
_ALLOWED = {
    "services/instance_time.py",  # the offsets of the zones to choose from, before there is one
    "services/portal/_leaderboard_periods.py",  # cuts the moment it is given, already on that clock
}


def test_no_day_or_month_is_cut_by_hand_in_utc():
    found = {
        path.relative_to(_BACKEND).as_posix()
        for folder in ("api", "core", "services")
        for path in (_BACKEND / folder).rglob("*.py")
        if _CUT_BY_HAND.search(path.read_text(encoding="utf-8"))
    }
    # Equal, not included: an entry that no longer matches would hide the next one.
    assert found == _ALLOWED
