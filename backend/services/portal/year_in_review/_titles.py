"""The titles a year names, each told once with its page, its poster and its name."""
from collections import Counter, defaultdict
from collections.abc import Hashable
from typing import NamedTuple

from sqlalchemy.ext.asyncio import AsyncSession

from constants.tmdb_media import TMDB_MEDIA_MOVIE, TMDB_MEDIA_TV
from services.portal.media_title_localize import localize_titles
from services.portal.trophy_rules import EPISODE, MOVIE, Play, Player


class TitleKey(NamedTuple):
    """A title by its TMDB number: two copies of a film are one, two series of one name are two. By what its
    plays say of it when nothing tells its number."""

    media_type: str
    known_as: Hashable


def _named(play: Play) -> tuple[str, str | None]:
    return play.item_type, play.series_name if play.item_type == EPISODE else play.item_name


class Titles:
    """Hands out one line per title: the scenes that name the same one share it, and ``name`` asks for it once."""

    def __init__(self, player: Player) -> None:
        self._player = player
        # The number each name goes by, when it is that of a single film, or of a single series.
        numbers: dict[tuple[str, str | None], set[int]] = defaultdict(set)
        for play in player.plays:
            if number := self._number(play):
                numbers[_named(play)].add(number)
        self._only = {name: next(iter(found)) for name, found in numbers.items() if len(found) == 1}
        self._plays: dict[TitleKey, list[Play]] = defaultdict(list)
        for play in player.plays:
            if key := self.key_of(play):
                self._plays[key].append(play)
        self._lines: dict[TitleKey, dict] = {}

    def _number(self, play: Play) -> int | None:
        title = self._player.title_of(play)
        return title.tmdb_id if title else None

    def key_of(self, play: Play) -> TitleKey | None:
        if play.item_type == MOVIE:
            return TitleKey(TMDB_MEDIA_MOVIE, self._number(play) or self._only.get(_named(play)) or (play.item_name, play.item_id))
        if play.item_type == EPISODE and play.series_name is not None:
            return TitleKey(TMDB_MEDIA_TV, self._number(play) or self._only.get(_named(play)) or play.series_name)
        return None

    def called(self, key: TitleKey) -> str:
        """The name its last play bears."""
        play = self._plays[key][-1]
        return (play.item_name if key.media_type == TMDB_MEDIA_MOVIE else play.series_name) or ""

    def most(self, counts: Counter[TitleKey]) -> list[TitleKey]:
        """The first of ``counts`` first, then by name, as the statistics rank titles."""
        return sorted(counts, key=lambda key: (-counts[key], self.called(key), str(key.known_as)))

    def seconds(self, media_type: str) -> Counter[TitleKey]:
        """The time spent on each title of that kind."""
        return Counter({
            key: watched for key, plays in self._plays.items()
            if key.media_type == media_type and (watched := sum(play.watched_seconds for play in plays))
        })

    def line(self, key: TitleKey) -> dict:
        if key not in self._lines:
            self._lines[key] = self._told(key)
        return self._lines[key]

    def _told(self, key: TitleKey) -> dict:
        """With its page and its poster once a play proves which title it was: a media server installed
        again gives its ids to others. The poster is that of a copy it still has."""
        line = {
            "title": self.called(key), "media_type": key.media_type, "tmdb_id": None, "emby_item_id": None, "poster_url": None,
        }
        for play in reversed(self._plays[key]):
            if title := self._player.title_of(play):
                line["tmdb_id"] = title.tmdb_id
                if not title.removed:
                    line |= {"emby_item_id": play.index_id, "poster_url": f"/api/emby/image/{play.index_id}?type=Primary"}
                    break
        return line

    def seen(self, key: TitleKey) -> int:
        """How many times the film was watched to its end, or how many different episodes of the series were."""
        finished = [play for play in self._plays[key] if play.completed_at]
        return len(finished if key.media_type == TMDB_MEDIA_MOVIE else {self._player.apart(play) for play in finished})

    async def name(self, db: AsyncSession, lang: str) -> None:
        """Every line handed out so far, in the language of the reader. It may wait for TMDB, and gives
        the connection back before."""
        lines = list(self._lines.values())
        named = await localize_titles(db, lines, lang, item_key="emby_item_id")
        for line, told in zip(lines, named, strict=True):
            line["title"] = told["title"]
