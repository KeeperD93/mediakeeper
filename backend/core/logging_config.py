"""
Structured JSON logging for Mediakeeper.
Used when MK_DEBUG=false (production).
In debug mode the classic text format is kept for readability.
"""

import json
import logging
from datetime import datetime, timezone

from core.log_text import one_line

# Whatever ends up in a line, a file of the log stays one that opens.
_MAX_CHARS = 20_000
# The address of a page, with all that a link adds to it.
_MAX_ADDRESS_CHARS = 300


def _capped(text: str) -> str:
    """Cut in the middle: the end of a trace is what names the error."""
    if len(text) <= _MAX_CHARS:
        return text
    half = _MAX_CHARS // 2
    return f"{text[:half]}… ({len(text)} characters) …{text[-half:]}"


def shorten_addresses(record: logging.LogRecord) -> bool:
    """A filter for the lines uvicorn writes itself on the console of the container: the
    address is in them as it was asked, of any length."""
    if isinstance(record.args, tuple):
        record.args = tuple(
            one_line(arg, _MAX_ADDRESS_CHARS) if isinstance(arg, str) else arg for arg in record.args
        )
    return True


class JSONFormatter(logging.Formatter):
    """Format logs as JSON, one line per entry."""

    def format(self, record: logging.LogRecord) -> str:
        log_entry = {
            "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
            "level": record.levelname,
            "logger": record.name,
            "msg": _capped(record.getMessage()),
        }
        if record.exc_info and record.exc_info[0]:
            # The one ``LogRedactor`` cleaned, when it went by.
            log_entry["exception"] = _capped(record.exc_text or self.formatException(record.exc_info))
        if hasattr(record, "request_method"):
            log_entry["method"] = record.request_method
        if hasattr(record, "request_path"):
            log_entry["path"] = record.request_path
        return json.dumps(log_entry, ensure_ascii=False)
