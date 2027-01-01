"""The titles of the media server that answer a question of ours, such as "which ones lack a language".

It cannot answer itself: its whole library is read for it, in the background, and what was found is
remembered a few minutes. A page is given as soon as it is full, with how many were found so far."""
import asyncio
import math
import time
from collections.abc import Callable, Hashable, Mapping

import httpx

from core.async_utils import safe_create_task

from ._constants import logger

_READ_AT_ONCE = 200
_REMEMBERED_S = 300
# A page that follows the count hears that it stopped, rather than begin another reading each time.
_REMEMBERED_WHEN_PARTIAL_S = 10
_MOST_REMEMBERED = 8


class Listing:
    """``fits``: whether a title, as the media server gives it, answers the question."""

    def __init__(
        self, client: httpx.AsyncClient, url: str, headers: Mapping[str, str], among: Mapping[str, str],
        fits: Callable[[dict], object],
    ) -> None:
        self._client, self._url, self._headers = client, f"{url}/Items", headers
        self._fits = fits
        self._ids: list[str] = []
        self._grew = asyncio.Condition()
        self.counting = True
        self.partial = False
        self.good_until = math.inf
        self.reading = safe_create_task(self._read(among), name="subtitles.listing", logger=logger)

    async def _ask(self, fields: str, **params: str | int) -> dict:
        res = await self._client.get(
            self._url, params={"Fields": fields, **params}, headers=self._headers, timeout=30.0,
        )
        if res.status_code != 200:
            raise ConnectionError(f"HTTP {res.status_code}")
        return res.json()

    async def _read(self, among: Mapping[str, str]) -> None:
        seen: set[str] = set()
        start = total = 0
        whole = False
        try:
            while not whole:
                answer = await self._ask(
                    "MediaSources,MediaStreams", **among, Recursive="true", SortBy="SortName", SortOrder="Ascending",
                    EnableTotalRecordCount="true", StartIndex=start, Limit=_READ_AT_ONCE,
                )
                items = answer.get("Items") or []
                start, total = start + len(items), answer.get("TotalRecordCount") or 0
                new = {item["Id"]: item for item in items if item["Id"] not in seen}
                seen.update(new)
                async with self._grew:
                    self._ids += [item_id for item_id, item in new.items() if self._fits(item)]
                    self._grew.notify_all()
                # Some versions announce no total: the last page is then the one that brings nothing new.
                whole = 0 < total <= start or not new
        except Exception as exc:
            logger.warning("[opensubtitles] Library read up to title %s only: %r", start, exc)
        finally:
            self.partial = not whole or start < total
            self.good_until = time.monotonic() + (_REMEMBERED_WHEN_PARTIAL_S if self.partial else _REMEMBERED_S)
            async with self._grew:
                self.counting = False
                self._grew.notify_all()

    async def page(self, start: int, limit: int) -> tuple[list[dict], dict]:
        """The titles from ``start`` on, as they are now, then how many there are: more than that while
        ``counting``, or when the media server stopped before the end (``partial``)."""
        shown: dict[str, dict] = {}
        while True:
            async with self._grew:
                await self._grew.wait_for(lambda: not self.counting or len(self._ids) >= start + limit)
            wanted = self._ids[start:start + limit]
            asked = [item_id for item_id in wanted if item_id not in shown]
            if not asked:
                break
            answer = await self._ask("MediaSources,MediaStreams,Path,ProviderIds", Ids=",".join(asked))
            now = {item["Id"]: item for item in answer.get("Items") or []}
            shown |= {item_id: now[item_id] for item_id in asked if item_id in now and self._fits(now[item_id])}
            # Gone, or completed meanwhile: it leaves its place to the next.
            left = {item_id for item_id in asked if item_id not in shown}
            self._ids = [item_id for item_id in self._ids if item_id not in left]
        return (
            [shown[item_id] for item_id in wanted],
            {"total": len(self._ids), "counting": self.counting, "partial": self.partial},
        )


_listings: dict[Hashable, Listing] = {}


def listing(question: Hashable, begin: Callable[[], Listing]) -> Listing:
    """The one remembered for this question, or a new one."""
    now = time.monotonic()
    for asked, one in list(_listings.items()):
        if one.good_until <= now:
            del _listings[asked]
    found = _listings.pop(question, None) or begin()
    _listings[question] = found  # the last one asked for comes last
    while len(_listings) > _MOST_REMEMBERED:
        _listings.pop(next(iter(_listings))).reading.cancel()
    return found
