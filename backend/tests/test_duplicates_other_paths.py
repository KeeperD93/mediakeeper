"""Duplicates where the media server names the media folders otherwise than this container.

A file is only deleted when nothing else could be the one that was chosen: what matters in
every test is what is left on the disk."""
import os
import shutil
from pathlib import Path

import pytest
from _duplicates_bench import copy, link_folder, listed
from _media_helpers import needs_symlinks, single_media_root
from _other_paths_bench import (
    FILM,
    IN_4K,
    IN_HD,
    POSIX,
    Emby,
    ask,
    delete,
    left,
    shown,
    two_copies,
    two_libraries,
)

from services import duplicates, local_files


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    monkeypatch.setenv("BACKUP_PATH", str(tmp_path / "media" / "backups"))
    return single_media_root(monkeypatch, tmp_path)


@pytest.fixture
def emby(monkeypatch) -> Emby:
    return Emby(monkeypatch, POSIX)


@pytest.mark.parametrize("folders", [
    POSIX,
    {"films": "D:\\Movies", "films4k": "E:\\Movies 4K"},
    {"films": "\\\\server\\movies", "films4k": "\\\\server\\movies4k"},
    # The folder of the library has the same name on both sides, not what is above it.
    {"films": "/data/films", "films4k": "/data/films4k"},
], ids=["linux", "windows", "share", "same name"])
async def test_the_copy_chosen_goes_and_the_other_stays(authed_client, monkeypatch, media, folders):
    emby = Emby(monkeypatch, folders)
    better, other = two_copies(media, emby)

    assert await delete(authed_client, other, better) == {"success": True}

    assert left(media) == {"films4k/Test Movie (2020)/Test Movie.mkv": IN_4K}
    # The one left is the last: what a page opened before still asks for.
    assert await ask(authed_client, better, other) == {"error": "copy_not_verified"}
    assert left(media) == {"films4k/Test Movie (2020)/Test Movie.mkv": IN_4K}


async def test_the_folders_can_only_differ_below_the_first(authed_client, monkeypatch, media):
    """The media server says /media/movies, where /media/films is here."""
    emby = Emby(monkeypatch, {"films": f"{media.as_posix()}/movies", "films4k": f"{media.as_posix()}/movies4k"})
    better, other = two_copies(media, emby)

    assert await delete(authed_client, other, better) == {"success": True}

    assert left(media) == {"films4k/Test Movie (2020)/Test Movie.mkv": IN_4K}


@pytest.mark.parametrize(("gone", "moved", "result"), [
    (1, False, {"success": True}), (3, False, {"error": "file_uncertain"}), (0, True, {"error": "file_uncertain"}),
])
async def test_a_library_is_known_by_its_files_but_a_few_gone_since(authed_client, media, emby, gone, moved, result):
    better, other = two_copies(media, emby)
    if moved:
        _moved_to_another_folder(media, emby)
    for number in range(9):
        sources = []
        for quality in ("HD", "SD"):
            file = copy(media, f"films/Film {number}", f"{quality} {number}", name=f"Film {number} {quality}.mkv")
            sources.append((emby.names("films", f"Film {number}", file.name), len(file.read_text())))
            if quality == "SD" and number < gone:
                file.unlink()
        emby.has(*sources)

    assert await delete(authed_client, other, better) == result


def _another_of_the_same(media, emby):
    copy(media, "downloads/Test Movie (2020)", IN_HD)


def _another_of_the_same_deeper(media, emby):
    copy(media, "downloads/done/Old", IN_HD)


def _named_twice(media, emby):
    emby.folders["kids"] = "/data/kids"
    emby.has((emby.names("kids", *FILM), len(IN_HD)), (emby.names("films4k", "B", "b.mkv"), 5))


def _moved_to_another_folder(media, emby):
    shutil.move(media / "films" / "Test Movie (2020)", media / "films" / "Moved")


def _not_mounted_and_downloaded(media, emby):
    """Its library is not here: what bears its name is what was downloaded."""
    (media / "downloads").mkdir()
    shutil.move(media / "films" / "Test Movie (2020)", media / "downloads" / "Test Movie (2020)")
    shutil.rmtree(media / "films")


def _alone_in_its_library(media, emby):
    """Nothing else says where that library is."""
    emby.others["films"] = []


def _folders_not_told(media, emby):
    emby.locations = []


@pytest.mark.parametrize("doubt", [
    _another_of_the_same, _another_of_the_same_deeper, _named_twice, _moved_to_another_folder,
    _not_mounted_and_downloaded, _alone_in_its_library, _folders_not_told,
], ids=lambda doubt: doubt.__name__.strip("_"))
async def test_a_doubt_deletes_nothing(authed_client, media, emby, doubt):
    better, other = two_copies(media, emby)
    doubt(media, emby)
    before = left(media)

    assert await delete(authed_client, other, better) == {"error": "file_uncertain"}

    assert left(media) == before


def _another_size(media, emby):
    copy(media, "films/Test Movie (2020)", IN_HD + "0")


def _another_case(media, emby):
    folder = media / "films" / "Test Movie (2020)"
    os.rename(folder / "Test Movie.mkv", folder / "test movie.mkv")


def _in_a_recycle_bin(name):
    def move(media, emby):
        (media / name).mkdir()
        shutil.move(media / "films", media / name / "films")
    move.__name__ = f"in {name}"
    return move


def _a_disc_folder(media, emby):
    (media / "films" / "Test Movie (2020)" / "Test Movie.mkv").unlink()
    copy(media, "films/Test Movie (2020)/Test Movie.mkv", IN_HD, name="VTS_01_1.VOB")


@pytest.mark.parametrize("change", [
    _another_size, _another_case, _a_disc_folder,
    *map(_in_a_recycle_bin, ("#recycle", ".Trash-1000", "@Recycle", "$RECYCLE.BIN", "backups")),
], ids=lambda change: change.__name__.strip("_"))
async def test_what_is_not_the_file_is_never_taken_for_it(authed_client, media, emby, change):
    better, other = two_copies(media, emby)
    change(media, emby)
    before = left(media)

    assert await delete(authed_client, other, better) == {"error": "path_not_allowed"}

    assert left(media) == before


async def test_a_size_that_is_not_known_or_has_changed_deletes_nothing(authed_client, media, emby):
    better, other = two_copies(media, emby)
    before = left(media)

    for size in (0, len(IN_HD) + 1):
        assert await delete(authed_client, {**other, "size_bytes": size}, better) == {"error": "file_uncertain"}

    assert left(media) == before


async def test_an_empty_file_is_not_the_one_whose_size_is_unknown(authed_client, media, emby):
    better = two_copies(media, emby)[0]
    empty = copy(media, "films/Film", "", name="Film.mkv")
    emby.has((emby.names("films", "Film", empty.name), 0), (better["path"], better["size_bytes"]))

    result = await delete(authed_client, shown(emby, "films", "", "Film", empty.name), better)

    assert result == {"error": "file_uncertain"}
    assert empty.exists()


async def test_what_was_deleted_or_saved_already_makes_no_doubt(authed_client, media, emby):
    better, other = two_copies(media, emby)
    for folder in ("#recycle", ".snapshots", "backups"):
        copy(media, f"{folder}/films/Test Movie (2020)", IN_HD)

    assert await delete(authed_client, other, better) == {"success": True}

    assert sorted(path.split("/")[0] for path in left(media)) == ["#recycle", ".snapshots", "backups", "films4k"]


async def test_the_version_to_keep_must_be_found_too(authed_client, media, emby):
    better, other = two_copies(media, emby)
    shutil.rmtree(media / "films4k")

    assert await delete(authed_client, other, better) == {"error": "copy_not_verified"}

    assert left(media) == {"films/Test Movie (2020)/Test Movie.mkv": IN_HD}


async def test_a_media_server_that_does_not_say_where_its_libraries_are_leaves_a_doubt(authed_client, media, emby):
    better, other = two_copies(media, emby)
    del emby.locations[-1]["ItemId"]

    assert await delete(authed_client, other, better) == {"error": "file_uncertain"}
    assert len(left(media)) == 2


async def test_a_folder_that_cannot_be_read_is_a_doubt(authed_client, media, emby, monkeypatch):
    better, other = two_copies(media, emby)
    (media / "locked").mkdir()
    scandir = os.scandir

    def refuse(path):
        if Path(path).name == "locked":
            raise PermissionError(13, "no access", str(path))
        return scandir(path)

    monkeypatch.setattr(os, "scandir", refuse)

    assert await delete(authed_client, other, better) == {"error": "file_uncertain"}
    monkeypatch.undo()
    assert len(left(media)) == 2


async def test_a_search_cut_short_is_a_doubt(authed_client, media, emby, monkeypatch):
    better, other = two_copies(media, emby)
    monkeypatch.setattr("services.local_files.SEARCH_S", -1)

    assert await delete(authed_client, other, better) == {"error": "file_uncertain"}

    assert len(left(media)) == 2


async def test_nothing_is_looked_for_once_one_file_is_where_the_media_server_says(authed_client, media, emby, monkeypatch):
    """Both name their folders alike, and one library is not mounted here."""
    better, other = two_copies(media, emby)
    seen = copy(media, "series/Test Show", "seen")
    emby.has((str(seen), 4), ("/data/tv/Test Show/other.mkv", 9))
    monkeypatch.setattr("services.local_files._files_named", lambda names: pytest.fail("searched"))

    assert await delete(authed_client, other, better) == {"error": "path_not_allowed"}

    assert "VirtualFolders" not in emby.asked
    assert len(left(media)) == 3


async def test_nothing_is_looked_for_when_a_library_is_where_the_media_server_says(authed_client, media, emby):
    better, other = two_copies(media, emby)
    (media / "series").mkdir()
    emby.locations.append({"ItemId": "series", "Locations": [str(media / "series")]})

    assert await delete(authed_client, other, better) == {"error": "path_not_allowed"}
    assert len(left(media)) == 2


async def test_nothing_is_looked_for_before_the_list_is_read(authed_client, media, emby):
    """The server started again under an open page."""
    better, other = two_copies(media, emby)

    assert await ask(authed_client, other, better) == {"error": "path_not_allowed"}
    assert len(left(media)) == 2


async def test_a_disk_that_does_not_answer_says_nothing_of_the_folders(authed_client, media, emby, monkeypatch):
    better, other = two_copies(media, emby)
    assert (await authed_client.get("/api/duplicates")).status_code == 200

    async def silent(*_args, **_kwargs):
        raise TimeoutError

    with monkeypatch.context() as patch:
        patch.setattr(duplicates, "_on_disk", silent)
        await authed_client.get("/api/duplicates?force=true")

    assert await ask(authed_client, other, better) == {"error": "path_not_allowed"}
    assert len(left(media)) == 2


async def test_many_deletions_share_one_search(authed_client, media, emby, monkeypatch):
    """The files they take away are not missed from the library afterwards, once the list is read again either."""
    two_libraries(media, emby)
    pairs = []
    for number in range(12):
        name = f"Film {number}.mkv"
        for library, content in (("films", IN_HD), ("films4k", IN_4K)):
            copy(media, f"{library}/Film {number}", content + str(number), name=name)
        versions = [shown(emby, library, content + str(number), f"Film {number}", name)
                    for library, content in (("films", IN_HD), ("films4k", IN_4K))]
        emby.has(*((source["path"], source["size_bytes"]) for source in versions))
        pairs.append(versions)
    searches, search = [], local_files._files_named
    monkeypatch.setattr(local_files, "_files_named", lambda names: searches.append(1) or search(names))

    await authed_client.get("/api/duplicates")
    for other, better in pairs[:8]:
        assert await ask(authed_client, other, better) == {"success": True}
    assert len(searches) == 1
    # The media server has not noticed: it still lists them all.
    for other, better in pairs[8:]:
        await authed_client.get("/api/duplicates?force=true")
        assert await ask(authed_client, other, better) == {"success": True}

    assert {path.split("/")[0] for path in left(media)} == {"films4k"}
    assert len(left(media)) == 12


async def test_a_file_deleted_is_not_shown_again(authed_client, media, emby):
    """The media server has not noticed yet: it still names the three files."""
    better, other = two_copies(media, emby)
    third = shown(emby, "films", "third", "Test Movie (2020)", "Test Movie 3.mkv")
    copy(media, "films/Test Movie (2020)", "third", name="Test Movie 3.mkv")
    emby.titles[0]["MediaSources"].append({"Path": third["path"], "Size": 5, "RunTimeTicks": 60 * 10**7})

    assert await delete(authed_client, other, better, third) == {"success": True}
    for query in ("", "?force=true"):
        assert await listed(authed_client, query) == [[better["path"], third["path"]]]
    assert await ask(authed_client, third, better) == {"success": True}
    assert await listed(authed_client) == []


async def test_a_file_replaced_since_it_was_found_stays(authed_client, media, emby):
    better, other = two_copies(media, emby)
    third = copy(media, "films/Test Movie (2020)", "third", name="Test Movie 3.mkv")
    emby.titles[0]["MediaSources"].append({"Path": emby.names("films", "Test Movie (2020)", third.name), "Size": 5, "RunTimeTicks": 60 * 10**7})
    extra = shown(emby, "films", "third", "Test Movie (2020)", third.name)
    assert await delete(authed_client, extra, better) == {"success": True}  # Searched by now.

    copy(media, "films/Test Movie (2020)", "a better one")

    assert await ask(authed_client, other, better) == {"error": "file_uncertain"}
    assert (media / "films/Test Movie (2020)/Test Movie.mkv").read_text() == "a better one"


async def test_a_linked_folder_is_not_gone_through_twice(authed_client, media, emby):
    better, other = two_copies(media, emby)
    link_folder(media / "Noel", media / "films")

    assert await delete(authed_client, other, better) == {"success": True}

    assert [path for path in left(media) if path.startswith("films4k")] == list(left(media))


@needs_symlinks
async def test_a_link_goes_alone(authed_client, media, emby):
    better, other = two_copies(media, emby)
    original = media / "films/Test Movie (2020)/Test Movie.mkv"
    store = copy(media, "store", IN_HD, name="abcdef.mkv")
    original.unlink()
    original.symlink_to(store)

    assert await delete(authed_client, other, better) == {"success": True}

    assert not original.is_symlink()
    assert store.read_text() == IN_HD
