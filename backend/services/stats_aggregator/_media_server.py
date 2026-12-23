"""The media server, as the passes that complete the history ask it: many titles at once, and
nothing more once it is in trouble."""
import logging
import time

import httpx

from core.http_client import get_internal_client

logger = logging.getLogger("mediakeeper.stats.aggregator")

_TIMEOUT_SECONDS = 30.0
# As many refusals in a row, such as a revoked key or a server starting up, and nothing else will do.
_REFUSALS_BEFORE_STOPPING = 5
# Fewer when it only stays silent: each time takes the whole timeout.
_SILENCES_BEFORE_STOPPING = 2
# And in one pass, even if it answers in between: to tell one title it is silent on takes about six.
_SILENCES_IN_A_PASS = 8
# Batches refused in one pass, halves included: to tell one title it chokes on takes about six.
_REFUSED_BATCHES_IN_A_PASS = 20
# Such a title is asked about again a day later, so the next pass starts with the others.
_REFUSED_WAIT_SECONDS = 24 * 3600
_refused: dict[tuple[str, str], float] = {}  # (pass, item id) -> asked again from
# Ids asked for in one call: well under the length of a query a reverse proxy may refuse.
BATCH_SIZE = 100
# One title of the server, whichever it is.
_ANY_TITLE = {"Recursive": "true", "IncludeItemTypes": "Movie,Episode", "Limit": "1"}


class MediaServer:
    """Asked as few times as possible, and no more once it stops answering: what it said until
    then is right, and the next pass asks for the rest. ``task`` names that pass in the logs."""

    def __init__(self, url: str, api_key: str, task: str) -> None:
        self._url, self._headers, self._task = url, {"X-Emby-Token": api_key}, task
        self._client = get_internal_client()
        self._gone = False
        self._refusals = 0  # in a row
        self._refused_batches = 0  # in all
        self._silences = 0  # in all
        self._warned = False
        self.calls = 0

    async def items(self, path: str, params: dict[str, str]) -> list[dict] | None:
        """``None`` when it did not answer, which says nothing about the titles."""
        if self._gone:
            return None
        self.calls += 1
        items, most_in_a_row = None, _REFUSALS_BEFORE_STOPPING
        try:
            res = await self._client.get(
                f"{self._url}{path}", params=params, headers=self._headers, timeout=_TIMEOUT_SECONDS,
            )
            said = str(res.status_code)
            # An empty list says the titles are gone, a missing one says nothing.
            if res.status_code == 200:
                items = (res.json() or {}).get("Items")
        # Reached, it gave nothing to read to this question: it may well answer another.
        except httpx.ReadTimeout:
            said, most_in_a_row = "silence", _SILENCES_BEFORE_STOPPING
            self._silences += 1
        except (httpx.RemoteProtocolError, httpx.ReadError, httpx.DecodingError, ValueError) as exc:
            said = type(exc).__name__
        except Exception:
            self._gone = True
            logger.warning("[%s] media server unreachable, the rest is for later", self._task, exc_info=True)
            return None
        if items is not None:
            self._refusals = 0
            return items
        if not self._warned:
            logger.warning(
                "[%s] the media server gave no usable answer (%s), what it refuses is for later", self._task, said,
            )
        self._warned = True
        self._refusals += 1
        self._gone = self._refusals >= most_in_a_row or self._silences >= _SILENCES_IN_A_PASS
        return None

    async def any_title(self) -> list[dict] | None:
        """Empty when the server holds none at all, ``None`` when it does not answer that either."""
        return await self.items("/Items", _ANY_TITLE)

    async def titles(self, item_ids: list[str], fields: str) -> dict[str, dict]:
        """What the server says of each id, empty for one it does not hold. An id it was not
        asked about, or did not answer for, is absent.

        A batch refused by a server that answers anything else is cut in two, down to the title it
        chokes on: that one waits, and holds back no other."""
        now = time.monotonic()
        due = [item_id for item_id in item_ids if _refused.get((self._task, item_id), now) <= now]
        batches = [due[start:start + BATCH_SIZE] for start in range(0, len(due), BATCH_SIZE)]
        found: dict[str, dict] = {}
        while batches and not self._gone and self._refused_batches < _REFUSED_BATCHES_IN_A_PASS:
            batch = batches.pop(0)
            items = await self.items("/Items", {"Ids": ",".join(batch), "Fields": fields})
            if items is not None:
                found |= dict.fromkeys(batch, {}) | {str(item.get("Id") or ""): item for item in items}
                continue
            self._refused_batches += 1
            if await self.any_title() is None:
                continue
            if len(batch) == 1:
                _refused[self._task, batch[0]] = time.monotonic() + _REFUSED_WAIT_SECONDS
            else:
                half = len(batch) // 2
                batches[:0] = [batch[:half], batch[half:]]
        return found
