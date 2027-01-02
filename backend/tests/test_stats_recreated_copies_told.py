"""What tells a copy from the series watched made again: its library held each of the files while the one watched was
there. The libraries are read for real, hour after hour."""
import pytest

from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.removed_title import RemovedTitle
from tests._library_inventory_helpers import HOUR, START
from tests._recreated_copies_helpers import (
    BEFORE,
    NUMBERS,
    THEN,
    a_copy,
    an_hour,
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


async def test_a_series_moved_two_episodes_an_hour_is_no_copy(db_session):
    """It came to the other library long before its last episodes left the first."""
    await an_hour(db_session, START, times=BEFORE, shows=[watched()], uhd=[])
    await _store(db_session, *seen())
    new = a_copy("new", title=histoire)
    for hour in range(1, 5):
        await an_hour(db_session, THEN + hour * HOUR, shows=[_only(range(2 * hour + 1, 9), watched())], uhd=[_only(range(1, 2 * hour + 1), new)])
    await an_hour(db_session, THEN + 5 * HOUR, shows=[], uhd=[new])
    assert await homes(db_session) == {"new"}
