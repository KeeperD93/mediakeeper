"""« Today » and « this month » come from the clock of the instance, never from a day cut by hand in UTC."""
import re
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[1]
# A day or a month taken straight off the current time, or written out from any moment.
_CUT_BY_HAND = re.compile(
    r"""(?:\bnow|now\([^()]*\))\s*\.(?:date\(\)|replace\([^()]*\b(?:day|hour)=)
        |\.strftime\(["']%Y-%m(?:-%d)?["']\)
        |:%Y-%m(?:-%d)?\}""", re.X,
)
_ALLOWED = {
    "services/instance_time.py",  # the offsets of the zones to choose from, before there is one
    "services/portal/_leaderboard_periods.py",  # cuts the moment it is given, already on that clock
    "services/portal/requests_quota.py",  # names the month, on that clock
    "services/portal/xp/_grants.py",  # names the day, on that clock
    "services/portal/trophy_rules/_load.py",  # names the month whose rankings it keeps, on that clock
    "services/portal/progress_notifications.py",  # names the month it told, on that clock
    "services/portal/year_in_review/_invitation.py",  # names the month they looked back in, on that clock
    "services/scheduler/_scheduler.py",  # the day of the server: once a day is enough
    "services/logs/_rotation.py",  # names of files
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
