"""What TMDB knows of the titles of a selection, asked a few questions at once and only once each."""
import asyncio
import re
import unicodedata
from collections.abc import Awaitable, Callable, Sequence
from typing import Final, NamedTuple

from cachetools import TTLCache
from sqlalchemy.ext.asyncio import AsyncSession

from constants.media_names import UNTITLED
from services.tmdb import (
    get_season_episodes,
    get_tv_seasons,
    release_before_tmdb,
    search_movie,
    search_tv,
)
from services.tmdb_orders import get_episode_order, get_episode_orders

from ._read import Title

# A page asks again at each change made to it, and what TMDB says of a title hardly moves.
_ANSWERS: TTLCache[tuple, list[dict]] = TTLCache(maxsize=4_000, ttl=3_600)
_AT_ONCE: Final[int] = 4
# "Part 2", "CD 1": a file of something, and no film of that name.
_PART_RE: Final[re.Pattern[str]] = re.compile(r"(?:partie|part|cd|dis[ck]|disque|[eé]pisode|chapitre|chapter)\s*\d{1,3}", re.IGNORECASE)
# What a page can wait for: the rest is asked when it calls again.
_QUESTIONS_MAX: Final[int] = 60
# The other orders of a series that are looked into: a long one can have a dozen.
_ORDERS_MAX: Final[int] = 5


class AskLater(Exception):
    """Enough was asked for this time."""


class Found(NamedTuple):
    """The title TMDB gives for one that was read, the others it could be, and whether it is that one."""
    best: dict | None
    others: Sequence[dict] = ()
    is_sure: bool = False
    # It did not answer, which is not to say that it has no such title.
    is_silent: bool = False

    def shown(self) -> dict:
        return {"found": self.best, "others": list(self.others), "is_sure": self.is_sure}


def _letters(text: str) -> str:
    """What is left of a title once accents, signs and capitals are put aside."""
    apart = unicodedata.normalize("NFKD", text.casefold().replace("&", " and "))
    # A title made of signs alone keeps them.
    return "".join(filter(str.isalnum, apart)) or apart.strip()


def same_title(one: str, other: str) -> bool:
    """Whether two texts are one title, however it was typed: "Test.Show", "test show"."""
    return _letters(one) == _letters(other)


def _year_of(result: dict) -> int | None:
    return int(result["year"]) if re.fullmatch(r"\d{4}", result.get("year") or "") else None


def bears(result: dict, words: str) -> bool:
    return same_title(words, result["title"]) or same_title(words, result.get("original") or "")


def choose(results: list[dict], words: str, year: int | None) -> Found:
    """The result that bears this title, the most popular first as TMDB gives them.

    Sure when nothing else could be meant: this name and this year, or the only answer there is.
    """
    if not results:
        return Found(None)
    same = [one for one in results if bears(one, words)]
    if year is None:
        is_told = words.casefold() not in UNTITLED and not _PART_RE.fullmatch(words)
        return Found((same or results)[0], results, len(same) == 1 and is_told)
    # A release may be dated by another country.
    near = [one for one in same if abs((_year_of(one) or 0) - year) <= 1]
    near.sort(key=lambda one: _year_of(one) != year)
    that_year = [one for one in results if _year_of(one) == year]
    best = (near or that_year or same or results)[0]
    return Found(best, results, bool(near) or len(that_year) == len(results) == 1)


async def _films(words: str, year: int | None, *, language: str) -> list[dict] | dict:
    return await search_movie(words, language=language, year=year)


async def _series(words: str, year: int | None, *, language: str) -> list[dict] | dict:
    return await search_tv(words, language=language, year=year)


class Catalogue:
    """TMDB, for one call of a page."""

    def __init__(self, db: AsyncSession, language: str, questions: int = _QUESTIONS_MAX):
        self._db = db
        self._language = language
        self._left = questions
        self._few = asyncio.Semaphore(_AT_ONCE)
        # Nothing to hope from it: no key, or no answer to one of the questions.
        self.is_silent = False

    async def open(self) -> None:
        """Give the connection to the database back: TMDB may be long to answer."""
        self.is_silent = not await release_before_tmdb(self._db)

    async def _ask(
        self, ask: Callable[..., Awaitable[list[dict] | dict]], *about: str | int | None, is_extra: bool = False,
    ) -> list[dict] | None:
        """``is_extra``: left without an answer, it says nothing of TMDB, which answers the rest."""
        question = (ask, *about, self._language)
        known = _ANSWERS.get(question)
        if known is not None or self.is_silent:
            return known
        if not self._left:
            raise AskLater
        self._left -= 1
        async with self._few:
            # One that failed meanwhile: each of the others would wait as long.
            answer = {} if self.is_silent else await ask(*about, language=self._language)
        if isinstance(answer, dict):
            self.is_silent = self.is_silent or not is_extra
            return None
        _ANSWERS[question] = answer
        return answer

    async def find(self, titles: Sequence[Title], is_series: bool) -> Found:
        """The title meant by the name of the files and by that of their folder, the likeliest first."""
        kept = Found(None)
        for title in titles:
            found = await self._look_up(title, is_series)
            if kept.is_sure and found.is_sure and found.best != kept.best:
                # Each tells a title of its own.
                return kept._replace(is_sure=False)
            if found.is_sure or not kept.best:
                kept = found._replace(is_silent=found.is_silent or kept.is_silent)
        return kept

    async def _look_up(self, title: Title, is_series: bool) -> Found:
        guess = Found(None)
        for words in title.titles:
            results = await self._search(words, title.year, is_series)
            if results is not None and title.year and not any(bears(one, words) for one in results):
                # Dated by another country, perhaps: the only title of that year can be another one, as its "making of".
                found = self._by_another_year(results, await self._search(words, None, is_series), words, title.year)
            else:
                found = choose(results or [], words, title.year)
            if found is None or results is None:
                return guess._replace(is_silent=True)
            if found.is_sure:
                return found
            guess = guess if guess.best else found
        return guess

    @staticmethod
    def _by_another_year(of_that_year: list[dict], of_any: list[dict] | None, words: str, year: int) -> Found | None:
        """Choose when no title of that year bears this name, ``None`` when TMDB fell silent. Beside one that is of that
        year, under a name of its own, a namesake of the year before or after is only a guess."""
        if of_any is None:
            return None
        found = choose(of_any or of_that_year, words, year)
        is_dated_so = bool(found.best) and _year_of(found.best or {}) == year
        return found if is_dated_so or not of_that_year else found._replace(is_sure=False)

    async def _search(self, words: str, year: int | None, is_series: bool) -> list[dict] | None:
        return await self._ask(_series if is_series else _films, words.casefold(), year)

    async def seasons(self, series: int) -> list[dict] | None:
        return await self._ask(get_tv_seasons, series)

    async def elsewhere(self, series: int, season: int, last: int) -> list[dict] | None:
        """The episodes of a season TMDB does not have under this number, from the first of its other orders where this
        season goes at least as far as ``last``."""
        for order in (await self._ask(get_episode_orders, series, is_extra=True) or ())[:_ORDERS_MAX]:
            for one in await self._ask(get_episode_order, order["id"], is_extra=True) or ():
                if one["number"] == season and len(one["episodes"]) >= last:
                    return one["episodes"]
        return None

    async def episodes(self, series: int, season: int) -> list[dict] | None:
        return await self._ask(get_season_episodes, series, season)
