"""The media server, as the passes that complete the history ask it: many titles at once, and
nothing more once it is in trouble."""
import logging

from core.http_client import get_internal_client

logger = logging.getLogger("mediakeeper.stats.aggregator")

_TIMEOUT_SECONDS = 30.0
# As many refusals in a row, such as a revoked key or a server starting up, and nothing else will do.
_REFUSALS_BEFORE_STOPPING = 5
# Ids asked for in one call: well under the length of a query a reverse proxy may refuse.
BATCH_SIZE = 100


class MediaServer:
    """Asked as few times as possible, and no more once it stops answering: what it said until
    then is right, and the next pass asks for the rest. ``task`` names that pass in the logs."""

    def __init__(self, url: str, api_key: str, task: str) -> None:
        self._url, self._headers, self._task = url, {"X-Emby-Token": api_key}, task
        self._client = get_internal_client()
        self._gone = False
        self._refusals = 0  # in a row
        self._warned = False
        self.calls = 0

    async def items(self, path: str, params: dict[str, str]) -> list[dict] | None:
        """``None`` when it did not answer, which says nothing about the titles."""
        if self._gone:
            return None
        self.calls += 1
        try:
            res = await self._client.get(
                f"{self._url}{path}", params=params, headers=self._headers, timeout=_TIMEOUT_SECONDS,
            )
            # An empty list says the titles are gone, a missing one says nothing.
            if res.status_code == 200 and (items := (res.json() or {}).get("Items")) is not None:
                self._refusals = 0
                return items
        except Exception:
            self._gone = True
            logger.warning("[%s] media server unreachable, the rest is for later", self._task, exc_info=True)
            return None
        if not self._warned:
            logger.warning(
                "[%s] the media server answered %s, what it refuses is for later", self._task, res.status_code,
            )
        self._warned = True
        self._refusals += 1
        self._gone = self._refusals == _REFUSALS_BEFORE_STOPPING
        return None

    async def titles(self, item_ids: list[str], fields: str) -> dict[str, dict]:
        """What the server says of each id, empty for one it does not hold. An id it was not
        asked about, or did not answer for, is absent."""
        found: dict[str, dict] = {}
        for start in range(0, len(item_ids), BATCH_SIZE):
            batch = item_ids[start:start + BATCH_SIZE]
            items = await self.items("/Items", {"Ids": ",".join(batch), "Fields": fields})
            if items is not None:
                found |= dict.fromkeys(batch, {}) | {str(item.get("Id") or ""): item for item in items}
        return found
