"""The trash of the Duplicates page, cut short by a brutal stop at every single thing it writes, then started again.

A program that was killed does nothing more: from the stop on, every write is refused, ``finally`` blocks included.
Judged from the disk and from what the page lists: the film is never lost, never out of reach."""
from __future__ import annotations

import builtins
import contextlib
import io
import os
import shutil
from pathlib import Path

import pytest
from _duplicates_bench import copy, media_root
from _media_helpers import start_again
from _trash_bench import A_DAY, START, TRASH, days_pass, put, put_id, seen, waiting

from services.duplicate_trash import _gestures, _sweep
from services.media_manager import _claims, _io, _scratch

FILES = {"Test Movie.mkv": "the film", "Test Movie.fr.srt": "in French", "Test Movie.en.forced.srt": "in English"}
AT_HOME = {f"Films/Test Movie/{name}": text for name, text in FILES.items()}
KEPT = {"Kept/Test Movie 4K.mkv": "the version kept"}


class Killed(BaseException):
    """Nothing catches it but the tests."""


class Power:
    """Goes at the write number ``at``: before it is done, or just after."""

    def __init__(self) -> None:
        self.rest()

    def rest(self) -> None:
        self.on, self.written, self.at, self.done, self.dead = False, 0, None, False, False

    def through(self, write, *args, half=None, **kwargs):
        if self.dead:
            raise Killed
        if not self.on:
            return write(*args, **kwargs)
        self.written += 1
        if self.written != self.at:
            return write(*args, **kwargs)
        if self.done:
            with contextlib.suppress(OSError):  # refused, and stopped all the same
                write(*args, **kwargs)
        elif half:
            half()
        self.dead = True
        raise Killed


class _Written:
    """A file being written: the stop may leave half of it."""

    def __init__(self, file, power: Power) -> None:
        self._file, self._power = file, power

    def write(self, text):
        return self._power.through(self._file.write, text, half=lambda: self._file.write(text[:len(text) // 2]))

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self._file.close()

    def __getattr__(self, name):
        return getattr(self._file, name)


@pytest.fixture
def power(monkeypatch) -> Power:
    power = Power()

    def watched(write):
        return lambda *args, **kwargs: power.through(write, *args, **kwargs)

    for name in ("rename", "replace", "mkdir", "rmdir", "unlink"):
        monkeypatch.setattr(os, name, watched(getattr(os, name)))
    # The call that refuses a taken name goes round ``os`` on Linux.
    monkeypatch.setattr(_io, "rename_unless_taken", watched(_io.rename_unless_taken))
    real_open = io.open

    def watched_open(path, mode="r", *args, **kwargs):
        if not any(letter in mode for letter in "wax+"):
            return real_open(path, mode, *args, **kwargs)
        return _Written(power.through(real_open, path, mode, *args, **kwargs), power)

    monkeypatch.setattr(builtins, "open", watched_open)
    monkeypatch.setattr(io, "open", watched_open)
    monkeypatch.setattr(os, "fsync", lambda _handle: None)  # hundreds of them, and no real stop here
    return power


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    return media_root(monkeypatch, tmp_path).resolve()


def _film_and_kept(media: Path) -> tuple[Path, Path]:
    for left in [*media.iterdir(), _scratch._NOTES_DIR]:
        shutil.rmtree(left, ignore_errors=True)
    for name, text in FILES.items():
        copy(media, "Films/Test Movie", text, name)
    return media / "Films/Test Movie/Test Movie.mkv", copy(media, "Kept", "the version kept", "Test Movie 4K.mkv")


def _start_again(power: Power) -> None:
    power.rest()
    _claims._claimed.clear()
    start_again()


def _every_stop(power: Power, prepare, gesture):
    """Play the gesture once whole, then once per write and per side of it, each from the start."""
    prepared = prepare()
    power.on = True
    gesture(prepared)
    writes = power.written
    assert writes
    for at in range(1, writes + 1):
        for done in (False, True):
            power.rest()
            prepared = prepare()
            power.on, power.at, power.done = True, at, done
            with pytest.raises(Killed):
                gesture(prepared)
            _start_again(power)
            yield prepared, f"stopped {'after' if done else 'before'} write {at} of {writes}"


def _comes_back_whole(media: Path, where: str) -> None:
    """In the list or at its place, and nowhere else: one more click at most brings all of it home."""
    left = {name: text for name, text in seen(media).items() if text == "the film"}
    assert len(left) == 1, where
    for entry in waiting(media):
        assert not isinstance(_gestures.give_back(media / TRASH, entry["id"]), str), where
    assert seen(media) == AT_HOME | KEPT, where
    assert waiting(media) == [], where


def test_going_to_the_trash(media, power):
    for _, where in _every_stop(power, lambda: _film_and_kept(media), lambda files: put(*files)):
        _comes_back_whole(media, where)


def _in_trash(media: Path) -> str:
    return put_id(media, *_film_and_kept(media))


def test_coming_back(media, power):
    for _, where in _every_stop(
        power, lambda: _in_trash(media), lambda entry_id: _gestures.give_back(media / TRASH, entry_id),
    ):
        _comes_back_whole(media, where)


def test_coming_back_under_another_name(media, power):
    def prepare() -> str:
        entry_id = _in_trash(media)
        copy(media, "Films/Test Movie", "another", "Test Movie.mkv")
        return entry_id

    for entry_id, where in _every_stop(power, prepare, lambda entry_id: _gestures.give_back(media / TRASH, entry_id)):
        for entry in waiting(media):
            assert entry["id"] == entry_id
            _gestures.give_back(media / TRASH, entry_id)
        assert seen(media) == KEPT | {"Films/Test Movie/Test Movie.mkv": "another"} | {
            f"Films/Test Movie/Test Movie (MediaKeeper){name.removeprefix('Test Movie')}": text
            for name, text in FILES.items()
        }, where


def test_being_erased_by_hand(media, power):
    """Asked for: the next passage ends it, without waiting for its thirty days."""
    for _, where in _every_stop(
        power, lambda: _in_trash(media), lambda entry_id: _gestures.erase(media / TRASH, entry_id, by_hand=True),
    ):
        if any(entry["state"] == "here" for entry in waiting(media)):
            _comes_back_whole(media, where)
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

    for _, where in _every_stop(
        power, prepare, lambda _: _sweep.count_a_day(media / TRASH, 30, START + days * A_DAY),
    ):
        [entry] = waiting(media)
        assert entry["state"] == "here" and entry["counted"] <= days, where
        gone = days_pass(media, 40, start=days + 1)
        assert len(gone) == 1 and gone[0] >= 30, where


def test_what_a_stop_left_behind_is_tidied_up(media, power):
    """Once the film has its name back, the entry made for it goes."""
    for _, where in _every_stop(power, lambda: _film_and_kept(media), lambda files: put(*files)):
        if not waiting(media):
            days_pass(media, 1)
            left = [path for path in (media / TRASH).glob("*") if path.is_dir()]
            # One whose card was never written stays: it may be another program's, half way through the same.
            assert [path for path in left if (path / "card.json").exists()] == [], where
