"""A source that changes or goes away during its copy takes nothing with it.

What was copied may be all that is left: it is kept where one can see it, and
nothing that landed meanwhile is erased or replaced.
"""
from __future__ import annotations

import errno
import os
import shutil
from pathlib import Path

import pytest

from services import media_manager
from services.media_manager import _scratch, _transfer
from services.media_manager._copies import is_unchanged, state_of
from tests._media_helpers import files_left, start_again, write_file
from tests._media_volumes import MOVES, during_the_copy, root, two_volumes, wrap_renames  # noqa: F401 -- fixtures

pytestmark = pytest.mark.asyncio


async def test_a_source_replaced_during_the_copy_stays(root, two_volumes, during_the_copy):
    """The old version leaves for an archive while a newer one takes its place."""
    movie = write_file(root / "Downloads" / "Test Movie.mkv", "old version")
    during_the_copy(lambda: movie.write_text("new version, only copy"))

    result = await media_manager.move_file(str(movie), str(root / "Movies"))

    assert result == {"error": "copy_set_aside"}
    assert files_left(root) == {
        "Downloads/Test Movie.mkv": "new version, only copy",
        "Movies/Test Movie (MediaKeeper).mkv": "old version",
    }


async def test_a_file_touched_since_is_not_the_same(root):
    movie = write_file(root / "Test Movie.mkv", "version 1")
    size, date, touched = state_of(movie)

    assert is_unchanged(movie, [size, date, touched])
    assert not is_unchanged(movie, [size, date, touched - 1])


@pytest.mark.skipif(os.name == "nt", reason="Windows tells the creation there, and gives it back to the same name")
async def test_a_new_version_dated_like_the_old_one_is_seen(root, two_volumes, during_the_copy):
    """Same size, date put back: a tag editor, ``touch -r``, a sync tool."""
    movie = write_file(root / "Downloads" / "Test Movie.mkv", "version 1")
    date = movie.stat().st_mtime_ns

    def newer_version():
        fresh, touched = write_file(root / "Downloads" / "fresh", "version 2"), movie.stat().st_ctime_ns
        os.utime(fresh, ns=(date, date))
        # Linux only looks at the clock a few hundred times a second: a real copy takes longer than that.
        while os.name != "nt" and fresh.stat().st_ctime_ns == touched:
            os.utime(fresh, ns=(date, date))
        movie.unlink()
        fresh.rename(movie)

    during_the_copy(newer_version)

    assert await media_manager.move_file(str(movie), str(root / "Movies")) == {"error": "copy_set_aside"}
    assert files_left(root) == {
        "Downloads/Test Movie.mkv": "version 2", "Movies/Test Movie (MediaKeeper).mkv": "version 1",
    }


async def test_two_names_of_one_file_both_go(root, two_volumes):
    """The first one gone touches the second: no reason to keep it."""
    show = root / "Downloads" / "Test Show"
    os.link(write_file(show / "E01.mkv", "episode 1"), show / "Pilot.mkv")

    assert (await media_manager.move_file(str(show), str(root / "Movies")))["success"] is True
    assert files_left(root) == {
        "Movies/Test Show/E01.mkv": "episode 1", "Movies/Test Show/Pilot.mkv": "episode 1",
    }


async def test_an_episode_dropped_into_a_folder_during_its_copy_stays(root, two_volumes, during_the_copy):
    show = root / "Downloads" / "Test Show"
    write_file(show / "E01.mkv", "episode 1")
    during_the_copy(lambda: write_file(show / "E02.mkv", "episode 2, only copy"))

    result = await media_manager.move_file(str(show), str(root / "Movies"))

    assert result == {"error": "copy_set_aside"}
    assert files_left(root) == {
        "Downloads/Test Show/E01.mkv": "episode 1",
        "Downloads/Test Show/E02.mkv": "episode 2, only copy",
        "Movies/Test Show (MediaKeeper)/E01.mkv": "episode 1",
    }


@pytest.fixture
def after_the_first_season(monkeypatch):
    """Do something once a first season is copied, the other one not read yet; then something else at each file."""
    copy = shutil.copyfile
    seen: list[str] = []

    def plan(action, then=lambda: None) -> None:
        def copy_then_act(src, dst, **options):
            copy(src, dst, **options)
            seen.append(Path(src).parent.name)
            then() if len(seen) > 1 else action("S02" if seen[0] == "S01" else "S01")

        monkeypatch.setattr(shutil, "copyfile", copy_then_act)

    return plan


async def test_an_episode_still_landing_is_left_out_of_the_kept_copy(root, two_volumes, after_the_first_season):
    show = root / "Downloads" / "Test Show"
    for season in ("S01", "S02"):
        write_file(show / season / "E01.mkv", season)
    after_the_first_season(lambda other: write_file(show / other / "E02.mkv", "half an epi"))

    result = await media_manager.move_file(str(show), str(root / "Movies"))

    assert result == {"error": "copy_set_aside"}
    assert files_left(root / "Movies") == {
        "Test Show (MediaKeeper)/S01/E01.mkv": "S01", "Test Show (MediaKeeper)/S02/E01.mkv": "S02",
    }


async def test_a_better_version_is_kept_once_its_source_is_gone(root, two_volumes, after_the_first_season):
    """Not as it was at the start, but copied whole, and all that is left of it."""
    show = root / "Downloads" / "Test Show"
    for season in ("S01", "S02"):
        write_file(show / season / "E01.mkv", "poor")
    after_the_first_season(
        lambda other: write_file(show / other / "E01.mkv", "better, whole"), then=lambda: shutil.rmtree(show),
    )

    result = await media_manager.move_file(str(show), str(root / "Movies"))

    assert result == {"error": "source_changed"}
    assert sorted(files_left(root).values()) == ["better, whole", "poor"]
    assert os.listdir(root / "Movies") == ["Test Show"]


async def test_a_film_that_grows_leaves_no_copy_behind(root, two_volumes, monkeypatch):
    """A download under way: its half is worth nothing, and the source has more of it."""
    movie = write_file(root / "Downloads" / "Test Movie.mkv", "half")
    copy = shutil.copyfile

    def growing(src, dst, **options):
        movie.write_text("half and more")
        copy(src, dst, **options)

    monkeypatch.setattr(shutil, "copyfile", growing)

    assert await media_manager.move_file(str(movie), str(root / "Movies")) == {"error": "copy_mismatch"}
    assert files_left(root) == {"Downloads/Test Movie.mkv": "half and more"}
    assert os.listdir(root / "Movies") == []


@pytest.mark.parametrize("move", MOVES)
async def test_a_film_that_leaves_during_its_copy_is_kept(root, two_volumes, during_the_copy, move):
    """A torrent client cleaning up: the copy is all that is left."""
    movie = write_file(root / "Downloads" / "Test Movie.mkv", "whole film")
    during_the_copy(movie.unlink)

    assert await move(str(movie), str(root / "Movies")) == {"error": "source_changed"}

    assert files_left(root) == {"Movies/Test Movie.mkv": "whole film"}
    assert os.listdir(root / "Movies") == ["Test Movie.mkv"]


async def test_a_kept_copy_never_takes_the_place_of_the_old_file(root, two_volumes, during_the_copy):
    """Agreed or not: with the source gone, nobody can compare the two any more."""
    movie = write_file(root / "Downloads" / "Test Movie.mkv", "new")
    write_file(root / "Movies" / "Test Movie.mkv", "old")
    write_file(root / "Movies" / "Test Movie (MediaKeeper).mkv", "kept before")
    during_the_copy(movie.unlink)

    result = await media_manager.move_file_overwrite(str(movie), str(root / "Movies"))

    assert result == {"error": "copy_set_aside"}
    assert files_left(root) == {
        "Movies/Test Movie.mkv": "old",
        "Movies/Test Movie (MediaKeeper).mkv": "kept before",
        "Movies/Test Movie (MediaKeeper 2).mkv": "new",
    }


@pytest.mark.parametrize("said", [True, False], ids=["with an error", "without a word"])
async def test_a_season_that_leaves_during_its_copy_keeps_its_whole_episodes(root, two_volumes, monkeypatch, said):
    season = root / "Downloads" / "Test.Show.S01"
    for n in (1, 2, 3):
        write_file(season / f"E0{n}.mkv", f"episode {n}")
    write_file(season / "@eaDir" / "thumb.jpg", "written again by the system")
    copy, whole = shutil.copyfile, {}

    def cleaned_up_at_the_second(src, dst, **options):
        if not whole or "@eaDir" in Path(src).parts:
            if "@eaDir" not in Path(src).parts:
                whole[f"Test.Show.S01/{Path(src).name}"] = Path(src).read_text()
            return copy(src, dst, **options)
        Path(dst).write_text("epi")
        shutil.rmtree(season)
        if said:
            raise OSError(errno.EIO, "Input/output error")

    monkeypatch.setattr(shutil, "copyfile", cleaned_up_at_the_second)
    result = await media_manager.move_file(str(season), str(root / "Movies"))

    assert result == {"error": "source_changed"}
    left = files_left(root / "Movies")
    left.pop("Test.Show.S01/@eaDir/thumb.jpg", None)
    assert left == whole  # the first one read, whichever it is
    assert os.listdir(root / "Movies") == ["Test.Show.S01"]


async def test_a_copy_that_cannot_be_kept_in_sight_is_not_erased(root, two_volumes, during_the_copy, monkeypatch):
    movie = write_file(root / "Downloads" / "Test Movie.mkv", "whole film")
    during_the_copy(movie.unlink)

    def refused(*_args, **_how):
        raise OSError(errno.EIO, "Input/output error")

    with monkeypatch.context() as broken:
        broken.setattr(_scratch, "_put_in_place", refused)
        assert await media_manager.move_file(str(movie), str(root / "Movies")) == {"error": "move_failed"}
    assert "whole film" in files_left(root).values()

    start_again()

    assert files_left(root) == {"Movies/Test Movie.mkv": "whole film"}


@pytest.mark.parametrize("longest", [255, 143])
async def test_a_long_name_leaves_room_for_the_mark(root, two_volumes, during_the_copy, monkeypatch, longest):
    monkeypatch.setattr(os, "pathconf", lambda _folder, _what: longest, raising=False)
    name = "é" * (longest // 2 - 7) + ".mkv"
    movie = write_file(root / "Downloads" / name, "new")
    write_file(root / "Movies" / name, "old")
    during_the_copy(movie.unlink)

    result = await media_manager.move_file_overwrite(str(movie), str(root / "Movies"))

    assert result == {"error": "copy_set_aside"}
    assert sorted(files_left(root).values()) == ["new", "old"]
    assert all(len(kept.encode()) <= longest for kept in os.listdir(root / "Movies"))


async def test_a_source_changed_once_its_copy_is_in_place_stays(root, two_volumes, monkeypatch):
    movie = write_file(root / "Downloads" / "Test Movie.mkv", "old version")
    flush = _transfer._flush_folder

    def flush_then_change(folder):
        flush(folder)
        movie.write_text("new version, only copy")

    monkeypatch.setattr(_transfer, "_flush_folder", flush_then_change)

    assert await media_manager.move_file(str(movie), str(root / "Movies")) == {"error": "source_kept"}
    assert files_left(root) == {
        "Downloads/Test Movie.mkv": "new version, only copy", "Movies/Test Movie.mkv": "old version",
    }


async def test_what_lands_after_the_copy_is_not_removed_with_the_source(root, two_volumes, monkeypatch):
    show = root / "Downloads" / "Test Show"
    write_file(show / "E01.mkv", "episode 1")

    def before_a_landing(rename):
        def rename_then_land(src, dst):
            done = rename(src, dst)
            if Path(dst).parent == root / "Movies":
                write_file(show / "E02.mkv", "episode 2, only copy")
            return done
        return rename_then_land

    wrap_renames(monkeypatch, before_a_landing)
    result = await media_manager.move_file(str(show), str(root / "Movies"))

    assert result == {"error": "source_kept"}
    assert files_left(root) == {
        "Downloads/Test Show/E02.mkv": "episode 2, only copy",
        "Movies/Test Show/E01.mkv": "episode 1",
    }
