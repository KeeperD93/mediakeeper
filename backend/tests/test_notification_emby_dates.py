"""The date a notification announces, read from whatever shape the media server sends.

The parser used to cut the string by hand — drop the ``Z``, drop the fraction — then
stamp UTC on what was left. A date announced with an offset kept its numbers and lost
its offset: ``10:00+02:00`` was read as 10:00 UTC, two hours late, and that is the hour
the reader was told. ``fromisoformat`` reads every shape below on its own, including the
seven-digit fraction a .NET server writes, so the hour only has to be moved onto UTC.
"""
from datetime import UTC, datetime

import pytest

from services.notification_engine._common import _parse_date

# What the media server can put on an item, and the instant each one names.
_TEN_UTC = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
_EIGHT_UTC = datetime(2026, 1, 1, 8, 0, tzinfo=UTC)


@pytest.mark.parametrize(("raw", "instant"), [
    ("2026-01-01T10:00:00Z", _TEN_UTC),
    ("2026-01-01T10:00:00.1234567Z", _TEN_UTC),
    ("2026-01-01T10:00:00.123456Z", _TEN_UTC),
    # No zone at all: read as UTC, as the media server's own default.
    ("2026-01-01T10:00:00", _TEN_UTC),
    # The two the hand-cut parser got wrong, by two hours.
    ("2026-01-01T10:00:00+02:00", _EIGHT_UTC),
    ("2026-01-01T10:00:00.1234567+02:00", _EIGHT_UTC),
    ("2026-01-01T12:00:00-02:00", datetime(2026, 1, 1, 14, 0, tzinfo=UTC)),
])
def test_an_announced_hour_is_moved_onto_utc_not_relabelled(raw, instant):
    parsed = _parse_date(raw)
    assert parsed is not None
    assert parsed.tzinfo is not None, "a date without a zone would be compared blind"
    assert parsed.replace(microsecond=0) == instant


@pytest.mark.parametrize("raw", ["", None, "not a date", "2026-13-45T99:99:99Z", 12345])
def test_what_is_not_a_date_is_skipped_rather_than_raised(raw):
    """The caller walks a list of items: one unreadable date must not stop the run."""
    assert _parse_date(raw) is None
