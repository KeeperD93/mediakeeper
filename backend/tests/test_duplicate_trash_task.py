"""The daily task of the trash of the Duplicates page: what it lets go, and what it never touches."""
from __future__ import annotations

import asyncio
import json
import os
import threading
import zipfile
from pathlib import Path

import pytest
from _duplicates_bench import copy, link_folder, media_root, shown
from _trash_bench import (
    A_DAY,
    START,
    TRASH,
    media_folders,
    put,
    put_id,
    seen,
    silent_disk,
    waiting,
)
from sqlalchemy import delete, select

from models.duplicate_cleanup import DoublonCleanup
from models.settings import Setting
from services import media_manager
from services.backup import restore_backup, restore_json_backup
from services.duplicate_trash import (
    _folders,
    _gestures,
    _task,
    empty_trash,
    get_trash_settings,
    list_trash,
)
from services.duplicates import Told, delete_copy
from services.media_manager import categories
from services.settings import set_setting

SIDE_BY_SIDE_S = 10


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    return media_root(monkeypatch, tmp_path).resolve()


@pytest.fixture
def days_pass(monkeypatch, db_session, media):
    """The task, once a day for so many days, each from the day after the last."""
    day = 0

    async def passages(number: int) -> None:
        nonlocal day
        await media_manager.save_categories(db_session, categories._categories_cache[:])
        for _ in range(number):
            monkeypatch.setattr(_task.time, "time", lambda now=START + day * A_DAY: now)
            await empty_trash(db_session)
            day += 1

    return passages


async def gone(db) -> list[tuple]:
    return [(row.action, row.filename, row.size_bytes) for row in (await db.scalars(select(DoublonCleanup))).all()]


async def test_a_file_goes_after_the_days_it_was_promised(media, db_session, days_pass):
    put(copy(media, "A", "x" * 10), copy(media, "Kept"))

    await days_pass(30)
    assert len(waiting(media)) == 1 and await gone(db_session) == []
    await days_pass(1)

    assert seen(media) == {"Kept/Test Movie.mkv": "Kept"}
    assert await gone(db_session) == [("deleted", "Test Movie.mkv", 10)]


async def test_the_days_of_the_setting_are_read_at_each_passage(media, db_session, days_pass):
    put(copy(media, "A"), copy(media, "Kept"))
    await set_setting(db_session, "duplicates.trash_days", "60")
    await days_pass(40)
    assert len(waiting(media)) == 1

    await set_setting(db_session, "duplicates.trash_days", "5")
    await days_pass(1)
    assert waiting(media) == []


async def test_installed_again_it_empties_no_sooner(media, db_session, days_pass):
    """A new database knows nothing of the year that was chosen, nor of when: the disk does."""
    put(copy(media, "A"), copy(media, "Kept"))
    await days_pass(5)
    await set_setting(db_session, "duplicates.trash_days", "365")
    await days_pass(95)

    await db_session.execute(delete(Setting).where(Setting.key == "duplicates.trash_days"))
    await db_session.commit()
    await days_pass(1)

    [entry] = (await list_trash(db_session))["items"]
    assert entry["left"] == 365 - 100
    put(copy(media, "Since"), copy(media, "Kept"))
    await days_pass(1)
    assert sorted(entry["left"] for entry in (await list_trash(db_session))["items"]) == [30, 365 - 101]

    await set_setting(db_session, "duplicates.trash_days", "60")
    await days_pass(1)
    assert [entry["folder"] for entry in waiting(media)] == ["Since"]


async def test_turned_off_the_trash_still_empties(media, db_session, days_pass):
    put(copy(media, "A"), copy(media, "Kept"))
    await set_setting(db_session, "duplicates.trash_on", "false")

    await days_pass(31)

    assert waiting(media) == []


@pytest.mark.parametrize("lost", ["deleted", "emptied", "put in the trash too", "a link into the trash"])
async def test_the_last_version_known_never_goes_alone(media, db_session, days_pass, lost):
    film, kept = copy(media, "A", "the film"), copy(media, "Kept", name="Test Movie 4K.mkv")
    put(film, kept)
    await days_pass(10)
    if lost == "deleted":
        assert (await media_manager.delete_file(str(kept)))["success"]
    elif lost == "emptied":
        kept.write_text("")
    else:
        entry_id = put_id(media, kept)
    if lost == "a link into the trash":
        kept.parent.rmdir()
        link_folder(kept.parent, media / TRASH / entry_id / "content")

    await days_pass(50)

    assert "the film" in seen(media).values()
    assert await gone(db_session) == []


def _cut_short(kept: Path) -> None:
    copy(kept.parent, "", "x" * 10, kept.name)


def _half_of_it(kept: Path) -> None:
    copy(kept.parent, "", "x" * 2500, kept.name)


def _written_to_when_the_other_is_due(kept: Path) -> None:
    os.utime(kept, (START + 40 * A_DAY, START + 40 * A_DAY))


def _without_its_videos(kept: Path) -> None:
    (kept / "00000.m2ts").unlink()


@pytest.mark.parametrize("damage, size, refusal", [
    # 0: the media server gave none.
    (_cut_short, 0, "copy_not_verified"), (_half_of_it, 5000, "copy_changed"),
    (_written_to_when_the_other_is_due, 5000, "copy_recent"), (_without_its_videos, 5000, "no_other_copy"),
])
async def test_what_a_deletion_asks_of_the_version_kept_is_asked_again_at_the_end(
    media, db_session, days_pass, damage, size, refusal,
):
    """A file there is no film yet: it may be all that is left of the one that was kept."""
    film, kept = copy(media, "A", "x" * 5000), copy(media, "Kept", "y" * 5000)
    if damage is _without_its_videos:
        kept = copy(media, "Disc", "y" * 5000, "00000.m2ts").parent
        copy(media, "Disc", "x" * 5000, "poster.jpg")
    told = [shown(kept, size_bytes=size)]
    assert await delete_copy(shown(film), told, Told()) == {"success": True, "size": 5000}
    await set_setting(db_session, "duplicates.trash_days", "40")
    await days_pass(40)

    damage(kept)
    await days_pass(1)

    assert await delete_copy(shown(copy(media, "Witness", "x" * 5000)), told, Told(for_good=True)) == {"error": refusal}
    [entry] = (await list_trash(db_session))["items"]
    assert (entry["left"], entry["replaced"]) == (0, False)
    assert await gone(db_session) == []


async def test_a_rule_that_kept_two_versions_needs_them_both(media, db_session, days_pass):
    best, spoken = copy(media, "Best"), copy(media, "Spoken")
    put(copy(media, "A"), best, spoken, every=True)
    put(copy(media, "B"), best, spoken)
    best.unlink()

    await days_pass(40)

    assert [entry["folder"] for entry in waiting(media)] == ["A"]


async def test_a_deletion_cut_short_is_ended_whatever_is_kept(media, db_session, days_pass):
    entry_id = put_id(media, copy(media, "A"))
    (media / TRASH / entry_id).rename(media / TRASH / f"{entry_id}.leaving")

    await days_pass(1)

    assert seen(media) == {}
    assert await gone(db_session) == [("deleted", "Test Movie.mkv", 1)]


async def test_the_media_folders_are_those_of_the_settings_today(media, db_session, monkeypatch, days_pass):
    """The background work is another program than the pages: what they change reaches it through the database alone."""
    films, series = media / "Films", media / "Series"
    media_folders(monkeypatch, films, series)
    removed, added = put_id(films, copy(films, "A"), copy(films, "Kept")), put_id(series, copy(series, "A"), copy(series, "Kept"))
    only_series = [folder for folder in categories._categories_cache if folder["label"] == "Series"]
    only_films = [folder for folder in categories._categories_cache if folder["label"] == "Films"]
    await media_manager.save_categories(db_session, only_series)

    for day in range(31):
        monkeypatch.setattr(categories, "_categories_cache", only_films[:])  # as this program read them at its start
        monkeypatch.setattr(_task.time, "time", lambda now=START + day * A_DAY: now)
        await empty_trash(db_session)

    assert [entry["id"] for entry in waiting(films)] == [removed]
    assert waiting(series) == [], added


async def test_an_entry_that_resists_stops_none_of_the_others(media, db_session, monkeypatch, days_pass):
    kept = copy(media, "Kept")
    for name in "ABC":
        put(copy(media, name, name), kept)
    sync_delete = _gestures._sync_delete

    def refused(path):
        if any(file.read_text() == "B" for file in path.rglob("*.mkv")):
            raise PermissionError("read only")
        sync_delete(path)

    monkeypatch.setattr(_gestures, "_sync_delete", refused)
    await days_pass(31)
    assert [(entry["folder"], entry["state"]) for entry in waiting(media)] == [("B", "leaving")]

    monkeypatch.setattr(_gestures, "_sync_delete", sync_delete)
    await days_pass(1)
    assert waiting(media) == []


async def test_a_disk_that_does_not_answer_holds_nothing_up(media, db_session, monkeypatch, days_pass):
    mute = media.parent / "Mute"
    media_folders(monkeypatch, mute, media)
    put(copy(media, "A"), copy(media, "Kept"))
    answering, released = _folders.os.path.isdir, threading.Event()

    def isdir(path):
        if Path(path) == mute:
            released.wait(SIDE_BY_SIDE_S)
        return answering(path)

    monkeypatch.setattr(_folders.os.path, "isdir", isdir)
    silent_disk(monkeypatch, _folders, mute)
    await set_setting(db_session, "duplicates.trash_days", "1")
    try:
        async with asyncio.timeout(SIDE_BY_SIDE_S):
            await days_pass(2)
    finally:
        released.set()

    assert waiting(media) == []


async def test_a_disk_that_stops_while_it_erases_lets_the_other_tasks_go_on(media, db_session, monkeypatch, days_pass):
    other = media.parent / "Other"
    media_folders(monkeypatch, media, other)
    for folder in (media, other):
        put(copy(folder, "A"), copy(folder, "Kept"))
    sync_delete, released = _gestures._sync_delete, threading.Event()

    def stuck(path):
        if media in path.parents:
            released.wait(SIDE_BY_SIDE_S)
        sync_delete(path)

    monkeypatch.setattr(_gestures, "_sync_delete", stuck)
    silent_disk(monkeypatch, _task, media)
    await set_setting(db_session, "duplicates.trash_days", "1")
    try:
        async with asyncio.timeout(SIDE_BY_SIDE_S):
            await days_pass(2)
    finally:
        released.set()

    assert waiting(other) == []


@pytest.mark.parametrize("archived", [{"duplicates.trash_days": "5"}, {}], ids=["shorter then", "before the trash"])
async def test_an_older_backup_given_back_shortens_nothing(media, db_session, tmp_path, days_pass, archived):
    """Sixty days were promised: the five of then would let it go at the next passage."""
    put(copy(media, "A"), copy(media, "Kept"))
    await set_setting(db_session, "duplicates.trash_days", "60")
    await days_pass(40)
    archive = tmp_path / "mediakeeper_backup_20261201_030000.zip"
    with zipfile.ZipFile(archive, "w") as content:
        folders = json.dumps(categories._categories_cache)
        content.writestr("settings.json", json.dumps({"media_categories": folders, **archived}))

    await restore_backup(db_session, archive, {"settings": True})
    await days_pass(1)

    assert len(waiting(media)) == 1


@pytest.mark.parametrize("here, archived, then", [
    (None, "365", 365), (None, "5", 30), (None, "soon", 30), (None, 365, 365), (None, None, 30), ("60", "90", 90),
    ("60", "59", 60),
])
async def test_a_backup_given_back_brings_a_longer_delay_back(db_session, here, archived, then):
    if here:
        await set_setting(db_session, "duplicates.trash_days", here)

    await restore_json_backup(db_session, {"duplicates.trash_days": archived})

    assert (await get_trash_settings(db_session)).days == then
