"""The name each file of a selection should bear, where it comes from, and what is to be checked."""
import asyncio
import re
import string
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Collection, Mapping, Sequence
from typing import NamedTuple, Protocol

from constants.media_names import CUT_LABELS, NAME_WORDS, State, Why
from services.duplicate_versions import cuts_in, read_parts

from ._audio import audio_in, without_release_words
from ._catalogue import AskLater, Catalogue, Found, bears
from ._numbers import Seat, number_files, seat_files
from ._proposal import Asked, ChosenTitle, NamedFile, NamedTitle, Proposal
from ._read import Told, read_episode_title, read_title, stem_of
from ._selection import Clue, Group, Place, read_places
from ._write import Changes, Values, fill_model, write_name

_QUALITY_RE = re.compile(r"(?<![a-z0-9])(?:(?P<lines>\d{3,4})[pi]|4k|uhd)(?![a-z0-9])", re.IGNORECASE)


class Library(Protocol):
    """What somebody already has."""
    def among(self, shows: Sequence[dict]) -> list[dict]:
        """Those of these shows that are put away there."""
        ...

    def holds(self, show: dict, episodes: Collection[Told]) -> bool:
        """Whether one of these episodes of a show that is put away there is there too."""
        ...


class Selection(NamedTuple):
    """What is asked, where its files are, and what was read of them."""
    asked: Asked
    places: Sequence[Place]
    clues: Sequence[Clue]
    language: str
    today: str
    library: Library | None


async def propose(
    asked: Asked, places: Sequence[Place], neighbours: Mapping[tuple[str, ...], Collection[str]],
    catalogue: Catalogue, ignored: Sequence[str], language: str, today: str, library: Library | None = None,
) -> Proposal:
    """Name these files. ``neighbours`` holds the names already there, by ``Place.folder``, ``today`` the day here."""
    chosen = [file.title or asked.title for file in asked.files]
    clues, groups = read_places(places, ignored, asked.is_series, neighbours)
    selection = Selection(asked, places, clues, language, today, library)
    titled = [*_by_hand(chosen), *((group, None) for group in _without(groups, chosen))]
    told = await asyncio.gather(*(_name_group(selection, catalogue, group, title) for group, title in titled))
    files = {i: file.model_copy(update={"title": n}) for n, (_, named) in enumerate(told) for i, file in named.items()}
    return Proposal(
        files=_tell_apart([files[i] for i in range(len(places))], places, neighbours),
        titles=[title for title, _ in told],
        is_silent=catalogue.is_silent,
        is_partial=any(file.state is State.WAITING for file in files.values()),
    )


def _by_hand(chosen: Sequence[ChosenTitle | None]) -> list[tuple[Group, ChosenTitle]]:
    """The files whose title was picked, those of one title together."""
    members = defaultdict(list)
    titles = {}
    for i, title in enumerate(chosen):
        if title:
            key = (title.is_series, title.id, title.title)
            titles[key] = title
            members[key].append(i)
    return [(Group(title.is_series, [], members[key], {}), title) for key, title in titles.items()]


def _without(groups: Sequence[Group], chosen: Sequence[ChosenTitle | None]) -> list[Group]:
    left = (group._replace(members=[i for i in group.members if not chosen[i]]) for group in groups)
    return [group for group in left if group.members]


async def _name_group(
    selection: Selection, catalogue: Catalogue, group: Group, chosen: ChosenTitle | None,
) -> tuple[NamedTitle, dict[int, NamedFile]]:
    """Name the files of one title."""
    searched = next((words for title in group.titles for words in title.titles), "")
    title = NamedTitle(is_series=group.is_series, searched=searched, found=None, others=[], is_sure=False)
    if group.is_bonus and not chosen:
        return title, _unnamed(selection, group, State.UNKNOWN, Why.BONUS)
    try:
        if chosen:
            found, why = Found(chosen.model_dump(), is_sure=True), None
        else:
            found = await _by_what_is_there(selection, group, await catalogue.find(group.titles, group.is_series))
            why = None if found.is_sure else Why.TITLE_UNSURE
            if not found.best:
                why = Why.TMDB_SILENT if found.is_silent else Why.TITLE_UNKNOWN
            if why is Why.TMDB_SILENT and searched:
                # What was read still makes a name, to be checked.
                found = Found({"id": None, "title": searched, "year": group.titles[0].year})
        title = title.model_copy(update=found.shown())
        if not found.best:
            return title, _unnamed(selection, group, State.UNKNOWN, why)
        if not group.is_series:
            return title, {i: _film(selection, i, found.best, why) for i in group.members}
        title, files = await _name_episodes(selection, catalogue, group, title, found.best, why)
        for i in await _strangers(catalogue, group, found.best):
            if files[i].state is State.SURE:
                files[i] = files[i].model_copy(update={"state": State.CHECK, "why": Why.TITLE_UNSURE})
        return title, files
    except AskLater:
        return title, _unnamed(selection, group, State.WAITING)


async def _strangers(catalogue: Catalogue, group: Group, best: dict) -> list[int]:
    """The files of the folder of a show whose own name is that of another one, for sure: put there by mistake."""
    def words(text: str) -> set[str]:
        return set(re.findall(r"\w+", text.casefold()))

    known = [words(text) for text in (best["title"], best.get("original") or "", *(text for title in group.titles for text in title.titles)) if text]
    found = []
    for i, own in group.own.items():
        # "office" in the folder of "The Office" is no other show.
        if any(said <= one or one <= said for text in own.titles for said in [words(text)] for one in known):
            continue
        told = await catalogue.find([own], True)
        if told.is_sure and told.best and best.get("id") and told.best["id"] != best["id"]:
            found.append(i)
    return found


async def _by_what_is_there(selection: Selection, group: Group, found: Found) -> Found:
    """Of several shows that may be meant, the only one somebody already has is the one: each new episode would else ask
    for the same check."""
    if found.is_sure or not found.best or not group.is_series or selection.library is None:
        return found
    years = {title.year for title in group.titles if title.year}
    may_be = [
        one for one in (found.others or [found.best])
        if one is found.best or any(bears(one, words) for title in group.titles for words in title.titles)
    ]
    of_its_year = [one for one in may_be if not years or any(abs(int(one.get("year") or 0) - year) <= 1 for year in years)]
    library = selection.library
    there = await asyncio.to_thread(library.among, of_its_year)
    if len(there) != 1:
        return found
    # Its next episodes, no doubt. One that is there already may be that of the other show, which is new.
    told = [selection.clues[i].told for i in group.members]
    return found._replace(best=there[0], is_sure=not await asyncio.to_thread(library.holds, there[0], told))


def _unnamed(selection: Selection, group: Group, state: State, why: Why | None = None) -> dict[int, NamedFile]:
    return {i: NamedFile(path=selection.asked.files[i].path, name=None, state=state, why=why, title=0) for i in group.members}


def _named(
    selection: Selection, i: int, model: str, values: Values, why: Why | None, seat: Seat | None = None, cut: str = "",
) -> NamedFile:
    """The line of this file, its name written. ``cut`` comes after all that the model says."""
    asked, place = selection.asked, selection.places[i]
    current = place.name
    # The files of a release may say less than its folder.
    audio = next(filter(None, map(audio_in, (stem_of(current), *reversed(place.folders)))), "")
    name = whole_name(current, model, values._replace(audio=audio), asked.naming.digits, asked.changes(), cut)
    if name is None:
        why = Why.NOTHING_LEFT
    numbers = {"season": seat.season, "first": seat.first, "last": seat.last} if seat else {}
    return NamedFile(
        path=asked.files[i].path, name=name, state=_state(name, current, why), why=why, title=0, audio=audio, **numbers,
    )


def whole_name(current: str, model: str, values: Values, digits: int, changes: Changes, cut: str = "") -> str | None:
    """The model filled in, with what the present name of the file tells of it too, its extension kept."""
    stem = stem_of(current)
    values = values._replace(quality=_quality_in(stem), audio=values.audio or audio_in(stem))
    filled = " - ".join(filter(None, (fill_model(model, values, digits), cut)))
    return write_name(filled, current[len(stem):], changes)


def _state(name: str | None, current: str, why: Why | None) -> State:
    if name is None:
        return State.UNKNOWN
    if name == current:
        return State.DONE
    return State.CHECK if why else State.SURE


def _film(selection: Selection, i: int, film: dict, why: Why | None) -> NamedFile:
    cut = cut_in(stem_of(selection.places[i].name), film, selection.language)
    return _named(selection, i, selection.asked.naming.movie, Values(film["title"], _year_of(film)), why, cut=cut)


def cut_in(stem: str, film: dict, language: str) -> str:
    """The cut this name announces, in words. Two films would else bear one name."""
    labels = CUT_LABELS.get(language, CUT_LABELS["en-US"])
    found = cuts_beside((film["title"], film.get("original") or ""), stem)
    return " ".join(dict.fromkeys(labels.get(cut) or string.capwords(re.sub(r"[\s._-]+", " ", words)) for cut, words in found))


def cuts_beside(titles: Sequence[str], stem: str) -> list[tuple[str, str]]:
    """The cuts a name announces, those of the very title left out: "The Final Cut"."""
    told = read_title(stem, ())
    # Without a year, nothing says where the title ends.
    known = (*titles, *(told.titles if told.year else ()))
    own, found = max((Counter(cut for cut, _ in cuts_in(title)) for title in known), key=Counter.total), []
    for cut, words in cuts_in(stem):
        if own[cut]:
            own[cut] -= 1
        else:
            found.append((cut, words))
    return found


async def _name_episodes(
    selection: Selection, catalogue: Catalogue, group: Group, title: NamedTitle, series: dict, why: Why | None,
) -> tuple[NamedTitle, dict[int, NamedFile]]:
    asked, members = selection.asked, group.members
    clues, wishes = [selection.clues[i] for i in members], [asked.files[i].wish() for i in members]
    seasons = await catalogue.seasons(series["id"]) if series["id"] else None
    seats = seat_files(clues, wishes, asked.season, seasons or [])
    used = sorted({seat.season for seat in seats})
    told = await asyncio.gather(*(catalogue.episodes(series["id"], season) for season in used)) if series["id"] else ()
    episodes = {season: None if known is None else {one["number"]: one for one in known} for season, known in zip(used, told, strict=False)}
    other_orders = await _other_orders(catalogue, series["id"], seats, episodes)
    episodes |= other_orders
    seats = number_files(seats, clues, [selection.places[i].name for i in members], wishes, episodes, asked.start)
    if why is None and series["id"] and (seasons is None or None in told):
        why = Why.TMDB_SILENT
    missing = [
        {"season": season, "number": number, "name": one["name"]}
        for season, known in episodes.items() if season not in other_orders for number, one in (known or {}).items()
        if "" < one["date"] <= selection.today
        and not any(seat.season == season and seat.first is not None and seat.first <= number <= (seat.last or 0) for seat in seats)
    ]
    return title.model_copy(update={"seasons": seasons or [], "missing": missing}), {
        i: _episode(selection, i, series, seat, episodes.get(seat.season), why or (Why.OTHER_ORDER if seat.season in other_orders else None)) for i, seat in zip(members, seats, strict=True)
    }


async def _other_orders(
    catalogue: Catalogue, series: int | None, seats: Sequence[Seat], episodes: Mapping[int, dict | None],
) -> dict[int, dict]:
    """The seasons TMDB does not have under their number, as another of its orders counts them."""
    found = {}
    if series is None:
        return found
    for season in (season for season, known in episodes.items() if known == {}):
        last = max((seat.last or 0 for seat in seats if seat.season == season), default=0)
        told = await catalogue.elsewhere(series, season, last) if last else None
        if told:
            found[season] = {one["number"]: one for one in told}
    return found


_NO_TITLE_RE = re.compile(rf"(?:{'|'.join({words.episode for words in NAME_WORDS.values()})}) \d+", re.IGNORECASE)


def _episode(selection: Selection, i: int, series: dict, seat: Seat, told: Mapping[int, dict] | None, why: Why | None) -> NamedFile:
    """``told``: the episodes TMDB gives this season, none when it does not have it, ``None`` when it did not say."""
    known = told or {}
    if seat.first is None or seat.last is None:
        line = NamedFile(path=selection.asked.files[i].path, name=None, state=State.UNKNOWN, why=seat.why, title=0)
        return line.model_copy(update={"season": seat.season})
    span = range(seat.first, seat.last + 1)
    names = [known[number]["name"] for number in span if number in known]
    why, kept = why or seat.why, without_release_words(read_episode_title(selection.places[i].name))
    is_missing = len(names) < len(span)
    if kept and all(_NO_TITLE_RE.fullmatch(name) for name in names):
        # "Episode 5": TMDB waits for a title, and the file has one.
        names = names and [kept]
    if told is not None and is_missing:
        why = why or (Why.NOT_ON_TMDB if known else Why.SEASON_NOT_ON_TMDB)
        # Never the title of another episode.
        names = names or [kept or f"{NAME_WORDS.get(selection.language, NAME_WORDS['en-US']).episode} {seat.first}"]
    values = Values(
        series["title"], _year_of(series), seat.season, (seat.first, seat.last), " + ".join(filter(None, names)) or kept,
        date=known[seat.first]["date"] if seat.first in known else selection.clues[i].date or "",
    )
    return _named(selection, i, selection.asked.naming.series, values, why, seat)


def _year_of(title: dict) -> int | None:
    return int(title["year"]) if title.get("year") else None


def _quality_in(stem: str) -> str:
    match = _QUALITY_RE.search(stem)
    if not match:
        return ""
    return f"{match['lines']}p" if match["lines"] not in {None, "2160"} else "4K"


def _same(name: str) -> str:
    """Two names a disk may take for one."""
    return unicodedata.normalize("NFC", name).casefold()


def _tell_apart(
    files: list[NamedFile], places: Sequence[Place], neighbours: Mapping[tuple[str, ...], Collection[str]],
) -> list[NamedFile]:
    """Two files never bear one name: those of a film in parts say which, the others are to be checked."""
    def wanted() -> Counter:
        return Counter((place.folder, _same(file.name or place.name)) for file, place in zip(files, places, strict=True))

    twice = wanted()
    for i, (file, place) in enumerate(zip(files, places, strict=True)):
        parts = read_parts(place.name)
        if file.name and parts and file.first is None and twice[place.folder, _same(file.name)] > 1:
            stem = stem_of(file.name)
            name = f"{stem} - cd{parts[-1]}{file.name[len(stem):]}"
            files[i] = file.model_copy(update={"name": name, "state": _state(name, place.name, file.why)})
    twice = wanted()
    there = {(folder, _same(name)) for folder, names in neighbours.items() for name in names}
    there -= {(place.folder, _same(place.name)) for file, place in zip(files, places, strict=True) if file.name}
    for i, (file, place) in enumerate(zip(files, places, strict=True)):
        if not file.name or file.state is State.DONE:
            continue
        spot = place.folder, _same(file.name)
        if twice[spot] > 1 or spot in there:
            files[i] = file.model_copy(update={"state": State.CHECK, "why": Why.SAME_NAME if twice[spot] > 1 else Why.NAME_TAKEN})
    return files
