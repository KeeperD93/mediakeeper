"""The titles a year names, each told once with its page, its poster and its name."""
from collections import defaultdict
from typing import NamedTuple

from sqlalchemy.ext.asyncio import AsyncSession

from constants.tmdb_media import TMDB_MEDIA_MOVIE, TMDB_MEDIA_TV
from services.portal.media_title_localize import localize_titles
from services.portal.trophy_rules import EPISODE, MOVIE, Play, Player


class TitleKey(NamedTuple):
    """What the statistics rank on one line: a film under one name and one id, a series under its name."""

    media_type: str
    name: str
    item_id: str | None = None

    @classmethod
    def of(cls, play: Play) -> "TitleKey | None":
        if play.item_type == MOVIE:
            return cls(TMDB_MEDIA_MOVIE, play.item_name, play.item_id)
        if play.item_type == EPISODE and play.series_name is not None:
            return cls(TMDB_MEDIA_TV, play.series_name)
        return None


class Titles:
    """Hands out one line per title: the scenes that name the same one share it, and ``name`` asks for it once."""

    def __init__(self, player: Player) -> None:
        self._player = player
        self._plays: dict[TitleKey, list[Play]] = defaultdict(list)
        for play in player.plays:
            if key := TitleKey.of(play):
                self._plays[key].append(play)
        self._lines: dict[TitleKey, dict] = {}

    def line(self, key: TitleKey) -> dict:
        if key not in self._lines:
            self._lines[key] = self._told(key)
        return self._lines[key]

    def _told(self, key: TitleKey) -> dict:
        """With its page and its poster once a play proves which title it was: a media server installed
        again gives its ids to others."""
        line = {
            "title": key.name, "media_type": key.media_type, "tmdb_id": None, "emby_item_id": None, "poster_url": None,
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
