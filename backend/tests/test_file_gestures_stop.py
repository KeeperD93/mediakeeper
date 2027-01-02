"""A gesture cut short by a brutal stop: what was done is told as done, and nothing stays hidden or half way."""
from pathlib import Path

import pytest

from constants.file_gestures import DONE, NOT_DONE, NOT_KNOWN, TWICE
from services.file_gestures import _work
from services.file_gestures._judge import judge
from services.file_gestures._line import Line
from services.file_gestures._order import in_order
from services.file_gestures._plan import plan_moves
from services.file_gestures._wanted import Wanted
from services.file_gestures._work import do
from tests._gestures_bench import rename, tree, write
from tests._media_helpers import single_media_root

pytestmark = pytest.mark.asyncio


class PowerCut(BaseException):
    """Nothing catches it, as nothing runs any more."""


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    return single_media_root(monkeypatch, tmp_path).resolve()


def _cut_after(monkeypatch, moves: int) -> None:
    """The power goes after that many renames: what would put things right does not run either."""
    real, left = _work._sync_move, [moves]

    def move(src, target, **kwargs):
        if left[0] == 0:
            raise PowerCut
        left[0] -= 1
        real(src, target, **kwargs)

    monkeypatch.setattr(_work, "_sync_move", move)
    monkeypatch.setattr(_work, "_bring_back", lambda _: None)
    monkeypatch.setattr(_work, "remove_empty", lambda _: None)


def _run_until_cut(wanted: list[Wanted]) -> list[Line]:
    """What the next start reads in the database: the plan alone, no line said to be over."""
    lines, steps = plan_moves(wanted)
    told = [line.to_json() for line in lines]
    try:
        for part, line in steps:
            do(part, line)
    except PowerCut:
        pass
    return [Line.from_json(rank, line, None) for rank, line in enumerate(told)]


def _settle(lines: list[Line]) -> dict[str, str]:
    for line in reversed(lines):
        line.result = judge(line)
    return {Path(line.asked).name: line.result or "" for line in lines}


@pytest.mark.parametrize("moves", range(13))
async def test_a_season_shifted_in_part(media, monkeypatch, moves):
    for n in range(2, 8):
        write(media / f"E{n}.mkv")
        write(media / f"E{n}.fr.srt")
    _cut_after(monkeypatch, moves)

    told = _settle(_run_until_cut(rename(media, *((f"E{n}.mkv", f"E{n - 1}.mkv") for n in range(2, 8)))))

    done = moves // 2
    assert list(told.values()) == [DONE] * done + [NOT_DONE] * (6 - done)
    # Each video is beside its own subtitle, whichever side of the cut it is on.
    held = tree(media)
    assert len(held) == 12
    for name, content in held.items():
        if name.endswith(".mkv"):
            assert held[name.replace(".mkv", ".fr.srt")] == content.replace(".mkv", ".fr.srt")


@pytest.mark.parametrize("moves", range(7))
async def test_an_exchange_cut_in_the_middle_hides_nothing(media, monkeypatch, moves):
    for n in (1, 2):
        write(media / f"E{n}.mkv")
        write(media / f"E{n}.fr.srt")
    _cut_after(monkeypatch, moves)

    told = _settle(_run_until_cut(rename(media, ("E1.mkv", "E2.mkv"), ("E2.mkv", "E1.mkv"))))

    held = tree(media)
    assert sorted(held.values()) == ["E1.fr.srt", "E1.mkv", "E2.fr.srt", "E2.mkv"]
    assert not any("MediaKeeper" in name for name in held), held
    assert set(told.values()) <= {DONE, NOT_DONE}


async def test_a_file_at_both_places_is_told_so(media):
    """The copy to another disk was in place, and the original not removed yet."""
    write(media / "a" / "Movie.mkv")
    [line] = _run_until_cut([Wanted(str(media / "a" / "Movie.mkv"), folder=str(media / "b"))])
    write(media / "a" / "Movie.mkv")
    assert _settle([line]) == {"Movie.mkv": TWICE}


async def test_a_disk_that_is_away_says_nothing_of_its_files(media):
    write(media / "Disk2" / "Movie.mkv")
    [line] = _run_until_cut([Wanted(str(media / "Disk2" / "Movie.mkv"), folder=str(media / "b"))])
    line.around = [0]
    assert _settle([line]) == {"Movie.mkv": NOT_KNOWN}


async def test_a_file_taken_away_meanwhile_is_not_known(media):
    write(media / "Movie.mkv")
    lines, _ = plan_moves(rename(media, ("Movie.mkv", "Film.mkv")))
    (media / "Movie.mkv").unlink()
    assert _settle(lines) == {"Movie.mkv": NOT_KNOWN}


async def test_the_steps_of_a_long_shift_are_found_at_once(media):
    """Each line waits for the one before: read again from the start each time, it would take for ever."""
    for n in range(1, 1501):
        write(media / f"E{n}.mkv", "")
    lines, steps = plan_moves(rename(media, *((f"E{n}.mkv", f"E{n + 1}.mkv") for n in range(1, 1501))))
    assert [line.rank for _, line in steps] == list(range(1499, -1, -1))
    assert len(list(in_order(lines))) == 1500
