"""Duplicates screen: one film seen by two ways is not two, and a copy is only gone once that is sure."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from _duplicates_bench import copy, delete, link_folder, media_root
from _media_helpers import files_left, start_again

from services import duplicates
from services.media_manager import _scratch
from services.media_manager import move as move_mod

REFUSED = {"error": "same_file"}


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    return media_root(monkeypatch, tmp_path)


@pytest.fixture
def notes(monkeypatch, tmp_path) -> Path:
    monkeypatch.setattr(_scratch, "_NOTES_DIR", tmp_path / "notes")
    return tmp_path / "notes"


def _pool(monkeypatch, pool: Path, disk: Path) -> None:
    """``pool`` shows what ``disk`` holds under numbers of its own, and nothing says that it leads there."""
    link_folder(pool, disk)
    look_up = duplicates._look_up

    def seen(path: str):
        found = look_up(path)
        if found.stat is None or pool not in Path(path).parents:
            return found
        told = {name: getattr(found.stat, name) for name in ("st_mode", "st_size", "st_mtime", "st_mtime_ns")}
        return duplicates._Copy(Path(path), SimpleNamespace(st_ino=found.stat.st_ino + 1, **told))

    monkeypatch.setattr(duplicates, "_look_up", seen)


@pytest.mark.parametrize("through", ["the disk", "the pool"])
async def test_a_disk_and_the_pool_it_belongs_to_hold_one_film(authed_client, media, monkeypatch, notes, through):
    film = copy(media, "Disk 1/Films")
    _pool(monkeypatch, media / "Pool", media / "Disk 1")
    pooled = media / "Pool" / "Films" / film.name
    going, kept = (film, pooled) if through == "the disk" else (pooled, film)

    assert await delete(authed_client, going, kept) == REFUSED

    assert film.exists()
    assert files_left(media / "Disk 1") == {"Films/Test Movie.mkv": "Disk 1/Films"}
    assert list(notes.iterdir()) == []


async def test_a_pool_that_answers_from_memory_is_given_away_by_its_folder(authed_client, media, monkeypatch):
    """Asked for the film by name, it still tells of it long after: only the list of its folder is read anew."""
    film = copy(media, "Disk 1/Films")
    _pool(monkeypatch, media / "Pool", media / "Disk 1")
    look_up, memory = duplicates._look_up, {}
    monkeypatch.setattr(duplicates, "_look_up", lambda path: (
        memory.setdefault(path, look_up(path)) if "Pool" in path else look_up(path)
    ))

    assert await delete(authed_client, film, media / "Pool" / "Films" / film.name) == REFUSED

    assert film.exists()


async def test_the_same_film_by_another_way_was_told_to_stay(authed_client, media, monkeypatch):
    """A real copy is left, but the page said that the film would stay by its other way too."""
    film, other = copy(media, "Disk 1/Films"), copy(media, "B")
    _pool(monkeypatch, media / "Pool", media / "Disk 1")
    pooled = media / "Pool" / "Films" / film.name

    assert await delete(authed_client, film, pooled, other) == REFUSED
    assert film.exists()

    # To keep the other one alone says it all.
    assert await delete(authed_client, film, other) == {"success": True}
    assert (film.exists(), other.exists()) == (False, True)


@pytest.mark.parametrize("by_a_rule", [False, True], ids=["by hand", "by a rule"])
async def test_a_pool_may_name_a_file_for_a_while_after_it_went(authed_client, media, monkeypatch, by_a_rule):
    film, other = copy(media, "A", "same"), copy(media, "B", "same")
    # A rule keeps two versions, the one it chose and one that alone speaks a language: the second look asks for both.
    kept = [other, copy(media, "C")] if by_a_rule else [other]
    look_up, slept = duplicates._look_up, []

    def from_memory(path: str):
        # ``other`` is the same film by another way: it goes with it, but is still named at first.
        return duplicates._Copy(other, gone=True) if slept and Path(path) == other else look_up(path)

    monkeypatch.setattr(duplicates, "_look_up", from_memory)
    monkeypatch.setattr(duplicates.time, "sleep", slept.append)

    assert await delete(authed_client, film, *kept, every_kept=by_a_rule) == REFUSED
    assert slept == [duplicates.LATE_NAMES_S]
    assert film.exists()


async def test_two_real_copies_of_one_size_and_date(authed_client, media, notes):
    film, other = copy(media, "A", "same"), copy(media, "B", "same")

    assert await delete(authed_client, film, other) == {"success": True}

    assert files_left(media) == {"B/Test Movie.mkv": "same"}
    assert list(notes.iterdir()) == []


async def test_a_deletion_that_fails_gives_the_file_its_name_back(authed_client, media, monkeypatch, notes):
    film, other = copy(media, "A"), copy(media, "B")

    def refused(_path):
        raise PermissionError

    monkeypatch.setattr(move_mod, "_sync_delete", refused)

    assert await delete(authed_client, film, other) == {"error": "delete_failed"}
    assert files_left(media) == {"A/Test Movie.mkv": "A", "B/Test Movie.mkv": "B"}
    assert list(notes.iterdir()) == []


@pytest.mark.parametrize("then", ["its folder goes too", "the pool still names it", "its note cannot go"])
async def test_a_deletion_that_is_over_is_never_told_as_failed(authed_client, media, monkeypatch, notes, then):
    """Nothing that comes after may deny it: a cloud storage, for one, has no empty folders."""
    film, other = copy(media, "A"), copy(media, "B")
    delete_for_good, name_taken, unlink = move_mod._sync_delete, _scratch._name_taken, Path.unlink

    def note_stays(path, **kwargs):
        if path.parent == notes:
            raise PermissionError
        unlink(path, **kwargs)

    with monkeypatch.context() as patch:
        def deleted(hidden):
            delete_for_good(hidden)
            if then == "its folder goes too":
                hidden.parent.rmdir()
            elif then == "the pool still names it":
                patch.setattr(_scratch, "_name_taken", lambda path: path == hidden or name_taken(path))
            else:
                patch.setattr(Path, "unlink", note_stays)

        patch.setattr(move_mod, "_sync_delete", deleted)
        assert await delete(authed_client, film, other) == {"success": True}

    assert files_left(media) == {"B/Test Movie.mkv": "B"}
    assert len(list(notes.iterdir())) == (then == "its note cannot go")
    start_again()
    assert list(notes.iterdir()) == []


def _cut_short(film: Path) -> Path:
    """A brutal stop while the film is out of sight: its hidden place, and the note that says so."""
    hidden = film.with_name(f".mediakeeper-{'0' * 32}.aside")
    _scratch._keep_note(
        _scratch._NOTES_DIR / hidden.name,
        {"hidden": str(hidden), "name": film.name, "folder": film.parent.stat().st_ino},
    )
    film.rename(hidden)
    return hidden


def test_the_next_start_gives_its_name_back(media, notes):
    film = copy(media, "A")
    _cut_short(film)

    start_again()

    assert files_left(media) == {"A/Test Movie.mkv": "A"}
    assert list(notes.iterdir()) == []


def test_the_name_taken_meanwhile_stays_with_the_new_file(media, notes):
    film = copy(media, "A")
    _cut_short(film)
    film.write_text("new")

    start_again()

    assert files_left(media) == {"A/Test Movie.mkv": "new", "A/Test Movie (MediaKeeper).mkv": "A"}


def test_a_deletion_that_was_over_leaves_nothing_to_give_back(media, notes):
    _cut_short(copy(media, "A")).unlink()

    start_again()

    assert files_left(media) == {}
    assert list(notes.iterdir()) == []


def test_a_volume_away_is_waited_for(media, notes):
    film = copy(media, "A")
    _cut_short(film)
    # Set aside, not removed: on Linux, a folder made anew may get the number of the one that went.
    film.parent.rename(media / "unplugged")
    film.parent.mkdir()  # the mount point, empty: another folder

    start_again()
    assert len(list(notes.iterdir())) == 1

    film.parent.rmdir()
    (media / "unplugged").rename(film.parent)
    start_again()
    assert files_left(media) == {"A/Test Movie.mkv": "A"}


async def test_a_volume_that_leaves_during_a_deletion_finds_its_film_again(authed_client, media, notes, monkeypatch):
    film, other = copy(media, "Disk/Films"), copy(media, "B")
    disk, unplugged = media / "Disk", media / "unplugged"
    look_again = duplicates._why_it_comes_back

    def unplug(*asked):
        disk.rename(unplugged)
        film.parent.mkdir(parents=True)  # the mount point, empty
        return look_again(*asked)

    monkeypatch.setattr(duplicates, "_why_it_comes_back", unplug)
    assert "error" in await delete(authed_client, film, other)

    film.parent.rmdir()
    disk.rmdir()
    unplugged.rename(disk)
    start_again()

    assert files_left(media) == {"Disk/Films/Test Movie.mkv": "Disk/Films", "B/Test Movie.mkv": "B"}
    assert list(notes.iterdir()) == []


def test_a_note_about_a_place_outside_the_media_is_ignored(media, notes, tmp_path):
    outside = copy(tmp_path, "Elsewhere")
    hidden = _cut_short(outside)

    start_again()

    assert hidden.exists()
