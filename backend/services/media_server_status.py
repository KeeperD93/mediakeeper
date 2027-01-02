"""Whether the media server can be used, and why not.

One question for whoever needs to know: the health route, the Scheduler and its page, and the watch
that alerts when it is away.
"""
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from constants.emby_errors import EMBY_UNREACHABLE
from core.database import release_connection
from core.errors import CodedError
from core.http_client import get_internal_client
from services.settings import get_active_media_source

logger = logging.getLogger("mediakeeper.media_server")

WORKS = "ok"
NOT_CONFIGURED = "not_configured"
MISCONFIGURED = "misconfigured"
NO_ANSWER = "error"
# Any other answer, by its status: ``http_401`` for a key it refuses.
_HTTP = "http_"
_KEY_REFUSED = frozenset({"http_401", "http_403"})

# For a page that waits. A task has the time: a disk that wakes up is no outage.
_PAGE_TIMEOUT_SECONDS = 2.0
_TASK_TIMEOUT_SECONDS = 10.0


class EmbyUnavailable(CodedError):
    """Emby could not be asked, which is not the same as "it holds nothing"."""


async def ask_media_server(source: dict | None, timeout: float = _PAGE_TIMEOUT_SECONDS) -> str:
    """Give the connection of the session back before this."""
    if not source:
        return NOT_CONFIGURED
    url, api_key = (source.get("url") or "").rstrip("/"), source.get("api_key") or ""
    if not url or not api_key:
        return MISCONFIGURED
    client, headers = get_internal_client(), {"X-Emby-Token": api_key}
    try:
        response = await client.get(f"{url}/System/Info", headers=headers, timeout=timeout)
        if not response.is_success:
            # A proxy in front of it can hide that address alone: it is away when it refuses what the tasks read too.
            response = await client.get(f"{url}/Items", params={"Limit": 0}, headers=headers, timeout=timeout)
    except Exception as exc:
        # The class only: the message can hold the address.
        logger.warning("The media server does not answer: %s", type(exc).__name__)
        return NO_ANSWER
    return WORKS if response.is_success else f"{_HTTP}{response.status_code}"


async def media_server_status(db: AsyncSession, timeout: float = _TASK_TIMEOUT_SECONDS) -> str:
    source = await get_active_media_source(db)
    await release_connection(db)
    return await ask_media_server(source, timeout)


def is_away(status: str) -> bool:
    """One that was never set up is not."""
    return status == NO_ANSWER or status.startswith(_HTTP)


def reason_of(status: str) -> str:
    """What an alert says of one that is away."""
    if status == NO_ANSWER:
        return "does not answer"
    if status in _KEY_REFUSED:
        return "refuses the API key of MediaKeeper"
    return f"answers with an error ({status.removeprefix(_HTTP)})"


async def need_media_server(db: AsyncSession) -> None:
    """Raise when it is away: a task would find an empty library, and pass for a success."""
    if is_away(await media_server_status(db)):
        raise EmbyUnavailable(EMBY_UNREACHABLE)
