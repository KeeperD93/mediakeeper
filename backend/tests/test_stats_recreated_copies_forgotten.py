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


@pytest.mark.parametrize(("other", "home"), [("beside it", "old"), ("added since", "moved"), ("elsewhere", "moved")])
async def test_a_series_put_away_little_by_little_is_not_passed_over_for_a_copy(db_session, other, home):
    """Its second season came to the other library when it left the first one."""
    copy = _seasons("copy", 1, 2, name="Essai (VF)", original="Test Series")
    beside, elsewhere = [copy] if other == "beside it" else [], [copy] if other == "elsewhere" else []
    await an_hour(db_session, START, times=BEFORE, shows=[_seasons("old", 1, 2), *beside], archives=[], uhd=elsewhere)
    db_session.add_all(_plays())
    moved = {"name": TRANSLATED, "original": "Test Series"}
    await an_hour(
        db_session, THEN, times=SETTLED_READINGS + 2, shows=[_seasons("old", 2), *beside], archives=[_seasons("moved", 1, **moved)], uhd=elsewhere,
    )
    at, whole = FORGOTTEN + 2 * HOUR, _seasons("moved", 1, 2, **moved)
    await an_hour(db_session, at, times=3, shows=beside, archives=[whole], uhd=elsewhere)
    await an_hour(db_session, at + 3 * HOUR, times=3, shows=beside, archives=[whole], uhd=[] if other == "beside it" else [copy])
    assert {one.rsplit("-", 1)[0] for one in await homes(db_session)} == {home}
