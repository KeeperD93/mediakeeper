"""The trash of the Duplicates page under a power cut, worse than a brutal stop: what was written may not be on the
disk yet. The media are on one, the notes of what is out of sight on another, and each has its own delay."""
from __future__ import annotations

import errno
import os
from pathlib import Path

import pytest
from _duplicates_bench import media_root
from _media_helpers import start_again
from _power_bench import (
    AT_HOME,
    KEPT,
    Disks,
    Power,
    comes_back_whole,
    every_stop,
    film_and_kept,
    two_disks,
    watched_power,
)
from _trash_bench import put, seen, waiting

from services.duplicate_trash import _gestures
from services.media_manager import _scratch
from services.media_manager.move import _sync_delete_unless


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    return media_root(monkeypatch, tmp_path).resolve()


@pytest.fixture
def power(monkeypatch) -> Power:
    return watched_power(monkeypatch)


@pytest.fixture
def disks(monkeypatch, media, power) -> Disks:
    return two_disks(monkeypatch, power, media)


def _on_the_disks(media: Path, disks: Disks) -> tuple[Path, Path]:
    files = film_and_kept(media)
    disks.begin()
    return files


def test_a_power_cut_while_it_goes_to_the_trash_or_just_after(media, power, disks):
    for _, where in every_stop(power, lambda: _on_the_disks(media, disks), lambda files: put(*files), disks.cuts):
        comes_back_whole(media, where)


def test_the_film_is_written_where_it_goes_before_where_it_was(media, disks, monkeypatch):
    """Some disks write a folder at a time: the other way round, a power cut would leave it nowhere."""
    film, _ = _on_the_disks(media, disks)
    flushed = []
    for module in (_gestures, _scratch):
        monkeypatch.setattr(module, "_flush_folder", lambda folder: flushed.append((folder.name, film.name in os.listdir(folder))))

    put(film)

    assert flushed[-2:] == [("content", True), (film.parent.name, False)]


def test_a_disk_that_does_not_confirm_is_no_refusal(media, disks, monkeypatch):
    """The film is in the trash: told as refused, it would be looked for where it no longer is."""
    film, _ = _on_the_disks(media, disks)

    def refused(folder):
        if folder.name in ("content", film.parent.name):
            raise OSError(errno.EIO, "Input/output error")

    with monkeypatch.context() as patch:
        for module in (_gestures, _scratch):
            patch.setattr(module, "_flush_folder", refused)
        assert put(film) is None

    assert [entry["state"] for entry in waiting(media)] == ["here"]
    assert len(list(_scratch._NOTES_DIR.iterdir())) == 1  # the next start makes sure that nothing is out of sight
    start_again()
    assert list(_scratch._NOTES_DIR.iterdir()) == []


def test_a_power_cut_while_it_is_deleted_for_good_or_just_after(media, power, disks):
    """There still, or gone: never there under a name nobody sees."""
    for _, where in every_stop(
        power, lambda: _on_the_disks(media, disks), lambda files: _sync_delete_unless(files[0], lambda _hidden: None),
        disks.cuts,
    ):
        assert seen(media).keys() | {"Films/Test Movie/Test Movie.mkv"} == AT_HOME.keys() | KEPT.keys(), where
