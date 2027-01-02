"""The trash of the Duplicates page on a hard disk that takes its time: slow is not silent."""
from __future__ import annotations

import asyncio
import threading
import time
from pathlib import Path

import pytest
from _duplicates_bench import copy, media_root
from _trash_bench import START, put

from services.duplicate_trash import _cards, _folders, _page, _task

# One file in less than the patience a disk is given, ten of them in more.
PATIENCE_S, A_FILE_S, FILES = 0.5, 0.1, 10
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
    await asyncio.gather(*busy)
    await _folders.ask(folder, lambda: None, seconds=None)

    assert begun == []
