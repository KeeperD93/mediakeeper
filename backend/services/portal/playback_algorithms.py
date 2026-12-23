"""When a play that never closed is taken to have ended."""
from datetime import datetime, timedelta

# The cap the collector itself uses to reap orphaned rows.
OPEN_SESSION_FALLBACK = timedelta(hours=4)


def effective_end(started_at: datetime, ended_at: datetime | None) -> datetime:
    """Closed sessions use ``ended_at``; open ones get a bounded fallback."""
    return ended_at if ended_at is not None else started_at + OPEN_SESSION_FALLBACK
