"""Libraries and gestures drawn at random: no file is lost, each line tells the truth, and all of it can be undone.
What a file takes the place of, and what is deleted, waits in the trash."""
import os
import random
from collections import Counter
from pathlib import Path

import pytest

from constants.duplicate_trash import TRASH_FOLDER
from constants.file_gestures import DONE, SAME
from services.file_gestures import spread, to_take_back
from services.file_gestures._line import mark_of
from services.file_gestures._plan import plan_deletions, plan_moves
from services.file_gestures._runner import _do_step
from services.file_gestures._wanted import Wanted
from tests._gestures_bench import in_trash, tree, write
from tests._media_helpers import single_media_root

pytestmark = pytest.mark.asyncio
# Few of them, so that they meet: a name taken, exchanged, or that only differs by its capitals.
STEMS = ("a", "b", "A", "a b", "a.fr", "é")
ENDS = (".mkv", ".mkv", ".avi", ".srt", ".fr.srt", ".nfo", "-poster.jpg")
FOLDERS = ("", "X", "Y", "X/Y", "X/Z", "Y/X")
TARGETS = (*FOLDERS, "New", "New/Deep")


def _library(rnd: random.Random, media: Path) -> None:
    # In two folders only, half the time: that is where names are taken.
    folders = rnd.choice([FOLDERS, FOLDERS[:2]])
    for number in range(rnd.randint(4, 14)):
        path = media / rnd.choice(folders) / (rnd.choice(STEMS) + rnd.choice(ENDS))
        if not path.exists():
            write(path, f"{number}: {path.relative_to(media).as_posix()}")


def _asked(rnd: random.Random, media: Path, *, for_good: bool) -> list[Wanted]:
    """Some of what one folder holds: renamed there, sent together elsewhere, or each to a place of its own."""
    folder = rnd.choice([media, *(path for path in media.rglob("*") if path.is_dir())])
    kind, together = rnd.choice(["rename", "move", "away"]), rnd.choice(TARGETS)
    # Only files are put away each in its place: a folder among them could be the place of another.
    there = [path for path in sorted(folder.iterdir()) if path.name != TRASH_FOLDER and (kind != "away" or path.is_file())]
    lines = []
    for src in rnd.sample(there, min(len(there), rnd.randint(1, 6))):
        aim = {"rename": None, "move": str(media / together), "away": str(media / rnd.choice(TARGETS))}[kind]
        place = Path(aim or src.parent)
        # Often a name that is taken there, to be told so, and agree or not to lose the one that has it.
        taken = sorted(one.stem for one in place.glob(f"*{src.suffix}") if one.is_file() and one != src) if src.is_file() else []
        stem = rnd.choice(taken if taken and rnd.random() < 0.5 else STEMS)
        name = None if kind == "move" else stem + (src.suffix if src.is_file() else "")
        target = place / (name or src.name)
        is_agreed = rnd.random() < 0.6
        replaces = mark_of(target) if is_agreed and src.is_file() and target.is_file() else None
        beside = tuple(plan_moves([Wanted(str(src), aim, name)])[0][0].in_the_way()) if is_agreed else ()
        merges = src.is_dir() and rnd.random() < 0.5
        lines.append(Wanted(str(src), aim, name, mark_of(src), replaces, beside, merges=merges, for_good=for_good))
    return lines


async def _do(wanted: list[Wanted], *, delete: bool = False) -> list:
    lines, steps = plan_deletions(wanted, to_trash=True) if delete else plan_moves(wanted)
    stuck, aside = set(), set()
    for part, line in steps:
        await _do_step(part, line, stuck, aside)
    return lines


@pytest.mark.parametrize("seed", range(60))
async def test_nothing_is_lost_and_all_of_it_comes_back(monkeypatch, tmp_path, seed):
    media = single_media_root(monkeypatch, tmp_path).resolve()
    rnd = random.Random(seed)
    _library(rnd, media)
    before = tree(media)
    # A disk of Windows gives a file by other capitals than its own.
    held = {os.path.normcase(path): path.read_text(encoding="utf-8") for path in media.rglob("*") if path.is_file()}

    for_good = seed % 3 == 0

    lines = await _do(spread(_asked(rnd, media, for_good=for_good)))

    after, done = tree(media), [line for line in lines if line.result == DONE]
    replaced = Counter(held[os.path.normcase(path)] for line in done for path in [one.before for one in line.replaced])
    assert Counter(after.values()) == Counter(before.values()) - replaced
    assert Counter(content for _, content in in_trash(media)) == (Counter() if for_good else replaced)
    assert all(line.result for line in lines)
    assert not [name for name in after if "MediaKeeper" in name]
    for one in (one for line in done if not line.is_folder for one in line.files):
        assert one.after.read_text(encoding="utf-8") == held[os.path.normcase(one.before)]
    if not (for_good and replaced):
        await _do(to_take_back([(line, None) for line in lines]))
        assert (tree(media), in_trash(media)) == (before, [])


@pytest.mark.parametrize("seed", range(60))
async def test_gestures_in_a_row_are_taken_back_from_the_last(monkeypatch, tmp_path, seed):
    """Files renamed, put away in place of others, and deleted: each state is found again, one after the other."""
    media = single_media_root(monkeypatch, tmp_path).resolve()
    rnd = random.Random(seed)
    _library(rnd, media)
    everything, states, gestures = sorted(tree(media).values()), [], []
    for _ in range(4):
        states.append((tree(media), in_trash(media)))
        wanted = _asked(rnd, media, for_good=False)
        if rnd.random() < 0.4:
            gestures.append(await _do([Wanted(one.path, seen=one.seen) for one in wanted], delete=True))
        else:
            gestures.append(await _do(spread(wanted)))
        assert sorted([*tree(media).values(), *(content for _, content in in_trash(media))]) == everything

    while gestures:
        lines = await _do(to_take_back([(line, None) for line in gestures.pop()]))
        assert {line.result for line in lines} <= {DONE, SAME}
        assert (tree(media), in_trash(media)) == states.pop()
