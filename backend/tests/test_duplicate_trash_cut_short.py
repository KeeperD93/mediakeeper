"""The trash of the Duplicates page, cut short by a brutal stop at every single thing it writes, then started again.

A program that was killed does nothing more: from the stop on, every write is refused, ``finally`` blocks included.
Judged from the disk and from what the page lists: the film is never lost, never out of reach."""
from __future__ import annotations

from pathlib import Path

import pytest
from _duplicates_bench import copy, media_root
from _power_bench import (
    FILES,
    KEPT,
    Power,
    comes_back_whole,
    every_stop,
    film_and_kept,
    watched_power,
)
from _trash_bench import (
    A_DAY,
    START,
    TRASH,
    days_pass,
    full_disk,
    put,
    put_id,
    seen,
    waiting,
)

from services.duplicate_trash import _gestures, _sweep


@pytest.fixture
def power(monkeypatch) -> Power:
    return watched_power(monkeypatch)


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    return media_root(monkeypatch, tmp_path).resolve()


def test_going_to_the_trash(media, power):
    for _, where in every_stop(power, lambda: film_and_kept(media), lambda files: put(*files)):
        comes_back_whole(media, where)


def _in_trash(media: Path) -> str:
    return put_id(media, *film_and_kept(media))


def test_coming_back(media, power):
    for _, where in every_stop(
        power, lambda: _in_trash(media), lambda entry_id: _gestures.give_back(media / TRASH, entry_id),
    ):
        comes_back_whole(media, where)


def test_coming_back_under_another_name(media, power):
    def prepare() -> str:
        entry_id = _in_trash(media)
        copy(media, "Films/Test Movie", "another", "Test Movie.mkv")
        return entry_id

    for entry_id, where in every_stop(power, prepare, lambda entry_id: _gestures.give_back(media / TRASH, entry_id)):
        for entry in waiting(media):
            assert entry["id"] == entry_id
            _gestures.give_back(media / TRASH, entry_id)
        assert seen(media) == KEPT | {"Films/Test Movie/Test Movie.mkv": "another"} | {
            f"Films/Test Movie/Test Movie (MediaKeeper){name.removeprefix('Test Movie')}": text
            for name, text in FILES.items()
        }, where


def test_being_erased_by_hand(media, power):
    """Asked for: the next passage ends it, without waiting for its thirty days."""
    for _, where in every_stop(
        power, lambda: _in_trash(media), lambda entry_id: _gestures.erase(media / TRASH, entry_id, by_hand=True),
    ):
        if any(entry["state"] == "here" for entry in waiting(media)):
            comes_back_whole(media, where)
            continue
        days_pass(media, 1)
        assert seen(media) == KEPT, where
        assert waiting(media) == [], where


@pytest.mark.parametrize("days", [0, 1, 29])
def test_counting_a_day(media, power, days):
    """What is cut short costs a day at worst, never the origin of a file, nor a day too soon."""
    def prepare() -> str:
        entry_id = _in_trash(media)
        days_pass(media, days)
        return entry_id

    for _, where in every_stop(
        power, prepare, lambda _: _sweep.count_a_day(media / TRASH, 30, START + days * A_DAY),
    ):
        [entry] = waiting(media)
        assert entry["state"] == "here" and entry["counted"] <= days, where
        gone = days_pass(media, 40, start=days + 1)
        assert len(gone) == 1 and gone[0] >= 30, where


def test_counting_a_day_on_a_full_disk(media, power, monkeypatch):
    """Written over, the days cut short may be lost: they start again, and the film waits longer."""
    def prepare() -> str:
        entry_id = _in_trash(media)
        days_pass(media, 12)
        return entry_id

    def count(_entry_id) -> None:
        with monkeypatch.context() as patch:
            full_disk(patch)
            _sweep.count_a_day(media / TRASH, 30, START + 12 * A_DAY)

    for _, where in every_stop(power, prepare, count):
        gone = days_pass(media, 60, start=13)
        assert len(gone) == 1 and gone[0] >= 30, where


def test_what_a_stop_left_behind_is_tidied_up(media, power):
    """Once the film has its name back, the entry made for it goes."""
    for _, where in every_stop(power, lambda: film_and_kept(media), lambda files: put(*files)):
        if not waiting(media):
            days_pass(media, 1)
            left = [path for path in (media / TRASH).glob("*") if path.is_dir()]
            # One whose card was never written stays: it may be another program's, half way through the same.
            assert [path for path in left if (path / "card.json").exists()] == [], where
