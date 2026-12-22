"""Statuses, limits and answer codes of the titles marked as adult by hand."""
from typing import Final

MARK_PENDING: Final[str] = "pending"
MARK_CONFIRMED: Final[str] = "confirmed"
MARK_REJECTED: Final[str] = "rejected"

# Titles one member may have waiting for the admin at the same time.
MAX_PENDING_PER_MEMBER: Final[int] = 10

# What the reporter is told. A title already waiting reads like a fresh report, so
# a member never learns that somebody else reported it.
REPORT_RECEIVED: Final[str] = "received"
REPORT_ALREADY_REVIEWED: Final[str] = "already_reviewed"
REPORT_CONFIRMED: Final[str] = "confirmed"

ERR_TOO_MANY_PENDING: Final[str] = "too_many_pending_reports"
ERR_TITLE_UNAVAILABLE: Final[str] = "title_unavailable"
