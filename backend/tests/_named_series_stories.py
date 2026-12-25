"""Histories where the name alone, or titles read too fast, would give a series to somebody who did not see it whole."""
from collections.abc import Callable
from dataclasses import dataclass, field

from tests._named_series_helpers import SEA, UNTITLED, WOOD, FakeTmdb, Watched, watch

# What a title that was never translated is, for TMDB.
NO_TITLE: dict[str, str] = {}
CUT_IN_TWO = (*SEA[:5], "The Island (1)", "The Island (2)", *SEA[6:])
STEPS = ("Auditions 1", "Auditions 2", "Auditions 3", "Auditions 4", "Bootcamp 1", "Bootcamp 2")


@dataclass
class Story:
    watched: list[Watched]
    # What is linked to the series 7, the only one that can be: the titles, by member.
    linked: dict[str, tuple[str, ...]] = field(default_factory=dict)
    tmdb: FakeTmdb = field(default_factory=FakeTmdb)
    # Of the library.
    language: str = "fr"


def _with(watched: list[Watched], *seasons, linked: dict[str, tuple[str, ...]] | None = None, language: str = "fr") -> Story:
    story = Story(watched, linked or {}, language=language)
    story.tmdb.add(7, "Test Series", *seasons)
    return story


def _cut_in_two(*, seen_by_bob: bool) -> Story:
    """The library had the double episode in two files, and one episode more. Alice did not see the last one."""
    watched, linked = watch("alice", CUT_IN_TWO[:10]), {"alice": SEA[:5]}
    if seen_by_bob:
        watched, linked = [*watched, *watch("bob", CUT_IN_TWO, days_ago=200)], {**linked, "bob": (*SEA[:5], SEA[9])}
    return _with(watched, SEA, linked=linked)


def _cut_in_two_before_its_titles_came() -> Story:
    """She saw the same files as Bob, when the media server had no title yet for the last ones: not one more than him."""
    alice = watch("alice", (*CUT_IN_TWO[:5], *(f"Épisode {n}" for n in range(6, 11))))
    bob = [play._replace(item_id=same.item_id) for play, same in zip(watch("bob", CUT_IN_TWO[:10], days_ago=200), alice, strict=True)]
    return _with([*alice, *bob], SEA, linked={"alice": SEA[:5], "bob": SEA[:5]})


def _unknown_namesake() -> Story:
    """TMDB has one series of the name, of which she saw six episodes out of eight, then she watched another one."""
    return _with([*watch("alice", SEA[:6]), *watch("alice", WOOD[:8], days_ago=250)], SEA[:8], linked={"alice": SEA[:6]})


def _proof_of_somebody_else() -> Story:
    return _with([*watch("bob", SEA[:8]), *watch("alice", WOOD[:8], days_ago=250)], SEA[:8], linked={"bob": SEA[:8]})


def _version_of_another_country() -> Story:
    """A contest, of the same steps in every country. TMDB has another one under this name, with fewer episodes."""
    seen = (*STEPS, "Bootcamp 3", "Judges' Houses 1", "Judges' Houses 2", *(f"Live Show {n}" for n in range(1, 7)))
    return _with(watch("alice", seen), (*STEPS, *(f"Live Show {n}" for n in range(1, 7))))


def _untitled(language: str) -> Callable[[], Story]:
    """TMDB itself wrote « Episode 5 » in the language of the library: every number would be a proof."""
    return lambda: _with(
        watch("alice", [UNTITLED[language].format(n) for n in range(1, 9)]), [NO_TITLE] * 8, language=language,
    )


def _numbered(*titles: str) -> Callable[[], Story]:
    """A mini-series and an older version of it, that has fewer parts."""
    return lambda: _with(watch("alice", titles), titles)


def _number_corrected() -> Story:
    """« Low Tide » was numbered 4 when she first saw it, then 3. She never saw « The Storm »."""
    seen = [play for play in watch("alice", SEA[:6], days_ago=200) if play.title != "The Storm"]
    mistaken = watch("alice", ["Low Tide"], first=4)[0]._replace(item_id="200-1-3")
    return _with([*seen, mistaken], SEA[:6], linked={"alice": (*SEA[:3], *SEA[4:6])})


def _season_of_another() -> Story:
    ice = [f"Ice {word}" for word in ("Road", "Bridge", "Palace", "Garden", "Mirror", "Crown", "Song", "Tears")]
    return _with([*watch("alice", SEA), *watch("alice", WOOD[:8], season=2, days_ago=250)], SEA, ice)


def _one_id_for_the_series() -> Story:
    """Imported under the id of their series. One title of the other is also one of this one."""
    remake = (WOOD[0], SEA[1], *WOOD[2:8])
    story = _with([*watch("bob", SEA[:8]), *watch("alice", remake, item_id="series-2", days_ago=250)], SEA[:8], linked={"bob": SEA[:8]})
    story.tmdb.add(8, "Test Series", ["Untold Night", "Untold Day", "Untold Hour"])
    return story


def _remake_of_the_same_titles() -> Story:
    """Five titles out of eight. TMDB has none for the series she saw."""
    seen = ("Camille", "Simon", "Julie", "Victor", "Serge", "Lucie", "Adele", "La Horde")
    remake = ("Camille", "Simon", "Julie", "Victor", "Tony", "Lucie", "Rowan", "Claire")
    story = _with(watch("alice", seen), [NO_TITLE] * 8)
    story.tmdb.add(8, "Test Series", remake)
    return story


def _untitled_namesake(*, seen_whole_by: str) -> Story:
    """The other series of the name only has « Episode 5 » for a title."""
    theirs = SEA[:6] if seen_whole_by == "alice" else SEA[:8]
    others = watch("alice", [f"Épisode {n}" for n in range(1, 9)], days_ago=250)
    return _with([*watch(seen_whole_by, theirs), *others], SEA[:8], linked={seen_whole_by: theirs})


def _namesake_that_goes_on() -> Story:
    """Both are in TMDB. She left this one after six episodes, and went on with the seventh of the other."""
    story = _with([*watch("alice", SEA[:6]), *watch("alice", WOOD[6:8], first=7, days_ago=250)], SEA[:8], linked={"alice": SEA[:6]})
    story.tmdb.add(8, "Test Series", WOOD)
    return story


def _unknown_namesake_that_goes_on() -> Story:
    """The same, and TMDB does not have the other: from there on, no title agrees."""
    return _with([*watch("alice", SEA[:6]), *watch("alice", WOOD[6:8], first=7, days_ago=250)], SEA[:8], linked={"alice": SEA[:6]})


def _two_ids_under_one_name() -> Story:
    """The same as well, but both were imported under the id of their series."""
    return _with(
        [*watch("alice", SEA[:6], item_id="series-1"), *watch("alice", WOOD[6:8], first=7, item_id="series-2", days_ago=250)],
        SEA[:8], linked={"alice": SEA[:6]},
    )


# In none of them did Alice see the series 7 whole.
STORIES: dict[str, Callable[[], Story]] = {
    "a double episode in two files": lambda: _cut_in_two(seen_by_bob=False),
    "a double episode in two files, Bob saw them all": lambda: _cut_in_two(seen_by_bob=True),
    "a double episode in two files, seen before its titles came": _cut_in_two_before_its_titles_came,
    "a namesake TMDB does not have": _unknown_namesake,
    "Bob saw it, she saw a namesake": _proof_of_somebody_else,
    "the version of another country": _version_of_another_country,
    **{f"no title, in {language}": _untitled(language) for language in ("ru", "da", "cs", "fi", "ko", "de")},
    "Part One": _numbered("Part One", "Part Two", "Part Three", "Part Four"),
    "Part I": _numbered("Part I", "Part II", "Part III", "Part IV"),
    "Première partie": _numbered("Première partie", "Deuxième partie", "Troisième partie", "Quatrième partie"),
    "the name of the series and a number": _numbered(*(f"Test Series ({n})" for n in range(1, 5))),
    "Chapter One": _numbered("Chapter One", "Chapter Two", "Chapter Three", "Chapter Four"),
    "Night 1": _numbered(*(f"Night {n}" for n in range(1, 5))),
    "a number corrected afterwards": _number_corrected,
    "a second season that is another series": _season_of_another,
    "one id for a whole series": _one_id_for_the_series,
    "a remake of the same titles": _remake_of_the_same_titles,
    "a namesake without titles": lambda: _untitled_namesake(seen_whole_by="alice"),
    "a namesake without titles, Bob saw this one": lambda: _untitled_namesake(seen_whole_by="bob"),
    "a namesake that goes on where she stopped": _namesake_that_goes_on,
    "a namesake TMDB does not have that goes on where she stopped": _unknown_namesake_that_goes_on,
    "two ids under one name": _two_ids_under_one_name,
}
