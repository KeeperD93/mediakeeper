"""What a gesture will do, worked out as a whole before any file is touched.

A line is done whole or not at all: a video never leaves without its subtitles because one of their names is taken.
A place is free when nothing has it, or when what has it leaves in another line that is itself done.
"""
import os
from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from uuid import uuid4

from constants.file_gestures import (
    CONTENTS_CHANGED,
    DESTINATION_EXISTS,
    FILE_REPLACED,
    INTO_ITSELF,
    NAME_TOO_LONG,
    NOT_A_FOLDER,
    NOT_IN_TRASH,
    PATH_NOT_ALLOWED,
    PLACE_AWAY,
    SAME,
    SAME_FILE,
    SOURCE_NOT_FOUND,
    TARGET_CHANGED,
    VOLUME_AWAY,
)
from constants.video_files import VIDEO_SUFFIXES
from services.duplicate_trash import where_is
from services.media_manager._copies import folders_around
from services.media_manager._io import _is_link
from services.media_manager._paths import (
    _ensure_within_media_roots,
    _entry_within_media_roots,
    _media_roots,
    _must_stay,
    _validate_name,
)
from services.media_manager._scratch import _longest_name
from services.media_manager.naming import sanitize_filename
from services.path_config import is_in_trash

from ._beside import files_beside, told_name
from ._emptied import left_in
from ._line import Carried, Line, is_as_seen, is_disk_there, is_there, mark_of
from ._loose import find_loose
from ._order import Part, Step, in_order, same_name
from ._places import Places
from ._trash import is_away, is_empty_folder, is_home
from ._wanted import Wanted


def plan_moves(wanted: Sequence[Wanted], places: Places | None = None) -> tuple[list[Line], list[Step]]:
    """The lines, those that cannot be done with the reason why, and the steps that do the others."""
    # Read once: each look at them asks the disk.
    roots = _media_roots()
    places = places or Places({})
    lines = [_read(rank, one, roots, places) for rank, one in enumerate(wanted)]
    _refuse_twice(lines)
    _add_companions([line for line in lines if line.result is None and not line.is_folder], wanted)
    for line in lines:
        if line.result is None:
            line.result, line.blocker = _why_not(line, wanted[line.rank])
    _refuse_taken(lines, wanted)
    return lines, list(in_order([line for line in lines if line.result is None]))


def plan_deletions(wanted: Sequence[Wanted], *, to_trash: bool = False) -> tuple[list[Line], list[Step]]:
    """The same for what is to be deleted: each goes with what goes with it."""
    lines, roots = [], _media_roots()
    for rank, one in enumerate(wanted):
        line, src = Line(rank, asked=one.path), _entry_within_media_roots(one.path, roots)
        line.result = _why_not_read(src, one)
        if src is not None and line.result is None and one.left is not None and left_in(src) != sorted(one.left):
            # A video came since, or anything else that nobody was told of.
            line.result = CONTENTS_CHANGED
        if src is not None and line.result is None:
            line.is_folder = src.is_dir() and not _is_link(src)
            line.files = [Carried(src, None, mark_of(src), trashed=uuid4().hex if to_trash else None)]
            line.around = folders_around(src)
        lines.append(line)
    _refuse_twice(lines)
    good = [line for line in lines if line.result is None]
    for line, own in _companions([line for line in good if not line.is_folder]):
        # Another video only goes when it is asked for itself, were it a trailer: it stays with its own subtitles.
        extras = tuple(path.stem for path in own if path.suffix.lower() in VIDEO_SUFFIXES)
        line.left += [path.name for path in own if path.name.startswith(extras)]
        line.files += [Carried(path, None, mark_of(path)) for path in own if not path.name.startswith(extras)]
    return lines, [(Part.WHOLE, line) for line in good]


def _why_not_read(src: Path | None, one: Wanted) -> str | None:
    if src is None or _must_stay(src):
        return PATH_NOT_ALLOWED
    if not is_there(src):
        return SOURCE_NOT_FOUND
    if one.seen and not is_as_seen(src, one.seen):
        return FILE_REPLACED
    return None


def _read(rank: int, one: Wanted, roots: list[Path], places: Places) -> Line:
    """Where a line is from and where it goes, its folder made in thought when it is not there yet."""
    if one.entry_id:
        return _read_return(rank, one, one.entry_id, roots)
    line = Line(rank, asked=one.path, of_rank=one.of_rank, leaves=[Path(path) for path in one.made])
    line.give_way = [Carried(Path(old.place), None, old.was, trashed=old.entry_id, around=old.around) for old in one.gives_back]
    src = _entry_within_media_roots(one.path, roots)
    line.result = _why_not_read(src, one)
    if line.give_way and (only := _when_gone(one, src, line.result, roots)):
        line.files, line.result = [only], None
        return line
    if src is None or line.result:
        return line
    line.is_folder = src.is_dir() and not _is_link(src)
    if one.is_husk:
        line.is_husk, line.files = True, [Carried(src, None, None)]
        return line
    folder = src.parent if one.folder is None else _folder(line, one, roots, places)
    if folder is None:
        return line
    name = src.name if one.name is None else _name(line, one, src.name)
    if name is None:
        return line
    target = _entry_within_media_roots(str(folder / name), roots)
    if target is None or is_in_trash(target):
        line.result = PATH_NOT_ALLOWED
        return line
    # Windows gives the name of what is there already, in its own capitals.
    target = target.with_name(name)
    line.files = [Carried(src, target, mark_of(src))]
    line.around = folders_around(src)
    if str(target) == str(src):
        line.result = SAME
    elif line.is_folder and src in target.parents:
        line.result = INTO_ITSELF
    return line


def _read_return(rank: int, one: Wanted, entry_id: str, roots: list[Path]) -> Line:
    """What comes back from the trash, to the very place it had."""
    line, place = Line(rank, asked=one.path, of_rank=one.of_rank, returns=True), _entry_within_media_roots(one.path, roots)
    line.around = list(one.around)
    if place is None:
        line.result = PATH_NOT_ALLOWED
    elif entry := where_is(place, entry_id, roots):
        line.files = [Carried(entry, place, None, trashed=entry_id)]
    elif is_home(there := Carried(place, place, one.seen)):
        # Put back from the other page since, or it never left.
        line.files, line.result = [there], SAME
    elif is_away(place, one.around):
        line.result = VOLUME_AWAY
    else:
        line.result = NOT_IN_TRASH
    return line


def _when_gone(one: Wanted, src: Path | None, result: str | None, roots: list[Path]) -> Carried | None:
    """What stands for a file to take back when those it had replaced are all that is left to do: it is home already,
    stopped half way, or it was deleted or put elsewhere since, and its place is free all the same."""
    if src is None or result not in {SOURCE_NOT_FOUND, FILE_REPLACED}:
        return None
    if home := _back_already(one, roots):
        return Carried(home, home, mark_of(home))
    # What is there instead may be the very one it had replaced, back already.
    is_old = any(Path(old.place) == src and old.was and old.was.fits(mark_of(src)) for old in one.gives_back)
    return Carried(src, src, None) if result == SOURCE_NOT_FOUND or is_old else None


def _back_already(one: Wanted, roots: list[Path]) -> Path | None:
    """Where a file that is taken back was, when it is there."""
    place = _entry_within_media_roots(str(Path(one.folder or "", one.name or "")), roots)
    return place if place and one.seen and one.seen.fits(mark_of(place)) else None


def _folder(line: Line, one: Wanted, roots: list[Path], places: Places) -> Path | None:
    """The folder it goes to. Those that are missing are noted: they are made when the line is done."""
    folder = _ensure_within_media_roots(one.folder or "", roots)
    if folder is None:
        line.result = PATH_NOT_ALLOWED
        return None
    missing = []
    above = folder
    while not is_there(above):
        missing.append(above)
        above = above.parent
    if not above.is_dir():
        line.result = NOT_A_FOLDER
    elif one.around and not is_disk_there(folder, one.around):
        line.result = VOLUME_AWAY
    elif not one.around and places.is_away(folder):
        line.result = PLACE_AWAY
    elif missing and not one.is_exact:
        line.result = next(filter(None, (_validate_name(path.name) for path in missing)), None)
    line.made = missing[::-1]
    line.place = places.mark_of(folder)
    return None if line.result else folder


def _name(line: Line, one: Wanted, own: str) -> str | None:
    """The name asked for, without the signs a disk may refuse, unless it is a name that is already on one: its own,
    or that of the file it replaces."""
    name = one.name or ""
    line.result = _validate_name(name)
    if line.result is None and not (one.is_exact or one.replaces or name == own):
        name = sanitize_filename(name, kept=own)
        # Of signs that are not allowed alone, nothing is left.
        line.result = _validate_name(name)
    return None if line.result else name


def _refuse_twice(lines: list[Line]) -> None:
    """A file asked for twice is done once. Linux keeps apart two names that only differ by their capitals."""
    seen: dict[str, Path] = {}
    for line in lines:
        if line.result is None:
            path = line.files[0].before
            other = seen.setdefault(same_name(path), path)
            if other is not path and (str(other) == str(path) or _is_one_file(other, path)):
                line.result = SAME


def _companions(lines: Sequence[Line]) -> Iterator[tuple[Line, list[Path]]]:
    """What goes with the video of each line. What several versions have in common goes with the last of them."""
    beside = files_beside({line.files[0].before for line in lines})
    leaving = {line.files[0].before: line.files[0].after for line in lines}
    given: set[Path] = set()
    for line in lines:
        own, shared, left = beside[line.files[0].before]
        # One that has a line of its own goes where that line says.
        own = [file for file in own if file not in leaving]
        shared = [(file, versions) for file, versions in shared if file not in leaving]
        common = []
        for file, versions in shared:
            # All of them leave, and go by one name.
            aims = {(after.parent, after.stem) if (after := leaving[one]) else None for one in versions & leaving.keys()}
            if versions <= leaving.keys() and len(aims) == 1:
                if file not in given:
                    common.append(file)
                    given.add(file)
            else:
                left.append(file)
        line.left = [told_name(path) for path in left]
        yield line, own + common


def _add_companions(lines: list[Line], wanted: Sequence[Wanted]) -> None:
    for line in lines:
        main = line.files[0]
        # Those that went with it, and no other, as long as they are still what they were.
        for path, name, mark in wanted[line.rank].files:
            found = mark_of(Path(path))
            if found and (mark is None or mark.fits(found)):
                # Its name holds the folder it was in, when it was not beside the video.
                line.files.append(Carried(Path(path), main.after and main.after.parent / name, mark))
            elif found:
                # Written again since, by a media server: nobody asked to lose that.
                line.left.append(Path(path).name)
    asked = [line for line in lines if not wanted[line.rank].is_exact]
    going = [(line, [(path, path.name[len(line.files[0].before.stem):]) for path in own]) for line, own in _companions(asked)]
    loose = find_loose({line.files[0].before for line in asked}, {line.files[0].before for line in lines} | {path for _, own in going for path, _ in own})
    for line, own in going:
        main = line.files[0]
        if main.after is None:
            continue
        if around := loose.get(main.before):
            # In a folder of their own, they stay there as long as their video stays where it is.
            stays = main.after.parent == main.before.parent
            longest = _longest_name(next(folder for folder in main.after.parents if is_there(folder)))
            own += [
                (path, end) for path, end in around if not (stays and path.parent != main.before.parent)
                # One that would be too long stays: its video is not kept from going for it.
                and len(os.fsencode(main.after.stem + end)) <= longest
            ]
        line.files += [Carried(path, main.after.with_name(main.after.stem + end), mark_of(path)) for path, end in own]
        line.left = [name for name in line.left if name not in {told_name(path) for path, _ in own}]


def _why_not(line: Line, one: Wanted) -> tuple[str | None, str | None]:
    """What the disk refuses on its own, whatever the other lines do."""
    main = line.files[0]
    if main.after is None:
        return None, None
    longest = _longest_name(next(folder for folder in main.after.parents if is_there(folder)))
    for carried in line.files:
        if carried.after and len(os.fsencode(carried.after.name)) > longest:
            return NAME_TOO_LONG, carried.after.name
    is_taken = is_there(main.after) and not _is_its_own(main.after, main.before)
    if is_taken and not line.is_folder and _is_one_file(main.before, main.after):
        return SAME_FILE, main.after.name
    return _take_agreed(line, one, is_taken=is_taken)


def _take_agreed(line: Line, one: Wanted, *, is_taken: bool) -> tuple[str | None, str | None]:
    """Note the files it may take the place of: those that were shown, as long as they are still the same."""
    main = line.files[0]
    agreed = dict(one.replaces_beside)
    if one.replaces and is_taken and main.after:
        if line.is_folder or main.after.is_dir():
            return DESTINATION_EXISTS, main.after.name
        agreed[main.after.name] = one.replaces
    for carried in list(line.files):
        # The other files of the one replaced stay: only the names that are needed are taken.
        place = carried.after
        if carried is not main and place and place.is_dir():
            # A folder is never replaced, and nobody could tell what to do with it.
            line.leave(carried, carried.before)
            continue
        seen = agreed.get(place.name) if place else None
        if place and seen and is_there(place):
            if not is_as_seen(place, seen):
                return TARGET_CHANGED, place.name
            entry_id = None if one.for_good else uuid4().hex
            line.replaced.append(Carried(place, None, mark_of(place), trashed=entry_id, around=tuple(folders_around(place))))
    return None, None


def _is_its_own(place: Path, path: Path) -> bool:
    """Whether what has a name is this very file, that would only change its capitals: some disks keep both apart."""
    return same_name(place) == same_name(path) and (str(place) == str(path) or _is_one_file(place, path))


def _is_one_file(one: Path, other: Path) -> bool:
    """Whether two names lead to one file, as a download kept beside its copy by a hard link: to put one in place of
    the other does nothing, or loses both."""
    try:
        return one.samefile(other)
    except OSError:
        return False


def _by_name(lines: Sequence[Line]) -> dict[str, list[Path]]:
    found = defaultdict(list)
    for line in lines:
        for one in line.files:
            found[same_name(one.before)].append(one.before)
    return found


def _leaves(place: Path, leaving: Mapping[str, Sequence[Path]]) -> bool:
    """Whether what has this name is one of these files. Some disks keep two apart by their capitals alone."""
    return any(str(one) == str(place) or _is_one_file(one, place) for one in leaving.get(same_name(place), ()))


def _refuse_taken(lines: list[Line], wanted: Sequence[Wanted]) -> None:
    """Refuse the lines whose place is taken for good, then those that waited for the place of one of these."""
    moving = [line for line in lines if line.result is None]
    sources = _by_name(moving)
    for line in moving:
        # One that has a line of its own is never replaced: that line frees its name, or this one is refused.
        line.replaced = [one for one in line.replaced if not _leaves(one.before, sources)]
    while True:
        kept = [line for line in lines if line.result is None]
        leaving = _by_name(kept)
        taken: dict[str, int] = {}
        refused = []
        for line in kept:
            given = {same_name(one.before) for one in line.replaced}
            for place in (one.after for one in line.files if one.after):
                spot = same_name(place)
                is_taken = is_there(place) and not _leaves(place, leaving) and spot not in given
                if is_taken and line.returns:
                    is_taken = not is_empty_folder(place)
                # Put back, two files were side by side already, were it by their capitals alone.
                claimed = str(place) if wanted[line.rank].is_exact else spot
                if is_taken or taken.setdefault(claimed, line.rank) != line.rank:
                    line.result, line.blocker = DESTINATION_EXISTS, place.name
                    refused.append(line)
                    break
        if not refused:
            return
