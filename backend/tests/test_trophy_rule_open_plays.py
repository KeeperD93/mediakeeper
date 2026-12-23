"""Together, alone, or ahead of the others: the date holds only if no play left open decides it."""
from datetime import UTC, datetime, timedelta

import pytest

from services.portal.trophy_rules import RULES
from services.portal.trophy_rules._player import OtherPlay, Others
from tests._trophy_rule_helpers import a_play, player_of

NOON = datetime(2026, 3, 10, 12, tzinfo=UTC)


def _in_company(key: str, mine: list[tuple], theirs: list[tuple], start: datetime = NOON) -> tuple:
    """``(first hour, last hour or None)`` per play of Alice, then of Bob, on one title. The steps."""
    def at(hour: float | None) -> datetime | None:
        return None if hour is None else start + timedelta(hours=hour)

    return tuple(RULES[key].read(player_of(
        [a_play(at(first), ended_at=at(last)) for first, last in mine],
        others=Others([OtherPlay("emby-bob", "bob", "item-1", at(first), at(last)) for first, last in theirs]),
    )).steps)


def test_together_is_dated_when_the_first_one_there_surely_still_was():
    meeting = NOON + timedelta(hours=3)
    for one, two in (([(0, None)], [(3, 5)]), ([(3, 5)], [(0, None)])):
        assert _in_company("secret_sync", one, two) == (None,)
    # The one who came later never closed: they were together all the same.
    for one, two in (([(0, 4)], [(3, None)]), ([(3, None)], [(0, 4)])):
        assert _in_company("secret_sync", one, two) == (meeting,)
    # Only the first time counts, whatever comes after it.
    assert _in_company("secret_sync", [(0, 4), (50, None)], [(3, 5), (52, 53)]) == (meeting,)
    assert _in_company("secret_sync", [(0, None), (50, 55)], [(3, 5), (52, 53)]) == (None,)


def test_alone_is_dated_when_nobody_can_still_have_been_there():
    eve = datetime(2025, 12, 31, 18, tzinfo=UTC)
    long_before, later = (-900, -899), (30, None)
    assert _in_company("secret_lonely", [(4.5, 5)], [long_before, later], eve) == (eve + timedelta(hours=4.5),)
    assert _in_company("secret_lonely", [(4.5, 5)], [(0, None)], eve) == (None,)
    assert _in_company("secret_lonely", [(4.5, None)], [long_before], eve) == (None,)


def _played(month: int, hours: float | None) -> dict:
    """On the tenth of this month of 2025, or of the next year past the twelfth."""
    start = datetime(2025 + (month - 1) // 12, (month - 1) % 12 + 1, 10, 12, tzinfo=UTC)
    return {"started_at": start, "ended_at": None if hours is None else start + timedelta(hours=hours)}


@pytest.mark.parametrize(("mine", "theirs", "known"), [
    (5, 3, True), (None, 3, False), (5, None, True), (4.5, None, True), (None, None, None),
])
def test_a_reign_is_dated_when_no_play_that_never_closed_decides_it(mine, theirs, known):
    """Hours watched in the seventh of twelve months: a play that never closed is lent four."""
    alice = [a_play(None)._replace(**_played(month, mine if month == 7 else 5)) for month in range(1, 13)]
    bob = [OtherPlay("emby-bob", "bob", "item-2", **_played(month, theirs if month == 7 else 3)) for month in range(1, 13)]
    reign = RULES["secret_king"].read(player_of([], every_play=alice, others=Others(bob)))
    if known is None:
        assert reign.value == 0
    else:
        assert (reign.value, reign.reached(12)) == (12, datetime(2026, 1, 1, tzinfo=UTC) if known else None)


@pytest.mark.parametrize("theirs", [4, None])
def test_a_reign_may_have_begun_before_a_play_of_another_that_never_closed(theirs):
    """He was ahead in the first of thirteen months if it lasted the four hours it is lent, and never if he left at once."""
    alice = [a_play(None)._replace(**_played(month, 3.5)) for month in range(1, 14)]
    bob = [OtherPlay("emby-bob", "bob", "item-2", **_played(month, theirs if month == 1 else 3)) for month in range(1, 14)]
    reign = RULES["secret_king"].read(player_of([], every_play=alice, others=Others(bob)))
    assert (reign.value, reign.reached(12)) == (12, datetime(2026, 2, 1, tzinfo=UTC) if theirs else None)
