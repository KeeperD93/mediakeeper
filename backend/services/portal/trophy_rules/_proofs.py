"""Which works of the libraries a player has watched to the end, and by which plays.

A play keeps the id and the names its title had then. The title may have been replaced, moved or
renamed since, and its id given to another: an id alone proves nothing, two clues that agree do.
"""
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
from functools import cached_property

from sqlalchemy import Row

from services.title_evidence import (
    Clues,
    plain,
    same_episode,
    same_runtime,
    same_title,
)

from ._play import EPISODE, MOVIE, FinishedPlay, Title, plain_name
from ._works import Inventory, Work, Works, clues_of, is_another


class Proofs:
    def __init__(self, inventory: Inventory, finished: Iterable[FinishedPlay], known: Mapping[str, Title]) -> None:
        """``known``: what the title index says of the films played, or said before they left."""
        self._titles, self._known = inventory.titles, known
        self.works = Works(inventory.titles, inventory.index)
        # The plays that prove each work. No title may stand for it any more, or yet.
        self.seen: dict[Work, list[FinishedPlay]] = defaultdict(list)
        for play in finished:
            if play.item_type in (MOVIE, EPISODE):
                for work in filter(None, set(self._works_of(play))):
                    self.seen[work].append(play)

    @cached_property
    def _by_id(self) -> dict[str, list[Row]]:
        by_id = defaultdict(list)
        for title in self._titles:
            by_id[title.item_id].append(title)
        return by_id

    @cached_property
    def _films(self) -> dict[str, list[Row]]:
        films = defaultdict(list)
        for title in self._titles:
            if title.item_type != EPISODE:
                films[plain(title.name)].append(title)
        return films

    @cached_property
    def _series(self) -> dict[tuple[str | None, str | None], Row]:
        """An episode of each series, by the id and the name it bears."""
        return {(title.series_id, title.series_key): title for title in self._titles if title.item_type == EPISODE}

    @cached_property
    def _places(self) -> dict[tuple, list[Row]]:
        places = defaultdict(list)
        for title in self._titles:
            if title.item_type == EPISODE and title.series_key:
                places[title.series_key, title.season_number, title.episode_number].append(title)
        return places

    @cached_property
    def _titled(self) -> dict[tuple[str, str], set[Work | None]]:
        """The episodes by the title they bear in their series: all that an import may have kept."""
        titled = defaultdict(set)
        for title in self._titles:
            if title.item_type == EPISODE and title.series_key:
                titled[title.series_key, plain(title.name)].add(self.works.of(title))
        return titled

    def _works_of(self, play: FinishedPlay) -> Iterator[Work | None]:
        same_id = [title for title in self._by_id.get(play.item_id, ()) if title.item_type == play.item_type]
        # Nearly always, nothing moved since: no name is then compared to another.
        if same_id and all(_is_untouched(title, play) for title in same_id):
            yield from map(self.works.of, same_id)
        elif play.item_type == EPISODE:
            yield from self._episode(play, same_id)
        else:
            yield from self._film(play, same_id)

    def _film(self, play: FinishedPlay, same_id: list[Row]) -> Iterator[Work | None]:
        """By two of these: its id, its name and its length to the second."""
        name, played = plain_name(play.item_name), _clues(play)
        for title in same_id:
            if plain(title.name) == name or same_runtime(played, clues_of(title)):
                yield self.works.of(title)
        for title in self._films.get(name, ()):
            if same_runtime(played, clues_of(title)):
                yield self.works.of(title)
        known = self._known.get(play.item_id)
        if known and known.tmdb_id and not known.is_series and plain_name(known.name) == name:
            yield "film", known.tmdb_id

    def _episode(self, play: FinishedPlay, same_id: list[Row]) -> Iterator[Work | None]:
        name, played = plain_name(play.series_name) or None, _clues(play)
        season, number = place = play.season_number, play.episode_number
        found = False
        for title in same_id:
            in_place = (title.season_number, title.episode_number) == place and same_runtime(played, clues_of(title))
            in_series = (title.series_id, title.series_key) == (play.series_id, name)
            if in_place or in_series and same_title(played, clues_of(title)):
                found = True
                yield self.works.of(title)
        if season is None or number is None:
            # Imported without its place. « Episode 1 » is anybody's, and a title borne twice says neither.
            if name and same_title(played, played) and len(alike := self._titled.get((name, plain_name(play.item_name)), ())) == 1:
                yield from alike
            return
        if not season:
            return
        there = self._places.get((name, season, number), []) if name else []
        # Made again, a series has another id: its episodes tell it from any other of that name.
        for title in there:
            if same_episode(played, clues_of(title)):
                found = True
                yield self.works.of(title)
        # Its series is still there: its place in it then says enough, whatever became of the file. Unless
        # its id went to another of that name, whose episode there bears another title and another length.
        if not found and play.series_id and (sibling := self._series.get((play.series_id, name))) and not any(
            title.series_id == play.series_id and is_another(played, clues_of(title)) for title in there
        ):
            yield self.works.at(sibling, (season, number), play.item_name)


def _clues(play: FinishedPlay) -> Clues:
    return Clues.of([play.item_name], [play.length_ticks])


def _is_untouched(title: Row, play: FinishedPlay) -> bool:
    if title.item_type != EPISODE:  # Without a number, another copy may stand for another work.
        return title.name == play.item_name and title.tmdb_id is not None
    return (
        (title.name, title.series_id, title.season_number, title.episode_number)
        == (play.item_name, play.series_id, play.season_number, play.episode_number)
        and title.series_key == (plain_name(play.series_name) or None)
    )
