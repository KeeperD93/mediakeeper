"""A season that left more than a week ago: the libraries forgot when, and only the rest of its series can still tell a
copy of it from the series itself. They are read for real, hour after hour."""
import pytest

from constants.libraries import SETTLED_READINGS
from tests._library_inventory_helpers import HOUR, START
from tests._recreated_copies_helpers import (
    BEFORE,
    NUMBERS,
    THEN,
    TRANSLATED,
    a_copy,
    an_hour,
    homes,
)
from tests._recreated_series_helpers import held, of_a_file, plays_of

pytestmark = pytest.mark.asyncio
# The first season left at ``THEN``.
FORGOTTEN = THEN + SETTLED_READINGS * HOUR


def _longer(number: int) -> float:
    return 1900.31 + 3.7 * number


def _seasons(series_id: str, *seasons: int, **fields) -> dict:
    parts = [
        held(f"{series_id}-{season}", NUMBERS, season=season, seconds=of_a_file if season == 1 else _longer, **fields) for season in seasons
    ]
    return parts[0] | {"Id": series_id, "episodes": [episode for part in parts for episode in part["episodes"]]}


def _plays(*, second=NUMBERS) -> list:
    """Of the first season whole, and of the ``second`` one."""
    plays = [
        *plays_of("old-1", NUMBERS, series_id="old", seconds=of_a_file), *plays_of("old-2", second, series_id="old", season=2, seconds=_longer),
    ]
    for play in plays:
        play.started_at = START
    return plays


@pytest.mark.parametrize(("other", "second", "home"), [
    ("beside it", NUMBERS, "old"), ("beside it", (), "old"), ("added since", NUMBERS, "moved"), ("elsewhere", NUMBERS, "moved"),
], ids=["beside it", "beside it, the second season never watched", "added since", "elsewhere"])
async def test_a_series_put_away_little_by_little_is_not_passed_over_for_a_copy(db_session, other, second, home):
    """Its second season came to the other library when it left the first one."""
    copy = _seasons("copy", 1, 2, name="Essai (VF)", original="Test Series")
    beside, elsewhere = [copy] if other == "beside it" else [], [copy] if other == "elsewhere" else []
    await an_hour(db_session, START, times=BEFORE, shows=[_seasons("old", 1, 2), *beside], archives=[], uhd=elsewhere)
    db_session.add_all(_plays(second=second))
    moved = {"name": TRANSLATED, "original": "Test Series"}
    await an_hour(
        db_session, THEN, times=SETTLED_READINGS + 2, shows=[_seasons("old", 2), *beside], archives=[_seasons("moved", 1, **moved)], uhd=elsewhere,
    )
    at, whole = FORGOTTEN + 2 * HOUR, _seasons("moved", 1, 2, **moved)
    await an_hour(db_session, at, times=3, shows=beside, archives=[whole], uhd=elsewhere)
    await an_hour(db_session, at + 3 * HOUR, times=3, shows=beside, archives=[whole], uhd=[] if other == "beside it" else [copy])
    assert {one.rsplit("-", 1)[0] for one in await homes(db_session)} == {home}


async def test_a_season_its_copy_received_before_the_last_one_left_settles_nothing(db_session):
    copy = {"name": TRANSLATED, "original": "Test Series"}
    await an_hour(db_session, START, times=BEFORE, shows=[_seasons("old", 1, 2, 3)], uhd=[_seasons("copy", 1, **copy)])
    db_session.add_all(_plays())
    await an_hour(db_session, THEN, times=SETTLED_READINGS + 2, shows=[_seasons("old", 2, 3)], uhd=[_seasons("copy", 1, **copy)])
    at = FORGOTTEN + 2 * HOUR
    await an_hour(db_session, at, shows=[_seasons("old", 3)], uhd=[_seasons("copy", 1, **copy)])
    await an_hour(db_session, at + HOUR, times=5, shows=[_seasons("old", 3)], uhd=[_seasons("copy", 1, 2, **copy)])
    out = await an_hour(db_session, at + 6 * HOUR, shows=[], uhd=[_seasons("copy", 1, 2, **copy)])
    assert (out["paired"], {line["reason"] for line in out["skipped_titles"]}) == (0, {"only_a_copy"})


async def test_an_id_dealt_to_another_title_since_does_not_say_when_the_first_one_left(db_session):
    """Installed again, the media server numbers everything anew, and the other series is made again in its turn."""
    def other(series_id: str) -> dict:
        said = held("other", NUMBERS, name="Other Series", season=4, seconds=_longer)
        return said | {"Id": series_id, "episodes": [{**one, "Id": f"{series_id}-1-{one['IndexNumber']}"} for one in said["episodes"]]}

    await an_hour(db_session, START, times=BEFORE, shows=[_seasons("old", 1)], kids=[])
    db_session.add_all(_plays(second=()))
    await an_hour(db_session, THEN, times=3, shows=[_seasons("new", 1)], kids=[other("old")])
    await an_hour(db_session, THEN + 3 * HOUR, times=2, shows=[a_copy("newer")], kids=[other("other")])
    assert await homes(db_session) == {"newer"}


@pytest.mark.parametrize("changed", [{"ParentIndexNumber": 2}, {"RunTimeTicks": 20_000_000_001}], ids=["numbered again", "replaced by a better file"])
async def test_an_episode_that_changed_before_it_left_still_says_when(db_session, changed):
    """The media server identified its series more than a week before: another name, the same ids."""
    await an_hour(db_session, START, times=BEFORE, shows=[_seasons("old", 1)], uhd=[a_copy()])
    db_session.add_all(_plays(second=()))
    identified = _seasons("old", 1, name="Essai")
    for episode in identified["episodes"]:
        episode |= changed
    await an_hour(db_session, THEN, times=SETTLED_READINGS + 2, shows=[identified], uhd=[a_copy()])
    out = await an_hour(db_session, FORGOTTEN + 2 * HOUR, shows=[], uhd=[a_copy()])
    assert (out["paired"], {line["reason"] for line in out["skipped_titles"]}) == (0, {"only_a_copy"})


@pytest.mark.parametrize("namesake", [False, True], ids=["alone", "beside a namesake that stays"])
async def test_a_season_forgotten_of_a_series_made_again_since(db_session, namesake):
    """Its plays bear the id it had before: the one that leaves now has its name."""
    stays = [held("remake", NUMBERS, title=lambda n: f"Chapter {n}", seconds=lambda n: 2600.5 + 11.3 * n)] if namesake else []
    await an_hour(db_session, START, times=BEFORE, shows=[_seasons("old", 1, 2), *stays], uhd=[a_copy()])
    db_session.add_all(_plays(second=()))
    await an_hour(db_session, THEN, times=2, shows=[_seasons("old", 2), *stays], uhd=[a_copy()])
    await an_hour(db_session, THEN + 2 * HOUR, times=SETTLED_READINGS + 2, shows=[_seasons("again", 2), *stays], uhd=[a_copy()])
    out = await an_hour(db_session, FORGOTTEN + 4 * HOUR, shows=stays, uhd=[a_copy()])
    assert (out["paired"], {line["reason"] for line in out["skipped_titles"]}) == (0, {"only_a_copy"})


@pytest.mark.parametrize("seen_since", [1, 2])
async def test_the_very_files_played_do_not_say_no(db_session, seen_since):
    """The series is there under its name, with too few of them to prove that it is the one."""
    await an_hour(db_session, START, times=BEFORE, shows=[_seasons("old", 1, 2)], uhd=[a_copy()])
    db_session.add_all(_plays(second=range(1, 1 + seen_since)))
    await an_hour(db_session, THEN, times=2, shows=[_seasons("old", 2)], uhd=[a_copy()])
    await an_hour(db_session, THEN + 2 * HOUR, times=SETTLED_READINGS + 2, shows=[_seasons("again", 2)], uhd=[a_copy()])
    assert {one.rsplit("-", 1)[0] for one in await homes(db_session)} == {"old"}


@pytest.mark.parametrize("received", [-3, 30], ids=["three hours before", "the day after"])
async def test_a_copy_that_receives_the_rest_while_the_series_is_away_is_still_one(db_session, received):
    """Its first season left more than a week ago, and its copy holds it since long before."""
    copy = {"name": TRANSLATED, "original": "Test Series"}
    await an_hour(db_session, START, times=BEFORE, shows=[_seasons("old", 1, 2)], uhd=[_seasons("copy", 1, **copy)])
    db_session.add_all(_plays())
    await an_hour(db_session, THEN, times=SETTLED_READINGS + 2, shows=[_seasons("old", 2)], uhd=[_seasons("copy", 1, **copy)])
    at = FORGOTTEN + 2 * HOUR
    for hour in range(36):
        await an_hour(
            db_session, at + hour * HOUR, shows=[_seasons("old", 2)] if hour < 4 else [], uhd=[_seasons("copy", *((1, 2) if hour >= 4 + received else (1,)), **copy)],
        )
    await an_hour(db_session, at + 36 * HOUR, times=2, shows=[_seasons("new", 2)], uhd=[_seasons("copy", 1, 2, **copy)])
    assert {one.rsplit("-", 1)[0] for one in await homes(db_session)} == {"old", "new"}
