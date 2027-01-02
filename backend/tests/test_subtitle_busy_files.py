"""Removing tracks while the media manager or the Duplicates screen works on the file: one at a time."""
from __future__ import annotations

import asyncio

import pytest
from _remux_fakes import TRACKS, read_tracks, remux_bench

from services import media_manager
from services.duplicates import Told, delete_copy
from services.media_manager import _claims
from services.media_manager import move as move_mod
from services.opensubtitles import _remux as remux_mod

# The most a test may wait for what runs side by side: it must fail, not freeze the run.
SIDE_BY_SIDE_S = 5


@pytest.fixture
def bench(monkeypatch, tmp_path):
    bench = remux_bench(monkeypatch, tmp_path)
    media = bench.movie.parents[1]
    (media / "Elsewhere").mkdir()
    monkeypatch.setattr(
        media_manager.categories, "_categories_cache", [{"key": "media", "label": "media", "path": str(media)}],
    )
    yield bench
    assert _claims._claimed == set()


class _Held:
    """A step that waits for ``go_on`` before it runs."""

    def __init__(self, monkeypatch, module, name: str) -> None:
        self.reached, self.go_on = asyncio.Event(), asyncio.Event()
        step = getattr(module, name)

        async def held(*args, **kwargs):
            self.reached.set()
            await self.go_on.wait()
            return await step(*args, **kwargs)

        monkeypatch.setattr(module, name, held)


def _shown(path) -> dict:
    return {"path": str(path), "size_bytes": 0, "duration_s": 0, "audio": ["und"]}


async def test_no_track_leaves_a_file_being_moved(bench, monkeypatch):
    move = _Held(monkeypatch, move_mod, "_fast_move")
    folder = bench.movie.parent
    elsewhere = folder.parent / "Elsewhere"

    async with asyncio.timeout(SIDE_BY_SIDE_S):
        moving = asyncio.create_task(media_manager.move_file(str(folder), str(elsewhere)))
        await move.reached.wait()
        refused = await bench.remove(1)
        move.go_on.set()
        assert (await moving)["success"] is True

    assert refused == {"error": "file_busy"}
    assert bench.state.commands == []
    assert {p.name: read_tracks(p) for p in (elsewhere / "Films").iterdir()} == {"movie.mkv": TRACKS}


async def test_a_file_losing_a_track_is_left_alone_until_the_end(bench, monkeypatch):
    copying = _Held(monkeypatch, remux_mod, "copy_without")
    movie, folder = bench.movie, bench.movie.parent
    other = folder.parent / "Elsewhere" / "Test Movie.mkv"
    other.write_text("another version")

    async with asyncio.timeout(SIDE_BY_SIDE_S):
        removal = asyncio.create_task(bench.remove(1))
        await copying.reached.wait()
        answers = [
            await media_manager.delete_file(str(movie)),
            await media_manager.move_file(str(folder), str(other.parent)),
            await media_manager.apply_rename(str(movie), "Other Name.mkv"),
            await delete_copy(_shown(movie), [_shown(other)], Told(difference=True)),
            await delete_copy(_shown(other), [_shown(movie)], Told(difference=True)),
        ]
        copying.go_on.set()
        result = await removal

    assert answers == [{"error": "item_busy"}] * 5
    assert result["success"] is True
    assert read_tracks(movie) == [track for track in TRACKS if track != TRACKS[1]]
    assert other.read_text() == "another version"


async def test_a_removal_cut_short_leaves_the_file_free(bench, monkeypatch):
    copying = _Held(monkeypatch, remux_mod, "copy_without")

    async with asyncio.timeout(SIDE_BY_SIDE_S):
        removal = asyncio.create_task(bench.remove(1))
        await copying.reached.wait()
        removal.cancel()
        await asyncio.gather(removal, return_exceptions=True)

    bench.assert_only(TRACKS)
    assert await media_manager.delete_file(str(bench.movie)) == {"success": True}
