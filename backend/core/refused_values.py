"""A value the database has no place for, sent by a page that never sends one: refused as any other, in one line of
the log. Without this, each was an error of the server, and a trace with everything that was being written."""
import logging
from typing import Final

from fastapi import Request
from fastapi.responses import JSONResponse

from core.log_redaction import safe_request_url

logger = logging.getLogger("mediakeeper")

# Of the SQLSTATE codes of PostgreSQL: too long a text, too large a number, a date out of the calendar, a null character,
# and what its driver refuses before asking. The others of their class, as a division by zero, are errors of ours.
_REFUSED: Final = frozenset({"22000", "22001", "22003", "22007", "22008", "22021"})
_STATEMENT_LENGTH = 120


async def refused_value_handler(request: Request, exc: Exception) -> JSONResponse:
    """Of a ``DBAPIError``."""
    state = getattr(getattr(exc, "orig", None), "sqlstate", None)
    if state not in _REFUSED or request.scope["type"] != "http":
        raise exc  # for the handler of every other error, or for the socket that closes on it
    statement = " ".join((getattr(exc, "statement", None) or "").split())
    # Neither the values nor the message of the driver, which repeats the one it refuses.
    logger.warning(
        "[DB] %s %s refused, a value has no place in the database (%s): %s",
        request.method, safe_request_url(request), state, statement[:_STATEMENT_LENGTH],
    )
    return JSONResponse(status_code=422, content={"detail": "invalid_value"})
