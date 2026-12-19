"""The three UTC rules of ``core.datetimes``, and what tells them apart.

``assume_utc`` and ``to_utc`` agree on every comparison, so a test that only
compares them proves nothing. What separates them is the wall clock an aware
value keeps: the hour, the date and the weekday read off the result.
"""
from datetime import UTC, datetime, timedelta, timezone, tzinfo

import pytest

from core.datetimes import assume_utc, require_aware_utc, to_utc

TOKYO = timezone(timedelta(hours=9))
NAIVE = datetime(2026, 3, 1, 23, 30)
TOKYO_LATE = datetime(2026, 3, 1, 23, 30, tzinfo=TOKYO)


@pytest.mark.parametrize("rule", [assume_utc, to_utc, require_aware_utc])
def test_none_travels_through_untouched(rule):
    assert rule(None) is None


@pytest.mark.parametrize("rule", [assume_utc, to_utc])
def test_a_zone_less_datetime_is_read_as_utc(rule):
    settled = rule(NAIVE)

    assert settled == NAIVE.replace(tzinfo=UTC)
    assert settled.utcoffset() == timedelta(0)


def test_assume_utc_keeps_the_zone_a_value_carries():
    settled = assume_utc(TOKYO_LATE)

    assert settled is TOKYO_LATE
    # The wall clock stays Tokyo's: still late on 1 March, not early on the 2nd.
    assert (settled.hour, settled.day) == (23, 1)


def test_to_utc_moves_the_wall_clock_onto_utc():
    settled = to_utc(TOKYO_LATE)

    # Same moment as what assume_utc returns...
    assert settled == assume_utc(TOKYO_LATE)
    # ...but read on UTC it is the day before, 14:30. This is the difference
    # that matters to anything grouping by day.
    assert (settled.hour, settled.day) == (14, 1)
    # Either side of midnight UTC: 9:00 in Tokyo is 0:00 UTC the same day,
    # 8:00 is 23:00 UTC the day before — and 2026 is not a leap year.
    assert to_utc(datetime(2026, 3, 1, 9, 0, tzinfo=TOKYO)).day == 1
    assert to_utc(datetime(2026, 3, 1, 8, 0, tzinfo=TOKYO)).day == 28


def test_require_aware_utc_moves_an_aware_value_onto_utc():
    assert require_aware_utc(TOKYO_LATE) == TOKYO_LATE.astimezone(UTC)


def test_require_aware_utc_refuses_a_zone_less_datetime():
    with pytest.raises(ValueError, match="timezone_required"):
        require_aware_utc(NAIVE)


def test_require_aware_utc_refuses_a_zone_with_no_offset():
    class NoOffset(tzinfo):
        """A zone that answers None, which datetime treats as naive."""

        def utcoffset(self, dt):
            return None

        def tzname(self, dt):
            return "nope"

        def dst(self, dt):
            return None

    with pytest.raises(ValueError, match="timezone_required"):
        require_aware_utc(NAIVE.replace(tzinfo=NoOffset()))
