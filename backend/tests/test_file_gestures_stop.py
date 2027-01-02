"""A gesture cut short by a brutal stop: what was done is told as done, and nothing stays hidden or half way."""
from pathlib import Path

import pytest

from constants.file_gestures import DONE, HALF_DELETED, NOT_DONE, NOT_KNOWN, TWICE
from services.file_gestures import _work
from services.file_gestures._judge import finish_exchanges, judge
from services.file_gestures._line import Line, mark_of
from services.file_gestures._order import in_order
from services.file_gestures._plan import plan_deletions, plan_moves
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
    finish_exchanges(lines)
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


@pytest.mark.parametrize("moves", range(11))
async def test_a_round_of_three_cut_in_its_middle_is_carried_to_its_end(media, monkeypatch, moves):
    """Neither place of the one that waits may be free: a file nobody looks for would keep a name of passage."""
    for n in (1, 2, 3, 4):
        write(media / f"E{n}.mkv")
        write(media / f"E{n}.fr.srt")
    _cut_after(monkeypatch, moves)
    lines = _run_until_cut(rename(media, ("E1.mkv", "E2.mkv"), ("E2.mkv", "E3.mkv"), ("E3.mkv", "E1.mkv"), ("E4.mkv", "E5.mkv")))
    monkeypatch.undo()
    told = _settle(lines)
    held = tree(media)
    assert not [name for name in held if "MediaKeeper" in name], held
    assert set(told.values()) <= {DONE, NOT_DONE}
    for line in lines:
        place = line.files[0].after if line.result == DONE else line.files[0].before
        assert (held[place.name], held[place.with_suffix(".fr.srt").name]) == (Path(line.asked).name, f"{Path(line.asked).stem}.fr.srt")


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


@pytest.mark.parametrize("moves", range(4))
async def test_a_replacement_cut_short_ends_with_its_own_subtitle(media, monkeypatch, moves):
    for name in ("Movie.mkv", "Movie.fr.srt"):
        write(media / "films" / name, "old")
        write(media / "new" / name, "new")
    _cut_after(monkeypatch, moves)
    beside = (("Movie.fr.srt", mark_of(media / "films/Movie.fr.srt")),)
    wanted = Wanted(str(media / "new/Movie.mkv"), str(media / "films"), replaces=mark_of(media / "films/Movie.mkv"), replaces_beside=beside)
    told = _settle(_run_until_cut([wanted]))
    held = tree(media)
    assert told == {"Movie.mkv": DONE if moves else NOT_DONE}
    assert held["films/Movie.mkv"] == held["films/Movie.fr.srt"] == ("new" if moves else "old")


async def test_a_subtitle_that_cannot_join_its_video_is_told(media, monkeypatch):
    for name in ("Movie.mkv", "Movie.fr.srt"):
        write(media / "new" / name, "new")
    _cut_after(monkeypatch, 1)
    (media / "films").mkdir()
    [line] = _run_until_cut([Wanted(str(media / "new/Movie.mkv"), str(media / "films"))])
    (media / "new/Movie.mkv").rename(media / "films/Movie.mkv")
    (media / "films/Movie.fr.srt").rename(media / "new/Movie.fr.srt")
    write(media / "films/Movie.fr.srt", "another")
    assert (_settle([line]), line.left) == ({"Movie.mkv": DONE}, ["Movie.fr.srt"])


async def test_a_deletion_cut_short_says_what_the_disk_tells(media):
    for name in ("gone.mkv", "gone.fr.srt", "there.mkv", "away/a.mkv", "Folder/a.mkv", "Folder/b.mkv"):
        write(media / name)
    paths = ("gone.mkv", "there.mkv", "away/a.mkv", "Folder")
    lines, _ = plan_deletions([Wanted(str(media / path)) for path in paths])
    for path in ("gone.mkv", "away/a.mkv", "Folder/a.mkv"):
        (media / path).unlink()
    lines[2].around = [0]
    told = _settle([Line.from_json(line.rank, line.to_json(), None) for line in lines])
    # A disk that is away may come back with its file; a folder that is there may have lost some of its own.
    assert told == {"gone.mkv": DONE, "there.mkv": NOT_DONE, "a.mkv": NOT_KNOWN, "Folder": HALF_DELETED}


@pytest.mark.parametrize("moves", range(3))
async def test_a_change_of_capitals_cut_short_is_told_as_it_is(media, monkeypatch, moves):
    """Some disks find the file by both names, and take it for one that is in two places."""
    for name in ("Movie.mkv", "Movie.fr.srt"):
        write(media / name)
    _cut_after(monkeypatch, moves)
    told = _settle(_run_until_cut(rename(media, ("Movie.mkv", "movie.mkv"))))
    assert told == {"Movie.mkv": DONE if moves == 2 else NOT_DONE}
    assert tree(media).keys() == ({"movie.mkv", "movie.fr.srt"} if moves == 2 else {"Movie.mkv", "Movie.fr.srt"})


async def test_a_subtitle_copied_whose_original_stays_took_its_place_all_the_same(media, monkeypatch):
    for name in ("Movie.mkv", "Movie.fr.srt"):
        write(media / "films" / name, "old")
        write(media / "new" / name, "new")
    beside = (("Movie.fr.srt", mark_of(media / "films/Movie.fr.srt")),)
    wanted = Wanted(str(media / "new/Movie.mkv"), str(media / "films"), replaces=mark_of(media / "films/Movie.mkv"), replaces_beside=beside)
    [line] = _run_until_cut([wanted])
    write(media / "new/Movie.fr.srt", "new")
    assert _settle([line]) == {"Movie.mkv": DONE}
    assert (line.left, [one.before.name for one in line.replaced], len(line.files)) == (["Movie.fr.srt"], ["Movie.mkv", "Movie.fr.srt"], 2)


@pytest.mark.parametrize("moves", range(9))
async def test_a_chain_of_subtitles_that_replaces_one_hides_nothing_when_cut(media, monkeypatch, moves):
    """Each takes the name of the one before, and the first that of an orphan that was agreed to."""
    for name in ("Movie.fr.mkv", "Movie.fr.srt", "Movie.fr.fr.srt", "Movie.srt"):
        write(media / name)
    beside = (("Movie.srt", mark_of(media / "Movie.srt")),)
    _cut_after(monkeypatch, moves)
    told = _settle(_run_until_cut([Wanted(str(media / "Movie.fr.mkv"), name="Movie.mkv", replaces_beside=beside)]))
    held = tree(media)
    assert not [name for name in held if "MediaKeeper" in name], held
    assert set(held.values()) >= {"Movie.fr.mkv", "Movie.fr.srt", "Movie.fr.fr.srt"}
    if told == {"Movie.fr.mkv": DONE}:
        assert (held["Movie.srt"], held["Movie.fr.srt"]) == ("Movie.fr.srt", "Movie.fr.fr.srt")
