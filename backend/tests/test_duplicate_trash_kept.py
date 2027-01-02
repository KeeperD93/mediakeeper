"""The versions kept that stand for a file of the trash: it is their presence, and nothing else, that lets it go."""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from _duplicates_bench import LONG_AGO, copy, media_root, shown
from _media_helpers import needs_symlinks
from _trash_bench import A_DAY, TRASH, daily_task, put, put_id, seen, waiting

from services.duplicate_trash import _gestures, _task, _trash, list_trash
from services.duplicates import Told, delete_copy
from services.media_manager import apply_rename
from services.settings import set_setting


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    return media_root(monkeypatch, tmp_path).resolve()


@pytest.fixture
async def days_pass(monkeypatch, db_session, media):
    """The daily task, with a delay of two days: what is put there goes at the third passage."""
    await set_setting(db_session, "duplicates.trash_days", "2")
    return daily_task(monkeypatch, db_session)


async def test_a_version_kept_that_goes_during_the_passage_no_longer_stands(media, monkeypatch, days_pass):
    """Large files leave one by one: what was seen before the first is no longer true at the last."""
    kept = {name: copy(media, f"Kept/{name}") for name in "ABC"}
    for name, version in kept.items():
        put(copy(media, name), version)
    await days_pass(2)
    erase = _task.erase

    def alice_deletes_the_others(trash, entry_id, **how):
        [leaving] = [entry["folder"] for entry in waiting(media) if entry["id"] == entry_id]
        for name, version in kept.items():
            if name != leaving:
                version.unlink(missing_ok=True)
        return erase(trash, entry_id, **how)

    monkeypatch.setattr(_task, "erase", alice_deletes_the_others)
    await days_pass(1)

    left = [entry["folder"] for entry in waiting(media)]
    assert sorted(left + [name for name, version in kept.items() if version.exists()]) == ["A", "B", "C"]


async def test_a_deletion_cut_short_ends_only_while_a_version_kept_stands(media, db_session, monkeypatch, days_pass):
    """Begun while it stood, taken up again days later: what it left may be the last copy by then."""
    kept = copy(media, "Kept")
    entry_id = put_id(media, copy(media, "A", "the film"), kept)
    await days_pass(2)

    def refused(_path):
        raise PermissionError("read only")

    with monkeypatch.context() as patch:
        patch.setattr(_gestures, "_sync_delete", refused)
        await days_pass(1)
    assert waiting(media)[0]["state"] == "leaving"
    kept.unlink()
    await days_pass(2)

    # Among those that wait, with the days it had: it can be put back.
    [entry] = (await list_trash(db_session))["items"]
    assert (entry["state"], entry["left"], entry["replaced"]) == ("here", 0, False)
    assert _gestures.give_back(media / TRASH, entry_id).name == "Test Movie.mkv"
    assert seen(media) == {"A/Test Movie.mkv": "the film"}


async def test_a_deletion_that_only_left_its_card_ends_whatever_is_kept(media, days_pass):
    entry_id = put_id(media, copy(media, "A"))
    leaving = (media / TRASH / entry_id).rename(media / TRASH / f"{entry_id}.leaving")
    (leaving / "content" / "Test Movie.mkv").unlink()

    await days_pass(1)

    assert _trash.entries(media / TRASH) == []


@pytest.mark.parametrize("told", [0, 6500], ids=["weighed here", "weighed by the media server"])
@pytest.mark.parametrize("change, goes", [
    (lambda disc: copy(disc, "", "d" * 900, "movie.nfo"), True),
    (lambda disc: (disc / "movie.nfo").unlink(), True),
    (lambda disc: copy(disc, "Extras", "y" * 100, "trailer.mkv"), True),
    # A heavier picture makes up for nothing.
    (lambda disc: (disc / "BDMV/STREAM/00001.m2ts").unlink() or copy(disc, "", "p" * 5000, "poster.jpg"), False),
], ids=["described in fewer words", "no longer described", "one more video", "one video less"])
async def test_a_disc_kept_as_a_folder_is_known_by_its_videos(media, db_session, days_pass, told, change, goes):
    """The media server writes its descriptions and its pictures anew when it likes."""
    disc = media / "Disc"
    for name, size in (("BDMV/STREAM/00000.m2ts", 5000), ("BDMV/STREAM/00001.m2ts", 500), ("movie.nfo", 1000)):
        copy(disc, "", "y" * size, name)
    film = copy(media, "A", "x" * 5000)
    assert "success" in await delete_copy(shown(film), [shown(disc, size_bytes=told)], Told())

    change(disc)
    await days_pass(3)

    assert (waiting(media) == []) is goes


async def test_a_version_kept_renamed_in_its_folder_still_stands(media, db_session, days_pass):
    """Cleaned first, renamed afterwards: nothing was lost in between."""
    film, kept = copy(media, "Films", "x" * 900, "Test.Movie.2160p.mkv"), copy(media, "Films", "y" * 800, "Test.Movie.1080p.mkv")
    other = copy(media, "Films", "z" * 800, "Another Movie.mkv")  # as heavy, by chance
    os.utime(other, (LONG_AGO + A_DAY, LONG_AGO + A_DAY))
    put(film, kept)
    for name in ("Test Movie.mkv", "Test Movie (2020).mkv"):
        assert "error" not in await apply_rename(str(kept), name)
        kept = kept.with_name(name)

    assert (await list_trash(db_session))["items"][0]["replaced"] is True
    await days_pass(3)

    assert waiting(media) == []
    assert kept.read_text() == "y" * 800


async def test_the_rules_find_each_version_they_keep_under_its_new_name(media, days_pass):
    best, spoken = copy(media, "Films", "b" * 800, "Best.mkv"), copy(media, "Films", "s" * 700, "Spoken.mkv")
    put(copy(media, "A"), best, spoken, every=True)
    put(copy(media, "B"), best, spoken, every=True)
    best.rename(best.with_name("Test Movie (2020).mkv"))
    await days_pass(2)
    assert len(waiting(media)) == 2

    spoken.rename(spoken.with_name("Test Movie (2020) - fr.mkv"))
    await days_pass(1)

    assert waiting(media) == []


def _renamed(kept: Path, name: str = "Test Movie (2020).mkv") -> Path:
    kept.parent.joinpath(name).parent.mkdir(exist_ok=True)
    return kept.rename(kept.parent / name)


def _written_to(kept: Path) -> None:
    os.utime(_renamed(kept), (LONG_AGO + 60, LONG_AGO + 60))


def _with_a_twin(kept: Path) -> None:
    copy(kept.parent, "", kept.read_text(), "Twin.mkv")
    _renamed(kept)


def _its_name_taken(kept: Path) -> None:
    _renamed(kept)
    copy(kept.parent, "", "another film", kept.name)


@pytest.mark.parametrize("fate", [
    lambda kept: _renamed(kept, "../Elsewhere/Test Movie.mkv"),
    lambda kept: _renamed(kept, "Below/Test Movie.mkv"),
    lambda kept: copy(kept.parent, "", "y" * 801, _renamed(kept).name),
    lambda kept: _renamed(kept, ".Test Movie.mkv"),
    lambda kept: _renamed(kept, "Test Movie.mkv.part"),
    _written_to,
    _with_a_twin,
    _its_name_taken,
    Path.unlink,
    pytest.param(lambda kept: kept.symlink_to(_renamed(kept, "../Elsewhere/Test Movie.mkv")) or _renamed(kept), marks=needs_symlinks),
], ids=[
    "in another folder", "in a folder below", "one byte more", "hidden", "no longer a video", "written to since",
    "two of them", "its name taken by another", "deleted", "a link",
])
async def test_what_may_be_another_film_does_not_stand_for_the_version_kept(media, db_session, days_pass, fate):
    kept = copy(media, "Films", "y" * 800, "Kept.mkv")
    copy(media, "Films", "z" * 700, "Another Movie.mkv")
    put(copy(media, "A"), kept)

    fate(kept)
    await days_pass(5)

    [entry] = (await list_trash(db_session))["items"]
    assert (entry["folder"], entry["left"], entry["replaced"]) == ("A", 0, False)


@pytest.mark.parametrize("date", [LONG_AGO, 0], ids=["copied with one date", "without a date"])
async def test_the_other_half_of_a_film_does_not_pass_for_the_half_that_is_gone(media, days_pass, date):
    """Cut in parts of one size: a film in the trash may be all that is left."""
    first, second = (copy(media, "Films", content * 800, f"Test Movie part{content}.mkv") for content in "12")
    for half in (first, second):
        os.utime(half, (date, date))
    put(copy(media, "A"), first)

    first.unlink()
    await days_pass(5)

    assert [entry["folder"] for entry in waiting(media)] == ["A"]


async def test_a_disc_kept_as_a_folder_that_was_renamed_is_not_looked_for(media, days_pass):
    disc = copy(media, "Films/Disc", "y" * 800, "00000.m2ts").parent
    put(copy(media, "A"), disc)

    disc.rename(disc.with_name("Test Movie (2020)"))
    await days_pass(5)

    assert len(waiting(media)) == 1
