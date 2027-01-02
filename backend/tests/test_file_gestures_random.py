"""Libraries and gestures drawn at random: no file is lost, each line tells the truth, and all of it can be undone."""
import os
import random
from collections import Counter
from pathlib import Path

import pytest

from constants.file_gestures import DONE
from services.file_gestures import spread, to_take_back
from services.file_gestures._line import mark_of
from services.file_gestures._plan import plan_moves
from services.file_gestures._runner import _do_step
from services.file_gestures._wanted import Wanted
from tests._gestures_bench import tree, write
from tests._media_helpers import single_media_root

pytestmark = pytest.mark.asyncio
# Few of them, so that they meet: a name taken, exchanged, or that only differs by its capitals.
STEMS = ("a", "b", "A", "a b", "a.fr", "é")
ENDS = (".mkv", ".mkv", ".avi", ".srt", ".fr.srt", ".nfo", "-poster.jpg")
FOLDERS = ("", "X", "Y", "X/Y", "X/Z", "Y/X")
TARGETS = (*FOLDERS, "New", "New/Deep")


def _library(rnd: random.Random, media: Path) -> None:
    for number in range(rnd.randint(2, 10)):
        path = media / rnd.choice(FOLDERS) / (rnd.choice(STEMS) + rnd.choice(ENDS))
        if not path.exists():
            write(path, f"{number}: {path.relative_to(media).as_posix()}")


def _asked(rnd: random.Random, media: Path) -> list[Wanted]:
    """Some of what one folder holds: renamed there, sent together elsewhere, or each to a place of its own."""
    folder = rnd.choice([media, *(path for path in media.rglob("*") if path.is_dir())])
    kind, together = rnd.choice(["rename", "move", "away"]), rnd.choice(TARGETS)
    # Only files are put away each in its place: a folder among them could be the place of another.
    there = [path for path in sorted(folder.iterdir()) if kind != "away" or path.is_file()]
    lines = []
    for src in rnd.sample(there, min(len(there), rnd.randint(1, 6))):
        name = None if kind == "move" else rnd.choice(STEMS) + (src.suffix if src.is_file() else "")
        aim = {"rename": None, "move": str(media / together), "away": str(media / rnd.choice(TARGETS))}[kind]
        target = Path(aim or src.parent) / (name or src.name)
        replaces = mark_of(target) if src.is_file() and target.is_file() and rnd.random() < 0.3 else None
        lines.append(Wanted(str(src), aim, name, mark_of(src), replaces, merges=src.is_dir() and rnd.random() < 0.5))
    return lines


async def _do(wanted: list[Wanted]) -> list:
    lines, steps = plan_moves(wanted)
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

    lines = await _do(spread(_asked(rnd, media)))

    after, done = tree(media), [line for line in lines if line.result == DONE]
    replaced = Counter(held[os.path.normcase(path)] for line in done for path in line.replaced)
    assert Counter(after.values()) == Counter(before.values()) - replaced
    assert all(line.result for line in lines)
    assert not [name for name in after if "MediaKeeper" in name]
    for one in (one for line in done if not line.is_folder for one in line.files):
        assert one.after.read_text(encoding="utf-8") == held[os.path.normcase(one.before)]
    if not replaced:
        await _do(to_take_back([(line, None) for line in lines]))
        assert tree(media) == before
