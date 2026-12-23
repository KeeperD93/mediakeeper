"""The night of the all-nighter on the clock of a zone."""
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from services.portal.trophy_rules import RULES, Play
from tests._trophy_rule_helpers import a_play, player_of, value_of

PARIS = ZoneInfo("Europe/Paris")


def _at(*parts: int) -> datetime:
    return datetime(*parts, tzinfo=UTC)


def _watched(start: datetime, end: datetime) -> Play:
    return a_play(start, ended_at=end, counted_seconds=int((end - start).total_seconds()))


@pytest.mark.parametrize(
    ("zone", "start", "end", "covers"),
    [
        (UTC, _at(2026, 1, 15, 22), _at(2026, 1, 16, 6), True),
        (UTC, _at(2026, 1, 15, 22, 1), _at(2026, 1, 16, 6), False),
        (UTC, _at(2026, 1, 15, 22), _at(2026, 1, 16, 5, 59), False),
        # Paris, winter: 21:00 to 05:00 UTC.
        (PARIS, _at(2026, 1, 15, 21), _at(2026, 1, 16, 5), True),
        (PARIS, _at(2026, 1, 15, 21, 1), _at(2026, 1, 16, 5), False),
        (PARIS, _at(2026, 1, 15, 21), _at(2026, 1, 16, 4, 59), False),
        (PARIS, _at(2026, 1, 15, 22), _at(2026, 1, 16, 6), False),
        # Paris, summer: 20:00 to 04:00 UTC.
        (PARIS, _at(2026, 7, 15, 20), _at(2026, 7, 16, 4), True),
        (PARIS, _at(2026, 7, 15, 21), _at(2026, 7, 16, 5), False),
        # The clocks go forward: a night of 7 real hours is enough.
        (PARIS, _at(2026, 3, 28, 21), _at(2026, 3, 29, 4), True),
        (PARIS, _at(2026, 3, 28, 21), _at(2026, 3, 29, 3, 59), False),
        # The clocks go back: a night of 9 real hours is needed.
        (PARIS, _at(2026, 10, 24, 20), _at(2026, 10, 25, 5), True),
        (PARIS, _at(2026, 10, 24, 20), _at(2026, 10, 25, 4, 59), False),
        # A longer chain holds the night somewhere inside it.
        (PARIS, _at(2026, 1, 14, 12), _at(2026, 1, 17, 12), True),
        # A chain crossing the end of the year.
        (PARIS, _at(2026, 12, 31, 21), _at(2027, 1, 1, 5), True),
    ],
)
def test_the_all_nighter_follows_the_clock(zone, start, end, covers):
    night = RULES["secret_allnight"].read(player_of([_watched(start, end)], zone))
    assert night.met(1) is covers
    if night_end := night.reached(1):
        assert start < night_end <= end
        assert night_end.astimezone(zone).hour == 6


@pytest.mark.parametrize(
    ("zone", "start"),
    [
        (UTC, datetime(1, 1, 1, tzinfo=UTC)),
        (ZoneInfo("America/New_York"), datetime(1, 1, 1, tzinfo=UTC)),
        (ZoneInfo("Asia/Tokyo"), datetime(9999, 12, 31, 12, tzinfo=UTC)),
    ],
)
def test_a_chain_at_the_edge_of_the_calendar_covers_no_night(zone, start):
    assert value_of("secret_allnight", [_watched(start, start + timedelta(hours=4))], zone) == 0
