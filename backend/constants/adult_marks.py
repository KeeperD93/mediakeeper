"""Statuses, limits and answer codes of the titles marked as adult by hand."""
from typing import Final

MARK_PENDING: Final[str] = "pending"
MARK_CONFIRMED: Final[str] = "confirmed"
MARK_REJECTED: Final[str] = "rejected"

STATUS_PATTERN: Final[str] = f"^({MARK_PENDING}|{MARK_CONFIRMED}|{MARK_REJECTED})$"
# A title never goes back to waiting: undoing a confirmation rejects it.
DECISION_PATTERN: Final[str] = f"^({MARK_CONFIRMED}|{MARK_REJECTED})$"

# Upper bound of an INTEGER column: past it, PostgreSQL refuses the query.
MAX_DB_INT: Final[int] = 2_147_483_647

# Titles one member may have waiting for the admin at the same time.
MAX_PENDING_PER_MEMBER: Final[int] = 10

# What the reporter is told. A title already waiting reads like a fresh report: the
# answer never says that somebody else reported it.
REPORT_RECEIVED: Final[str] = "received"
REPORT_ALREADY_REVIEWED: Final[str] = "already_reviewed"
REPORT_CONFIRMED: Final[str] = "confirmed"

ERR_TOO_MANY_PENDING: Final[str] = "too_many_pending_reports"
ERR_TITLE_UNAVAILABLE: Final[str] = "title_unavailable"
ERR_MARK_NOT_FOUND: Final[str] = "adult_mark_not_found"
ERR_MARK_ALREADY_REVIEWED: Final[str] = "adult_mark_already_reviewed"
