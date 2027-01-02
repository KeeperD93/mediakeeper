"""The season and the episodes of each file of a series, told by its name, or by what TMDB knows of it."""
from collections.abc import Mapping, Sequence
from itertools import count
from typing import NamedTuple

from constants.media_names import Why

from ._read import Told, fill_bare_numbers
from ._selection import Clue

# What TMDB knows of the seasons in use, by number: ``None`` for one it did not answer about.
type Episodes = Mapping[int, Mapping[int, dict] | None]


class Wish(NamedTuple):
    """What was decided by hand for a file."""
    season: int | None = None
    # One number is left out before it, and it holds two episodes: the next ones follow.
    skips_one: bool = False
    holds_two: bool = False


class Seat(NamedTuple):
    """The place of a file in the series, and why it is to be checked."""
    season: int
    first: int | None
    last: int | None
    why: Why | None = None


def _season_of_date(date: str, seasons: Sequence[dict]) -> int | None:
    """The season on air that day: a daily show often numbers them by year."""
    if any(one["number"] == int(date[:4]) for one in seasons):
        return int(date[:4])
    return max((one["number"] for one in seasons if "" < one.get("date", "") <= date), default=None)


def seat_files(
    clues: Sequence[Clue], wishes: Sequence[Wish], season: int | None, seasons: Sequence[dict],
) -> list[Seat]:
    """The season of each file, and its number when its name tells it. ``season`` is the one chosen for them all."""
    usual = min((clue.told.season for clue in clues if clue.told.season), default=1)
    seats = [
        _seat(clue, season if wish.season is None else wish.season, usual, seasons)
        for clue, wish in zip(clues, wishes, strict=True)
    ]
    for one in seasons:
        mine = [i for i, seat in enumerate(seats) if seat.season == one["number"] and seat.first is not None]
        before = sum(other["episodes"] for other in seasons if other["number"] < one["number"])
        # In the folder of its season, a name may still count from the first one: all of them do, or none.
        # Alone, or with its season in its name, it is rather an episode TMDB does not have yet.
        if len(mine) > 1 and all(
            clues[i].told.season is None and max(before, one["episodes"]) < (seats[i].first or 0) <= before + one["episodes"]
            for i in mine
        ):
            for i in mine:
                seats[i] = _counted_on(seats[i], one["number"], before)
    return seats


def _seat(clue: Clue, chosen: int | None, usual: int, seasons: Sequence[dict]) -> Seat:
    told = clue.told
    if chosen is not None:
        return Seat(chosen, told.first, told.last)
    if told.season is not None:
        differs = clue.in_season_folder and clue.folder_season not in {None, told.season}
        return Seat(told.season, told.first, told.last, Why.SEASON_DIFFERS if differs else None)
    if clue.folder_season is not None:
        return Seat(clue.folder_season, told.first, told.last)
    aired = _season_of_date(clue.date, seasons) if clue.date else None
    if aired is not None:
        return Seat(aired, told.first, told.last)
    seat, left = Seat(usual, told.first, told.last, None if len(seasons) == 1 else Why.SEASON_GUESSED), told.first or 0
    for one in seasons:
        if left <= one["episodes"]:
            return seat if left == told.first or not left else _counted_on(seat, one["number"], (told.first or 0) - left)
        left -= one["episodes"]
    return seat


def _counted_on(seat: Seat, season: int, before: int) -> Seat:
    """The same file, numbered from the first episode of its season and no more from that of the series."""
    return Seat(season, (seat.first or 0) - before, (seat.last or 0) - before, Why.COUNTED_ON)


def number_files(
    seats: Sequence[Seat], clues: Sequence[Clue], names: Sequence[str], wishes: Sequence[Wish],
    episodes: Episodes, start: int | None,
) -> list[Seat]:
    """Give a number to the files that tell none: their date, a bare number, or the order of the list.

    ``start`` is the number the first of each season takes, the others keeping their distance to it.
    """
    def is_episode(season: int | None, number: int) -> bool:
        known = episodes.get(season or 0)
        return known is None or number in known

    told, alone = fill_bare_numbers([Told(seat.season, seat.first, seat.last) for seat in seats], names, is_episode)
    seats = [
        seat._replace(
            first=one.first, last=one.last,
            why=Why.NUMBER_ALONE if i in alone and one.first is not None else seat.why,
        )
        for i, (seat, one) in enumerate(zip(seats, told, strict=True))
    ]
    for season in {seat.season for seat in seats}:
        mine = [i for i, seat in enumerate(seats) if seat.season == season]
        for i, seat in _numbered([(seats[i], clues[i].date, wishes[i]) for i in mine], episodes.get(season) or {}, start, mine):
            seats[i] = seat
    return seats


def _numbered(files: Sequence[tuple[Seat, str | None, Wish]], known: Mapping[int, dict], start: int | None, places: Sequence[int]):
    dates = {one.get("date"): number for number, one in known.items()}
    found: list[Seat] = []
    for seat, date, _ in files:
        if seat.first is None and date:
            day = dates.get(date)
            seat = seat._replace(first=day, last=day, why=seat.why if day else Why.NO_NUMBER)
        found.append(seat)
    taken = {number for seat in found if seat.first is not None for number in range(seat.first, (seat.last or seat.first) + 1)}
    free = (number for number in (sorted(known) or count(1)) if number not in taken)
    for i, seat in enumerate(found):
        if seat.first is None and seat.why is not Why.NO_NUMBER:
            number = next(free, None)
            found[i] = seat._replace(first=number, last=number, why=Why.BY_ORDER if number is not None else Why.NO_NUMBER)
    numbers = [seat.first for seat in found if seat.first is not None]
    shift = start - min(numbers) if start is not None and numbers else 0
    for place, seat, (_, _, wish) in zip(places, found, files, strict=True):
        if seat.first is not None and seat.last is not None:
            shift += wish.skips_one
            seat = seat._replace(first=seat.first + shift, last=seat.last + shift + wish.holds_two)
            shift += wish.holds_two
        yield place, seat
