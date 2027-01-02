"""The trash of the Duplicates page, day after day: nothing goes sooner than promised, whatever the clock says."""
from __future__ import annotations

import json
import os
import threading
import time
from datetime import timedelta
from pathlib import Path

import pytest
from _duplicates_bench import LONG_AGO, copy, media_root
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

from services.duplicate_trash import _cards, _gestures, _sweep, _trash

YEAR, HOUR = 365 * A_DAY, 3600


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    monkeypatch.setattr(os, "fsync", lambda _handle: None)  # hundreds of passages
    return media_root(monkeypatch, tmp_path).resolve()


def _days_waited(media: Path, passages) -> float | None:
    """``passages``: when each one is, and what the clock then says."""
    put(copy(media, "Films"), copy(media, "Kept"))
    for at, clock in passages:
        if _sweep.count_a_day(media / TRASH, 30, START + clock):
            return at / A_DAY
    return None


def _wrong_clock(by: float):
    return [(day * A_DAY, day * A_DAY + (by if 3 <= day < 6 else 0)) for day in range(40)]


@pytest.mark.parametrize("passages, least, most", [
    ([(day * A_DAY, day * A_DAY) for day in range(40)], 30, 30),
    # The task never starts to the second.
    ([(day * A_DAY, day * A_DAY - 300 * (day % 2)) for day in range(40)], 30, 30),
    ([(hour * HOUR, hour * HOUR) for hour in range(40 * 24)], 30, 31),
    # Other tasks go first, for hours or not at all.
    *(([(day * A_DAY + HOUR * late[day % 3], day * A_DAY + HOUR * late[day % 3]) for day in range(60)], 30, 31)
      for late in ([0, 1, 0], [1, 0, 2], [5, 0, 3])),
    # The server was off every other day: only those it ran count.
    ([(day * 2 * A_DAY, day * 2 * A_DAY) for day in range(40)], 60, 60),
    (_wrong_clock(YEAR), 30, 33),
    (_wrong_clock(-10 * YEAR), 30, 33),
    # Two programs on the same media, one of them ahead: neither may count what the other has.
    *(([(hour * HOUR, hour * HOUR + ahead) for hour in range(0, 60 * 24, 4) for ahead in (0, apart * A_DAY)], least, 60)
      for apart, least in ((0.5, 29), (1.2, 60), (1.9, 60), (2, 60))),
], ids=[
    "every day", "a few minutes early", "every hour", "late by an hour", "late by two hours", "late by five hours",
    "off every other day", "a year ahead", "ten years back", "two clocks half a day apart",
    "two clocks a day and hours apart", "two clocks nearly two days apart", "two clocks two days apart",
])
def test_thirty_days_are_thirty_days(media, passages, least, most):
    waited = _days_waited(media, passages)
    assert least <= (waited if waited is not None else 60) <= most


def test_what_is_listed_says_the_days_already_counted(media):
    put(copy(media, "Films"), copy(media, "Kept"))
    days_pass(media, 13)
    put(copy(media, "Other"), copy(media, "Kept"))
    days_pass(media, 1, start=13)

    assert sorted((entry["folder"], entry["counted"]) for entry in waiting(media)) == [("Films", 13), ("Other", 0)]


@pytest.mark.parametrize("told", [
    "", "[3]", '{"%s": "twelve"}', '{"%s": [-4, 1, 2, 30]}', '{"%s": [25, 1, 30]}', '{"%s": [NaN, 1, 2, 30]}',
    '{"%s": [25, 1, NaN, 30]}', '{"%s": [25, 1, 1e12, 30]}', '{"%s": [25, 1, 2, 0]}', '{"%s": [25, 1, 2, 366]}',
])
def test_a_count_that_was_lost_starts_again(media, told):
    entry_id = put_id(media, copy(media, "Films"), copy(media, "Kept"))
    days_pass(media, 25)
    (media / TRASH / "days.json").write_text(told.replace("%s", entry_id))

    assert days_pass(media, 40, start=25) == [55]


def test_a_full_disk_neither_loses_a_card_nor_counts_twice(media, monkeypatch):
    for name in "AB":
        put(copy(media, name), copy(media, "Kept"))
    days_pass(media, 10)
    full_disk(monkeypatch)

    for _ in range(3):
        assert _sweep.count_a_day(media / TRASH, 30, START + 10 * A_DAY) == []

    assert {(entry["state"], entry["counted"]) for entry in waiting(media)} == {("here", 10)}


def test_a_disk_that_stays_full_gets_its_room_back_on_time(media, monkeypatch):
    """What waits there is what fills it: days that no longer pass would leave it full for good."""
    for n in range(200):
        put(copy(media, f"Films/{n}"), copy(media, "Kept"))
    days_pass(media, 8)
    full_disk(monkeypatch)
    room = (media / TRASH / "days.json").stat().st_size

    assert days_pass(media, 22, start=8) == []
    assert (media / TRASH / "days.json").stat().st_size == room  # there is none to take more
    assert days_pass(media, 1, start=30) == [30] * 200


def test_what_is_due_says_what_was_kept(media):
    """The one in the same media folder follows it to another place, the other keeps its whole path."""
    kept, elsewhere = copy(media, "Kept"), copy(media.parent, "Elsewhere")
    entry_id = put_id(media, copy(media, "Films"), kept, elsewhere)
    card = json.loads((media / TRASH / entry_id / "card.json").read_text())
    date = LONG_AGO * 10**9
    assert card["kept"] == [["Kept/Test Movie.mkv", len("Kept"), date], [elsewhere.as_posix(), len("Elsewhere"), date]]

    due = _sweep.count_a_day(media / TRASH, 0, START)

    leaving = len("Films")
    assert due == [(media / TRASH, entry_id, [(str(kept), 4, leaving, date), (str(elsewhere), 9, leaving, date)], False)]


@pytest.mark.parametrize("kept, every, there, replaced", [
    (["a", "b"], False, {"b"}, True),
    (["a", "b"], True, {"b"}, False),
    (["a", "b"], True, {"a", "b", "c"}, True),
    (["a"], False, set(), False),
    ([], False, {"a"}, False),
    ([], True, {"a"}, False),
])
def test_what_still_stands_for_a_file(kept, every, there, replaced):
    """One version is enough, unless the rules let it go on the strength of several; none is never enough."""
    assert _cards.is_replaced(kept, every, there) is replaced


def test_only_the_page_erases_what_came_back_half_way(media):
    entry_id = put_id(media, copy(media, "Films"))
    (media / TRASH / entry_id).rename(media / TRASH / f"{entry_id}.returning")

    assert days_pass(media, 40) == []
    assert _gestures.erase(media / TRASH, entry_id, by_hand=False) == "already_done"
    assert seen(media)
    assert not isinstance(_gestures.erase(media / TRASH, entry_id, by_hand=True), str)
    assert seen(media) == {}


def test_a_file_nobody_knows_the_origin_of_is_never_due(media):
    entry_id = put_id(media, copy(media, "Films"))
    (media / TRASH / entry_id / "card.json").unlink()

    assert days_pass(media, 40) == []
    assert waiting(media)[0]["state"] == "unknown"


def test_an_entry_that_cannot_be_read_stops_none_of_the_others(media, monkeypatch):
    broken, whole = (put_id(media, copy(media, name)) for name in ("A", "B"))
    read_card = _cards.read_card

    def read(entry):
        if entry.name == broken:
            raise PermissionError("no access")
        return read_card(entry)

    for module in (_sweep, _trash):
        monkeypatch.setattr(module, "read_card", read)

    assert [due.entry_id for due in _sweep.count_a_day(media / TRASH, 0, START)] == [whole]
    assert {entry["id"]: entry["state"] for entry in waiting(media)} == {broken: "unknown", whole: "here"}


def test_a_passage_while_a_film_is_on_its_way_in(media, monkeypatch):
    """Two programs: the task sees the entry still empty, the film comes in, the task goes on. It must not tidy it up."""
    film = copy(media, "Films", "the film")
    card_written, looked, came_in = threading.Event(), threading.Event(), threading.Event()
    put_in_place, content_of = _gestures._put_in_place, _trash.content_of

    def come_in(src, target, *, replace):
        card_written.set()
        assert looked.wait(5)
        put_in_place(src, target, replace=replace)
        came_in.set()

    def look(entry):
        found = content_of(entry)
        looked.set()
        assert came_in.wait(5)
        return found

    monkeypatch.setattr(_gestures, "_put_in_place", come_in)
    monkeypatch.setattr(_sweep, "content_of", look)
    answers = []
    page = threading.Thread(target=lambda: answers.append(put(film)))
    page.start()
    assert card_written.wait(5)
    # Another file took the place meanwhile: as far as the task can tell, the film is back.
    film.write_text("another")
    _sweep.count_a_day(media / TRASH, 30, START)
    page.join(5)

    assert answers == [None]
    assert "the film" in seen(media).values()


def test_an_entry_taken_by_the_page_at_the_last_moment_is_left_to_it(media):
    film = copy(media, "Films", "the film")
    entry_id = put_id(media, film)
    [due] = _sweep.count_a_day(media / TRASH, 0, START)

    assert _gestures.give_back(media / TRASH, entry_id).name == film.name

    assert _gestures.erase(media / TRASH, due.entry_id, by_hand=False) == "already_done"
    assert film.read_text() == "the film"


def test_two_programs_that_erase_the_same_entry_count_it_once(media, monkeypatch):
    entry_id = put_id(media, copy(media, "Films"))
    sync_delete, answers = _gestures._sync_delete, []

    def both(path):
        if not answers:  # the other program goes through first
            answers.append(None)
            monkeypatch.setattr(_gestures, "_sync_delete", sync_delete)
            answers[0] = _gestures.erase(media / TRASH, entry_id, by_hand=False)
        sync_delete(path)

    monkeypatch.setattr(_gestures, "_sync_delete", both)
    answers.append(_gestures.erase(media / TRASH, entry_id, by_hand=True))

    assert sorted(map(type, answers), key=str) == sorted([_gestures.Done, str], key=str)
    assert "already_done" in answers


def test_four_hundred_files_are_read_in_a_moment(media):
    """Read on every visit of the page, and by the task: one file per entry, and no more."""
    for n in range(400):
        put(copy(media, f"Films/{n}", "x"))

    began = time.monotonic()
    assert len(waiting(media)) == 400
    _sweep.count_a_day(media / TRASH, 30, START)

    assert time.monotonic() - began < timedelta(seconds=15).seconds
