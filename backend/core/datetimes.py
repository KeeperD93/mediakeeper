"""Settling the time zone of a datetime, with one named rule per behaviour.

The database hands datetimes back without a zone on SQLite (the test
environment) and with one on PostgreSQL, so anything that compares two
moments has to settle the zone first. The codebase grew nine private copies
of that step under five names; they are not interchangeable, hence three
functions rather than one:

- ``assume_utc`` leaves an aware datetime in its own zone. Use it when the
  value is only compared, or handed back as it was stored.
- ``to_utc`` moves an aware datetime onto UTC. Use it when the value is then
  read field by field (hour, date, weekday) or grouped by day: those read the
  wall clock of whatever zone the value carries.
- ``require_aware_utc`` refuses a naive datetime instead of guessing. Use it
  at an API boundary, where a missing zone is the caller's mistake.

``None`` travels through all three untouched, so a nullable column needs no
guard at the call site.
"""
from datetime import UTC, datetime


def assume_utc(value: datetime | None) -> datetime | None:
    """Read a zone-less datetime as UTC; leave one that has a zone alone."""
    if value is None:
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def to_utc(value: datetime | None) -> datetime | None:
    """Read a zone-less datetime as UTC; move one that has a zone onto UTC."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def require_aware_utc(value: datetime | None) -> datetime | None:
    """Move a datetime onto UTC, refusing one that carries no usable zone.

    Raises ``ValueError("timezone_required")``: the API layer turns that code
    into its own error, so the message never reaches a client as-is.
    """
    if value is None:
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timezone_required")
    return value.astimezone(UTC)
