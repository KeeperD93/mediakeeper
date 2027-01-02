"""The trash of the Duplicates page on a hard disk that takes its time: slow is not silent."""
from __future__ import annotations

import asyncio
import os
import threading
import time
from pathlib import Path

import pytest
from _duplicates_bench import copy, media_root
from _trash_bench import START, daily_task, media_folders, put, waiting

from services.duplicate_trash import (
    _cards,
    _disks,
    _folders,
    _gestures,
    _page,
    _task,
    list_trash,
)
from services.settings import set_setting

# One file in less than the patience a disk is given, ten of them in more. And enough of it for a machine
# that runs everything else meanwhile: half a second without a turn was taken for a silent disk.
PATIENCE_S, A_FILE_S, FILES = 1.5, 0.2, 10
SIDE_BY_SIDE_S = 20


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    return media_root(monkeypatch, tmp_path).resolve()


@pytest.fixture
def slow(monkeypatch, media) -> None:
    """A full trash, on a disk that takes its time for each file."""
    for n in range(FILES):
        put(copy(media, f"Films/{n}"), copy(media, "Kept"))
    read = _cards._read

    def take_time(path, longest):
        time.sleep(A_FILE_S)
        return read(path, longest)

    monkeypatch.setattr(_cards, "_read", take_time)
    monkeypatch.setattr(_folders, "ANSWER_TIMEOUT_S", PATIENCE_S)


async def test_a_full_trash_is_read_to_the_end(media, slow):
    answers = await _folders.ask_each([str(media)], _page._read)

    assert len(answers[str(media)]) == FILES


async def test_what_is_due_there_goes(media, slow):
    answers = await _folders.ask_each([str(media)], _task._count, 0, START)

    assert len(answers[str(media)]) == FILES


async def test_one_more_reader_waits_for_the_others(media, slow):
    """They hold every thread of that disk: it answers them, so it will answer this one."""
    async with asyncio.timeout(SIDE_BY_SIDE_S):
        several = await asyncio.gather(*(_folders.ask_each([str(media)], _page._read) for _ in range(5)))

    assert [len(answers[str(media)]) for answers in several] == [FILES] * 5


async def test_a_disk_that_stops_half_way_is_silent(media, slow, monkeypatch):
    read_card, released, read = _cards.read_card, threading.Event(), []

    def stops(entry):
        read.append(entry)
        if len(read) == FILES // 2:
            released.wait(SIDE_BY_SIDE_S)
        return read_card(entry)

    monkeypatch.setattr("services.duplicate_trash._trash.read_card", stops)
    try:
        async with asyncio.timeout(SIDE_BY_SIDE_S / 2):
            assert await _folders.ask_each([str(media)], _page._read) == {str(media): None}
    finally:
        released.set()


@pytest.fixture
def stuck(monkeypatch):
    """A disk that answers nothing until told to. What was asked of it."""
    monkeypatch.setattr(_folders, "ANSWER_TIMEOUT_S", 0.05)
    released, asked = threading.Event(), []

    def work(folder):
        asked.append(folder)
        released.wait(SIDE_BY_SIDE_S)
        return []

    yield work, asked, released
    released.set()


async def test_a_silent_disk_is_not_waited_for_at_every_question(media, stuck):
    """The page sends two hundred files by twenties: each batch would wait for it."""
    work, asked, released = stuck
    folder = str(media)
    for _ in range(5):
        assert await _folders.ask_each([folder], work) == {folder: None}
    assert asked == [folder]

    released.set()
    await _folders.ask(folder, lambda: None, seconds=None)  # anything it gives is enough

    assert await _folders.ask_each([folder], work) == {folder: []}


async def test_a_silent_disk_is_asked_again_after_a_while(media, monkeypatch, stuck):
    """What was asked first may never come back: the disk was replaced meanwhile."""
    work, asked, _ = stuck
    folder = str(media)
    await _folders.ask_each([folder], work)
    clock = _disks.time.monotonic
    monkeypatch.setattr(_disks.time, "monotonic", lambda: clock() + 61)

    assert await _folders.ask_each([folder], lambda _folder: ["its files"]) == {folder: ["its files"]}
    assert asked == [folder]


async def test_what_nobody_waits_for_any_more_never_begins(media, monkeypatch):
    """A deletion given up on before its turn would take place with nobody to tell."""
    released, begun = threading.Event(), []
    folder = str(media)
    busy = [asyncio.create_task(_folders.ask(folder, released.wait, SIDE_BY_SIDE_S, seconds=None)) for _ in range(2)]
    await asyncio.sleep(0)
    try:
        with pytest.raises(TimeoutError):
            await _folders.ask(folder, begun.append, "the deletion", seconds=0.05)
    finally:
        released.set()
    # A thread is free before the program does anything else.
    time.sleep(0.05)
    await asyncio.gather(*busy)
    await _folders.ask(folder, lambda: None, seconds=None)

    assert begun == []


@pytest.mark.parametrize("question, held, kept", [
    (_task._count, "Asleep", "Awake"), (_folders._standing, "Awake", "Asleep"),
], ids=["the trash", "the version kept"])
async def test_a_disk_only_the_daily_task_wakes_empties_in_time(media, db_session, monkeypatch, question, held, kept):
    """It answers each day once a page would have given up: no day is lost, and none counts twice."""
    held, kept = media / held, media / kept
    media_folders(monkeypatch, held, kept)
    put(copy(held, "A"), copy(kept, "Kept"))
    read = _disks._read

    def wakes(folder, work, *args):
        if Path(folder).name == "Asleep" and work is question:
            time.sleep(0.3)
        return read(folder, work, *args)

    monkeypatch.setattr(_disks, "_read", wakes)
    monkeypatch.setattr(_folders, "ANSWER_TIMEOUT_S", 0.05)
    await set_setting(db_session, "duplicates.trash_days", "3")
    days_pass, counted = daily_task(monkeypatch, db_session), []
    for _ in range(4):
        await days_pass(1)
        counted.append([entry["counted"] for entry in waiting(held)])

    assert counted == [[0], [1], [2], []]


@pytest.mark.parametrize("question", [_page._read, _folders._standing], ids=["at once", "once its folders are read"])
async def test_a_version_on_a_disk_that_says_nothing_is_not_said_gone(media, db_session, monkeypatch, question):
    """The daily task waits longer, finds it there, and lets the file go: the page must not promise it will stay."""
    held, kept = media / "Awake", media / "Asleep"
    media_folders(monkeypatch, held, kept)
    put(copy(held, "A"), copy(kept, "Kept"))
    put(copy(held, "B"))
    read, released = _disks._read, threading.Event()

    def sleeps(folder, work, *args):
        if Path(folder) == kept and work is question:
            released.wait(SIDE_BY_SIDE_S)
        return read(folder, work, *args)

    monkeypatch.setattr(_disks, "_read", sleeps)
    monkeypatch.setattr(_folders, "ANSWER_TIMEOUT_S", PATIENCE_S)
    try:
        told = {entry["folder"]: entry["replaced"] for entry in (await list_trash(db_session))["items"]}
    finally:
        released.set()

    assert told == {"A": None, "B": False}


@pytest.fixture
async def last_day(media, db_session, monkeypatch):
    """A file whose version kept is on another disk, and the passage that is to delete it."""
    held, kept = media / "Held", media / "Kept"
    media_folders(monkeypatch, held, kept, media / "Other")
    version = copy(kept, "A")
    put(copy(held, "A"), version)
    await set_setting(db_session, "duplicates.trash_days", "1")
    days_pass = daily_task(monkeypatch, db_session)
    await days_pass(1)
    return version, days_pass


@pytest.mark.parametrize("deleted", [False, True], ids=["still there", "deleted meanwhile"])
async def test_an_answer_that_took_long_is_asked_again(media, monkeypatch, last_day, deleted):
    """Another disk held the question up: what the one of the version kept said at first is old by then."""
    version, days_pass = last_day
    standing, said, others = _folders._standing, threading.Event(), []

    def late(folder, kept):
        if Path(folder).name == "Other" and not others:
            others.append(folder)
            said.wait(SIDE_BY_SIDE_S)
            time.sleep(0.1)
        found = standing(folder, kept)
        if Path(folder).name == "Kept" and not said.is_set():
            if deleted:
                version.unlink()
            said.set()
        return found

    monkeypatch.setattr(_folders, "_standing", late)
    monkeypatch.setattr(_task, "ANSWER_TIMEOUT_S", 0.05)
    await days_pass(1)

    assert len(waiting(media / "Held")) == deleted


@pytest.mark.parametrize("awakes_after_s, left", [(0, 0), (0.3, 1)], ids=["at once", "too late"])
async def test_a_deletion_its_disk_held_up_does_not_begin(media, monkeypatch, last_day, awakes_after_s, left):
    """The task gave up on it long ago: somebody may have deleted the version kept since."""
    version, days_pass = last_day
    rename = os.rename

    def held_up(src, target, **more):
        if str(target).endswith(".leaving") and awakes_after_s:
            time.sleep(awakes_after_s)
            version.unlink()
        rename(src, target, **more)

    monkeypatch.setattr(_gestures.os, "rename", held_up)
    if awakes_after_s:
        # A disk that answers at once has its whole time: this machine may be the slow one.
        monkeypatch.setattr(_task, "WAKE_TIMEOUT_S", 0.2)
    await days_pass(1)

    assert len(waiting(media / "Held")) == left
