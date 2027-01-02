"""What tells a copy from the series watched made again: its library held each of the files while the one watched was
there. The libraries are read for real, hour after hour."""
import pytest

from constants.libraries import SETTLED_READINGS
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.removed_title import RemovedTitle
from tests._library_inventory_helpers import HOUR, START
from tests._recreated_copies_helpers import (
    BEFORE,
    NUMBERS,
    THEN,
    TRANSLATED,
    a_copy,
    a_film,
    an_hour,
    film_seen,
    homes,
    seen,
    watched,
)
from tests._recreated_series_helpers import held, histoire, of_a_file, plays_of, story

pytestmark = pytest.mark.asyncio
WAITS = [{"title": "Test Series", "reason": "only_a_copy", "kind": "episode", "count": 8}]


def _only(numbers, series: dict) -> dict:
    return {**series, "episodes": [one for one in series["episodes"] if one["IndexNumber"] in numbers]}


async def _store(db, *rows) -> None:
    db.add_all(rows)
    await db.commit()


@pytest.mark.parametrize("known", ["old", None])
async def test_an_episode_deleted_before_the_copy_came_says_nothing_of_the_others(db_session, known):
    await an_hour(db_session, START, times=BEFORE, shows=[watched()], uhd=[])
    await _store(db_session, *seen(series_id=known))
    shorter = _only(range(2, 9), watched())
    await an_hour(db_session, THEN, times=3, shows=[shorter], uhd=[])
    await an_hour(db_session, THEN + 3 * HOUR, times=5, shows=[shorter], uhd=[a_copy()])

    out = await an_hour(db_session, THEN + 8 * HOUR, shows=[], uhd=[a_copy()])
    assert (out["paired"], out["skipped_titles"]) == (0, WAITS)
    await an_hour(db_session, THEN + 9 * HOUR, times=2, shows=[_only(range(2, 9), watched(series_id="new"))], uhd=[a_copy()])
    assert await homes(db_session) == {"old", "new"}


async def test_a_play_left_behind_in_the_library_of_the_copy_says_nothing_of_the_others(db_session):
    """The series watched was beside its copy before it moved, without its first episode."""
    first = held("first", NUMBERS, title=story, seconds=of_a_file)
    await an_hour(db_session, START, times=BEFORE, shows=[], uhd=[first, a_copy()])
    await _store(db_session, *plays_of("first", NUMBERS, title=story, seconds=of_a_file, series_id="first"))
    await an_hour(db_session, THEN, times=5, shows=[_only(range(2, 9), watched())], uhd=[a_copy()])
    assert await homes(db_session) == {"first", "old"}

    out = await an_hour(db_session, THEN + 5 * HOUR, shows=[], uhd=[a_copy()])
    assert (out["paired"], out["skipped_titles"]) == (0, WAITS)


def _longer(number: int) -> float:
    return 1900.3 + 3.7 * number


def _season_two(series_id: str) -> dict:
    return held(series_id, range(1, 4), season=2, seconds=_longer)


@pytest.mark.parametrize(("better", "late", "seen_since", "known"), [
    (False, False, range(1, 4), "old"), (True, False, range(1, 4), "old"), (False, True, range(1, 4), "old"), (False, True, (), "old"), (False, False, range(1, 4), None),
], ids=["deleted", "better files came", "before the copy came", "the next one never watched", "the plays do not say their series"])
async def test_a_season_the_libraries_forgot_left_with_the_next_one_at_the_latest(db_session, better, late, seen_since, known):
    """Only the copy still has its files, and only the series watched has the next season: nothing else says that the two
    were there together."""
    one, two = held("old", NUMBERS, seconds=of_a_file), _season_two("old-two")
    plays = [
        *plays_of("old", NUMBERS, series_id=known, seconds=of_a_file), *plays_of("old-two", seen_since, series_id=known, season=2, seconds=_longer),
    ]
    for play in plays:
        play.started_at = START
    since = held("better", NUMBERS, seconds=lambda n: of_a_file(n) + 40) if better else {"episodes": []}
    first = [] if late else [a_copy()]
    await an_hour(db_session, START, times=BEFORE, shows=[one | {"episodes": one["episodes"] + two["episodes"]}], uhd=first)
    await _store(db_session, *plays)
    await an_hour(db_session, THEN, times=SETTLED_READINGS, shows=[one | {"episodes": since["episodes"] + two["episodes"]}], uhd=first)
    at = THEN + SETTLED_READINGS * HOUR
    # Another episode leaves the hour the copy can come: the last ones tell.
    await an_hour(db_session, at, times=5, shows=[one | {"episodes": since["episodes"] + two["episodes"][1:]}], uhd=[a_copy()])

    at += 5 * HOUR
    out = await an_hour(db_session, at, shows=[], uhd=[a_copy()])
    assert (out["paired"], {line["reason"] for line in out["skipped_titles"]}) == (0, {"only_a_copy"})
    await an_hour(db_session, at + HOUR, times=2, shows=[_season_two("new")], uhd=[a_copy()])
    assert await homes(db_session) == ({"old", "new"} if seen_since else {"old"})


@pytest.mark.parametrize(("name", "stays"), [("Other Series", False), ("Test Series", True)], ids=["that left this week", "of the same name, that stays"])
async def test_another_series_that_was_dealt_its_id_does_not_make_a_copy_of_the_one_that_holds_it(db_session, name, stays):
    """The libraries forgot the one watched, and when it left."""
    other = {**held("other", NUMBERS, name=name, title=lambda n: f"Paper {n}", seconds=_longer), "Id": "old"}
    await an_hour(db_session, START, times=BEFORE, shows=[other], uhd=[a_copy()])
    await _store(db_session, *seen(series_id="old"))
    out = await an_hour(db_session, THEN, shows=[other] if stays else [], uhd=[a_copy()])
    assert (out["paired"], out["skipped_titles"]) == (8, [])


@pytest.mark.parametrize("parts", [1, 2], ids=["at once", "in two parts"])
@pytest.mark.parametrize("gap", [0, 2], ids=["the same hour", "two hours after"])
async def test_a_copy_made_again_is_still_a_copy(db_session, gap, parts):
    """Both folders are renamed the same day: its new id comes when the series watched leaves."""
    await an_hour(db_session, START, times=BEFORE, shows=[watched()], uhd=[a_copy()])
    await _store(db_session, *seen())
    if gap:
        await an_hour(db_session, THEN, times=gap, shows=[], uhd=[a_copy()])
    again = a_copy("again", name="La Série d'essai (2019)")
    at = THEN + gap * HOUR
    if parts == 2:
        await an_hour(db_session, at, shows=[], uhd=[_only(range(5, 9), a_copy()), _only(range(1, 5), again)])
        at += HOUR
    out = await an_hour(db_session, at, times=3, shows=[], uhd=[again])
    assert (out["paired"], out["skipped_titles"]) == (0, WAITS)

    await an_hour(db_session, at + 3 * HOUR, times=2, shows=[watched(series_id="new")], uhd=[again])
    assert await homes(db_session) == {"new"}


@pytest.mark.parametrize(
    ("name", "longer", "then"), [(TRANSLATED, 0, 0), ("Essai.1080p", 0, 0), (TRANSLATED, 17, 0), (TRANSLATED, 0, 17)],
    ids=["renamed", "its name changed with them", "replaced", "replaced, and put back with it"],
)
async def test_a_copy_whose_files_changed_before_its_folder_is_still_one(db_session, name, longer, then):
    """Two files, or two ids of one, then left from the same place within the week."""
    await an_hour(db_session, START, times=BEFORE, shows=[watched()], uhd=[a_copy(seconds=lambda n: of_a_file(n) + longer)])
    await _store(db_session, *seen())
    since = {**a_copy("since", name=name, seconds=lambda n: of_a_file(n) + then), "Id": "copy"}
    await an_hour(db_session, THEN, times=3, shows=[watched()], uhd=[since])

    again = a_copy("again", name="La Série d'essai (2019)")
    out = await an_hour(db_session, THEN + 3 * HOUR, times=2, shows=[], uhd=[again])
    assert (out["paired"], out["skipped_titles"]) == (0, WAITS)
    await an_hour(db_session, THEN + 5 * HOUR, times=2, shows=[watched(series_id="new")], uhd=[again])
    assert await homes(db_session) == {"new"}


async def test_moved_under_its_name_it_is_not_passed_over_for_a_copy_made_again(db_session):
    """It keeps the day it had in its former library, and a namesake makes its name of no use."""
    remake = held("remake", NUMBERS, season=2, title=lambda n: f"Chapter {n}", seconds=lambda n: 2600.5 + 11.3 * n, tmdb_id=888)
    await an_hour(db_session, START, times=BEFORE, shows=[watched(), remake], uhd=[a_copy(name="Test Series")], archives=[])
    await _store(
        db_session, *seen(series_id="old"), RemovedTitle(emby_item_id="old", tmdb_id=777, media_type="tv", title="Test Series"),
        EmbyTmdbIndex(emby_item_id="remake", tmdb_id=888, media_type="tv", title="Test Series"),
    )
    moved = {"shows": [remake], "archives": [watched(series_id="moved")]}
    await an_hour(db_session, THEN, times=2, **moved, uhd=[a_copy(name="Test Series")])
    out = await an_hour(db_session, THEN + 2 * HOUR, times=3, **moved, uhd=[a_copy("again")])
    assert (out["skipped_titles"], await homes(db_session)) == (WAITS, {"old"})


async def test_it_left_when_the_last_of_its_libraries_lost_it(db_session):
    """A folder can be in two of them."""
    await an_hour(db_session, START, times=BEFORE, shows=[watched()], archives=[watched()], uhd=[])
    await _store(db_session, *seen())
    await an_hour(db_session, THEN, times=3, shows=[watched()], archives=[], uhd=[])
    await an_hour(db_session, THEN + 3 * HOUR, times=5, shows=[watched()], archives=[], uhd=[a_copy()])
    assert (await an_hour(db_session, THEN + 8 * HOUR, shows=[], archives=[], uhd=[a_copy()]))["skipped_titles"] == WAITS


@pytest.mark.parametrize("gone", [False, True], ids=["there", "made again the day it came"])
async def test_files_as_long_by_chance_make_no_copy_of_it(db_session, gone):
    """Two libraries of one format: for each episode, another series holds one as long at the same place."""
    others = [held(
        f"other{k}", NUMBERS, name=f"Other Series {k}", title=lambda n, k=k: f"Chapter {k} {n}",
        seconds=lambda n, k=k: of_a_file(n) + (0 if n in (k, k % 8 + 1, (k + 1) % 8 + 1) else 60 + k),
    ) for k in NUMBERS]
    await an_hour(db_session, START, times=BEFORE, shows=[watched()], uhd=others)
    await _store(db_session, *seen())
    if gone:
        others = []
    await an_hour(db_session, THEN, times=2, shows=[], uhd=[a_copy("new"), *others])
    assert await homes(db_session) == {"new"}


async def test_moved_beside_its_copy_it_is_the_one(db_session):
    await an_hour(db_session, START, times=BEFORE, shows=[watched()], uhd=[a_copy()])
    await _store(db_session, *seen())
    await an_hour(db_session, THEN, times=2, shows=[], uhd=[a_copy(), a_copy("new", name="Une Autre Série d'essai")])
    assert await homes(db_session) == {"new"}


async def test_a_series_moved_an_episode_an_hour_is_no_copy(db_session):
    """It came to the other library long before its last episodes left the first."""
    await an_hour(db_session, START, times=BEFORE, shows=[watched()], uhd=[])
    await _store(db_session, *seen())
    new = a_copy("new", title=histoire)
    for n in NUMBERS:
        await an_hour(db_session, THEN + n * HOUR, shows=[_only(range(n + 1, 9), watched())], uhd=[_only(range(1, n + 1), new)])
    await an_hour(db_session, THEN + 9 * HOUR, shows=[], uhd=[new])
    assert await homes(db_session) == {"new"}


@pytest.mark.parametrize(("unread", "library_id"), [("fails", "shows"), ("lacks", "shows"), ("lacks", None)], ids=["it says nothing", "a title is missing", "and its plays do not tell it"])
@pytest.mark.parametrize("hours", [1, 30])
async def test_a_library_never_read_whole_makes_a_copy_wait(db_session, unread, library_id, hours):
    """It does not say when the series left, nor that it did."""
    never = {unread: "shows"}
    await an_hour(db_session, START, times=BEFORE, **never, shows=[watched()], uhd=[a_copy()])
    await _store(db_session, *seen(library_id=library_id))
    assert (await an_hour(db_session, THEN, times=hours, **never, shows=[], uhd=[a_copy()]))["skipped_titles"] == WAITS
    await an_hour(db_session, THEN + hours * HOUR, **never, shows=[watched("new")], uhd=[a_copy()])
    assert await homes(db_session) == {"new"}


async def test_a_library_never_read_whole_makes_the_copy_of_a_film_wait(db_session):
    await an_hour(db_session, START, times=BEFORE, fails="films", films=[a_film("old", "Test Movie")], films_uhd=[a_film("copy")])
    await _store(db_session, film_seen(library_id="films"))
    out = await an_hour(db_session, THEN, fails="films", films=[], films_uhd=[a_film("copy")])
    assert out["skipped_titles"] == [{"title": "Test Movie", "reason": "only_a_copy", "kind": "movie", "count": 1}]


@pytest.mark.parametrize("unread", ["fails", "lacks"])
async def test_a_series_moved_out_of_a_library_never_read_whole_is_no_copy(db_session, unread):
    never = {unread: "shows"}
    await an_hour(db_session, START, times=BEFORE, **never, shows=[watched()], uhd=[])
    await _store(db_session, *seen(library_id="shows"))
    await an_hour(db_session, THEN, times=2, **never, shows=[], uhd=[a_copy("new")])
    assert await homes(db_session) == {"new"}


async def test_what_was_watched_beside_a_copy_was_there_with_it(db_session):
    """Its library has not been read whole since before the copy came."""
    await an_hour(db_session, START, times=BEFORE, shows=[watched()], uhd=[])
    await an_hour(db_session, THEN, times=6, fails="shows", shows=[watched()], uhd=[a_copy()])
    before = seen(at=START, library_id="shows")
    for play in before:
        play.session_key += "-before"
    await _store(db_session, *before, *seen(at=THEN + 5 * HOUR))
    out = await an_hour(db_session, THEN + 6 * HOUR, fails="shows", shows=[], uhd=[a_copy()])
    assert {line["reason"] for line in out["skipped_titles"]} == {"only_a_copy"}


async def test_a_series_watched_while_it_moved_is_no_copy(db_session):
    """Its files were in both libraries for an hour."""
    await an_hour(db_session, START, times=BEFORE, shows=[watched()], uhd=[])
    await _store(db_session, *seen(at=THEN + HOUR / 2))
    await an_hour(db_session, THEN, shows=[watched()], uhd=[a_copy("new")])
    await an_hour(db_session, THEN + HOUR, times=2, shows=[], uhd=[a_copy("new")])
    assert await homes(db_session) == {"new"}


async def test_a_place_that_held_two_files_in_turn_makes_no_copy_of_it(db_session):
    """Another series had two episodes replaced twice this week, and shares a third length elsewhere by chance."""
    def other(*lengths: float) -> dict:
        said = held("other", NUMBERS, name="Other Series", title=histoire, seconds=lambda n: of_a_file(7) if n == 3 else 2000.7 + n)
        for episode, length in zip(said["episodes"], lengths, strict=False):
            episode |= {"Id": f"other-{episode['IndexNumber']}-{length}", "RunTimeTicks": round(length * 10_000_000)}
        return said

    await an_hour(db_session, START, times=BEFORE, shows=[watched()], uhd=[other(of_a_file(1), of_a_file(2))])
    await _store(db_session, *seen())
    await an_hour(db_session, THEN, times=3, shows=[watched()], uhd=[other(2100.3, 2110.3)])
    await an_hour(db_session, THEN + 3 * HOUR, times=3, shows=[watched()], uhd=[other(2200.3, 2210.3)])
    await an_hour(db_session, THEN + 6 * HOUR, times=2, shows=[], uhd=[other(2200.3, 2210.3), a_copy("new", title=story)])
    assert await homes(db_session) == {"new"}


async def test_a_copy_in_one_of_its_two_libraries_waits(db_session):
    """A folder can be in two of them, and its copy in one."""
    await an_hour(db_session, START, times=BEFORE, shows=[watched()], family=[watched(), a_copy()])
    await _store(db_session, *seen())
    await an_hour(db_session, THEN, shows=[], family=[a_copy()])
    await an_hour(db_session, THEN + HOUR, times=2, shows=[watched("new")], family=[watched("new"), a_copy()])
    assert await homes(db_session) == {"new"}


async def test_the_copy_of_a_film_that_another_library_shows_since_is_still_one(db_session):
    await an_hour(db_session, START, times=BEFORE, films=[a_film("old", "Test Movie")], films_uhd=[a_film("copy")], films_kids=[])
    await _store(db_session, film_seen())
    await an_hour(db_session, THEN, films=[], films_uhd=[a_film("copy")], films_kids=[])
    out = await an_hour(db_session, THEN + HOUR, times=2, films=[], films_uhd=[a_film("copy")], films_kids=[a_film("copy")])
    assert out["skipped_titles"] == [{"title": "Test Movie", "reason": "only_a_copy", "kind": "movie", "count": 1}]


async def test_put_away_while_a_library_shows_them_all_it_is_no_copy(db_session):
    every = {"shows": [watched()], "archives": [], "films": [a_film("old", "Test Movie")], "films_archives": []}
    await an_hour(db_session, START, times=BEFORE, **every, family=[watched()], films_family=[a_film("old", "Test Movie")])
    await _store(db_session, *seen(), film_seen())
    new, film = a_copy("new"), a_film("new")
    await an_hour(db_session, THEN, times=2, shows=[], archives=[new], family=[new], films=[], films_archives=[film], films_family=[film])
    assert await homes(db_session) == {"new"}


async def test_the_copy_of_a_film_in_one_of_its_two_libraries_waits(db_session):
    await an_hour(db_session, START, times=BEFORE, films=[a_film("old", "Test Movie")], films_family=[a_film("old", "Test Movie"), a_film("copy")])
    await _store(db_session, film_seen())
    out = await an_hour(db_session, THEN, films=[], films_family=[a_film("copy")])
    assert out["skipped_titles"] == [{"title": "Test Movie", "reason": "only_a_copy", "kind": "movie", "count": 1}]


async def test_a_library_that_is_no_more_is_not_waited_for(db_session):
    """It showed them all. Made again since, under another name, they cannot be there any more."""
    await an_hour(
        db_session, START, times=BEFORE, shows=[watched()], family=[watched()], films=[a_film("old", "Test Movie")], films_family=[a_film("old", "Test Movie")],
    )
    db_session.add_all([*seen(), film_seen()])
    await an_hour(db_session, THEN, times=24, shows=[watched()], films=[a_film("old", "Test Movie")])
    await an_hour(db_session, THEN + 24 * HOUR, times=2, shows=[a_copy("new")], films=[a_film("new")])
    assert await homes(db_session) == {"new"}
