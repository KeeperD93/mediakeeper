"""A stop at every single thing a gesture writes, then a new start: what is left of the film, and of its subtitles."""
from __future__ import annotations

import builtins
import contextlib
import io
import os
import shutil
from pathlib import Path

import pytest
from _duplicates_bench import copy
from _media_helpers import start_again
from _trash_bench import TRASH, seen, waiting

from services.duplicate_trash import _gestures
from services.media_manager import _claims, _io, _scratch

FILES = {"Test Movie.mkv": "the film", "Test Movie.fr.srt": "in French", "Test Movie.en.forced.srt": "in English"}
AT_HOME = {f"Films/Test Movie/{name}": text for name, text in FILES.items()}
KEPT = {"Kept/Test Movie 4K.mkv": "the version kept"}


class Killed(BaseException):
    """Nothing catches it but the tests."""


class Power:
    """Goes at the write number ``at``: before it is done, or just after."""

    def __init__(self) -> None:
        self.wrote = lambda: None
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
            written = write(*args, **kwargs)
            self.wrote()
            return written
        if self.done:
            with contextlib.suppress(OSError):  # refused, and stopped all the same
                write(*args, **kwargs)
            self.wrote()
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


def watched_power(monkeypatch) -> Power:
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


class Disks:
    """The media on one, the notes of what is out of sight on another. Cut, one holds all that was written, and the
    other only some of it: any of its states since it was last told to flush."""

    def __init__(self, *roots: Path) -> None:
        self.roots = roots

    def begin(self) -> None:
        """All there is now is on the disk."""
        self.flushed = {path.stat().st_ino for root in self.roots for path in root.rglob("*") if path.is_file()}
        self.states = {root: [self._look(root)] for root in self.roots}

    def _look(self, root: Path, *, late: bool = True) -> dict[str, str | None]:
        """``None`` for a folder. On a disk that is late, nothing in a file that was never flushed itself."""
        return {
            path.relative_to(root).as_posix(): None if path.is_dir()
            else "" if late and path.stat().st_ino not in self.flushed else path.read_text()
            for path in root.rglob("*")
        }

    def wrote(self) -> None:
        for root, states in self.states.items():
            states.append(self._look(root))

    def flush(self, folder: Path) -> None:
        [root] = [root for root in self.roots if root in (folder, *folder.parents)]
        self.states[root] = [self._look(root)]

    def cuts(self):
        """Every way they may be found again, one after the other."""
        now = {root: self._look(root, late=False) for root in self.roots}
        for late, states in self.states.items():
            for n, state in enumerate(states):
                for root in self.roots:
                    self._set(root, state if root == late else now[root])
                yield f"{late.name} {len(states) - n - 1} writes late"

    @staticmethod
    def _set(root: Path, state: dict[str, str | None]) -> None:
        root.mkdir(exist_ok=True)
        for path in sorted(root.rglob("*"), reverse=True):
            if path.relative_to(root).as_posix() not in state:
                path.rmdir() if path.is_dir() else path.unlink()
        for name, text in sorted(state.items()):
            if text is None:
                (root / name).mkdir(exist_ok=True)
            else:
                (root / name).write_text(text)


def two_disks(monkeypatch, power: Power, media: Path) -> Disks:
    disks = Disks(media, _scratch._NOTES_DIR)
    power.wrote = disks.wrote
    for module in (_gestures, _scratch):
        monkeypatch.setattr(module, "_flush_folder", disks.flush)
    monkeypatch.setattr(os, "fsync", lambda handle: disks.flushed.add(os.fstat(handle).st_ino))
    return disks


def film_and_kept(media: Path) -> tuple[Path, Path]:
    for left in [*media.iterdir(), _scratch._NOTES_DIR]:
        shutil.rmtree(left, ignore_errors=True)
    for name, text in FILES.items():
        copy(media, "Films/Test Movie", text, name)
    return media / "Films/Test Movie/Test Movie.mkv", copy(media, "Kept", "the version kept", "Test Movie 4K.mkv")


def begin_again(power: Power) -> None:
    power.rest()
    _claims._claimed.clear()
    start_again()


def every_stop(power: Power, prepare, gesture, cuts=lambda: [""]):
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
            power.rest()
            for cut in cuts():
                begin_again(power)
                yield prepared, f"stopped {'after' if done else 'before'} write {at} of {writes}, {cut}"


def comes_back_whole(media: Path, where: str) -> None:
    """In the list or at its place, and nowhere else: one more click at most brings all of it home."""
    left = {name: text for name, text in seen(media).items() if text == "the film"}
    assert len(left) == 1, where
    for entry in waiting(media):
        assert not isinstance(_gestures.give_back(media / TRASH, entry["id"]), str), where
    assert seen(media) == AT_HOME | KEPT, where
    assert waiting(media) == [], where
