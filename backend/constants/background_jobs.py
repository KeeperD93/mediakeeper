"""Codes a failed background scan or audit reports in place of its exception text."""
from __future__ import annotations

from typing import Final

SCAN_FAILED: Final[str] = "scan_failed"
NO_SOURCE: Final[str] = "no_source"
AUDIT_FAILED: Final[str] = "audit_failed"

# The error of a scheduled run that was cut because it did not end, where the others have the name of their exception.
TASK_CUT_SHORT: Final[str] = "TimeLimitReached"

# The code of the last health scan, empty when it read the whole library. The process that
# runs the scheduled one is not the one that answers the page.
HEALTH_SCAN_ERROR_SETTING: Final[str] = "healthcheck.last_scan_error"

# Set while the last thing the monitoring channel heard of the media server is its outage.
EMBY_OUTAGE_TOLD_SETTING: Final[str] = "monitoring.emby_outage_told"
