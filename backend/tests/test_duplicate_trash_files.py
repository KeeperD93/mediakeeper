"""The trash of the Duplicates page, on the disk: what goes in, where it goes back, what it never touches."""
from __future__ import annotations

import errno
import json
import os
from pathlib import Path

import pytest
from _duplicates_bench import LONG_AGO, copy, link_folder, media_root
from _media_helpers import needs_symlinks
from _trash_bench import (
    TRASH,
    change_card,
    media_folders,
    put,
    put_id,
    seen,
    waiting,
)

from services import media_manager
from services.duplicate_trash import _gestures, _trash

IN_TRASH = f"{TRASH}/<id>/content"


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    return media_root(monkeypatch, tmp_path).resolve()


def give_back(media: Path, entry_id: str):
    return _gestures.give_back(media / TRASH, entry_id)


def test_a_film_goes_to_the_trash_and_comes_back_with_its_subtitles(media):
    film = copy(media, "Films/Test Movie")
    for name in ("Test Movie.fr.srt", "Test Movie.en.forced.srt", "Test Movie.nfo"):
        copy(media, "Films/Test Movie", name, name)
    before = seen(media)

    entry_id = put_id(media, film)

    assert seen(media) == {
        "Films/Test Movie/Test Movie.nfo": "Test Movie.nfo",
        f"{IN_TRASH}/Test Movie.mkv": "Films/Test Movie",
        f"{IN_TRASH}/Test Movie.fr.srt": "Test Movie.fr.srt",
        f"{IN_TRASH}/Test Movie.en.forced.srt": "Test Movie.en.forced.srt",
    }
    [entry] = waiting(media)
    assert {key: entry[key] for key in ("state", "title", "name", "folder", "size", "counted")} == {
        "state": "here", "title": "Test Movie", "name": "Test Movie.mkv", "folder": "Films/Test Movie",
        "size": len("Films/Test Movie"), "counted": 0,
    }

    done = give_back(media, entry_id)
    assert (done.title, done.name) == ("Test Movie", "Test Movie.mkv")
    assert seen(media) == before
    assert waiting(media) == []
    assert give_back(media, entry_id) == "already_done"


def test_the_media_server_is_kept_out_before_anything_goes_in(media, monkeypatch):
    put_in_place, held = _gestures._put_in_place, []

    def look(src, target, *, replace):
        held.append({name: (media / TRASH / name).read_text() for name in (".ignore", ".embyignore")})
        put_in_place(src, target, replace=replace)

    monkeypatch.setattr(_gestures, "_put_in_place", look)
    put(copy(media, "A"))
    (media / TRASH / ".embyignore").unlink()
    put(copy(media, "B"))

    assert held == [{".ignore": "", ".embyignore": "*\n"}] * 2


@pytest.mark.parametrize("names, leaves, follow", [
    (["Test Movie.mkv", "Test Movie.mp4", "Test Movie.fr.srt"], "Test Movie.mkv", []),
    (["Test Movie.mkv", "Test Movie - 4K.mkv", "Test Movie.fr.srt", "Test Movie - 4K.fr.srt"],
     "Test Movie.mkv", ["Test Movie.fr.srt"]),
    (["Test Movie.mkv", "Test Movie - 4K.mkv", "Test Movie.fr.srt", "Test Movie - 4K.fr.srt"],
     "Test Movie - 4K.mkv", ["Test Movie - 4K.fr.srt"]),
    (["Test Movie.mkv", "Test Movie-2.fr.srt", "Test Movie.2.srt"], "Test Movie.mkv", []),
    (["Test Movie.mkv", "Test Movie.idx", "Test Movie.sub"], "Test Movie.mkv", ["Test Movie.idx", "Test Movie.sub"]),
], ids=["claimed by a video that stays", "a longer name stays", "a longer name leaves", "of the sequel", "pictures"])
def test_only_its_own_subtitles_follow_a_video(media, names, leaves, follow):
    for name in names:
        copy(media, "Films", name, name)
    before = seen(media)

    entry_id = put_id(media, media / "Films" / leaves)

    assert sorted(name.rpartition("/")[2] for name in seen(media) if name.startswith(IN_TRASH)) == sorted([leaves, *follow])
    give_back(media, entry_id)
    assert seen(media) == before


def test_a_name_taken_meanwhile_is_never_replaced(media):
    film = copy(media, "Films", "the film")
    copy(media, "Films", "its subtitle", "Test Movie.fr.srt")
    entry_id = put_id(media, film)
    copy(media, "Films", "another", film.name)
    copy(media, "Films", "of the other", "Test Movie.fr.srt")

    assert give_back(media, entry_id).name == "Test Movie (MediaKeeper).mkv"

    assert seen(media) == {
        "Films/Test Movie.mkv": "another", "Films/Test Movie.fr.srt": "of the other",
        # Still its subtitle: named after it.
        "Films/Test Movie (MediaKeeper).mkv": "the film", "Films/Test Movie (MediaKeeper).fr.srt": "its subtitle",
    }


def test_a_name_taken_at_the_last_instant_is_not_replaced_either(media, monkeypatch):
    film = copy(media, "Films", "the film")
    entry_id = put_id(media, film)
    put_in_place = _gestures._put_in_place

    def taken_first(src, target, *, replace):
        if target == film:
            film.write_text("another")
        put_in_place(src, target, replace=replace)

    monkeypatch.setattr(_gestures, "_put_in_place", taken_first)

    assert give_back(media, entry_id).name == "Test Movie (MediaKeeper).mkv"
    assert seen(media) == {"Films/Test Movie.mkv": "another", "Films/Test Movie (MediaKeeper).mkv": "the film"}


def test_a_folder_that_is_gone_is_made_again(media):
    film = copy(media, "Films/Test Movie")
    entry_id = put_id(media, film)
    film.parent.rmdir()

    assert give_back(media, entry_id).name == film.name
    assert film.read_text() == "Films/Test Movie"


def test_a_disc_kept_as_a_folder_goes_and_comes_back_whole(media):
    for name in ("00000.m2ts", "00001.m2ts"):
        copy(media, "Films/Test.Movie.2020/BDMV/STREAM", name, name)
    copy(media, "Films", "of another", "Test.Movie.fr.srt")
    before = seen(media)

    entry_id = put_id(media, media / "Films" / "Test.Movie.2020")

    assert waiting(media)[0]["size"] == len("00000.m2ts") * 2
    assert "Films/Test.Movie.fr.srt" in seen(media)
    give_back(media, entry_id)
    assert seen(media) == before


@needs_symlinks
def test_a_link_goes_alone_and_still_leads_to_its_file_once_back(media):
    film = copy(media, "Films")
    link = media / "Links" / "Test Movie.mkv"
    link.parent.mkdir()
    link.symlink_to(Path("..", "Films", film.name))

    entry_id = put_id(media, link)
    assert film.read_text() == "Films" and not os.path.lexists(link)

    give_back(media, entry_id)
    assert link.is_symlink() and link.read_text() == "Films"


def test_the_highest_media_folder_of_the_settings_takes_the_file(media, monkeypatch):
    """Above the libraries of the media server, and the same one whatever the order of the settings."""
    films = media / "Films"
    for order in ([films, media], [media, films]):
        media_folders(monkeypatch, *order)
        assert put(copy(films, "A")) is None
        assert not (films / TRASH).exists()
    assert len(waiting(media)) == 2


def _another_volume(monkeypatch, folder: Path, code: int = errno.EXDEV) -> None:
    """Nothing can be renamed between ``folder`` and the rest."""
    put_in_place = _gestures._put_in_place

    def refused(src, target, *, replace):
        if (folder in src.parents) != (folder in target.parents):
            raise OSError(code, os.strerror(code))
        put_in_place(src, target, replace=replace)

    monkeypatch.setattr(_gestures, "_put_in_place", refused)


def test_the_next_media_folder_is_tried_when_the_first_is_on_another_volume(media, monkeypatch):
    films = media / "Films"
    media_folders(monkeypatch, media, films)
    film = copy(films, "A")
    _another_volume(monkeypatch, films)

    entry_id = put_id(films, film)

    assert [path.name for path in media.iterdir()] == ["Films"]
    give_back(films, entry_id)
    assert film.read_text() == "A"


@pytest.mark.parametrize("code, answer", [
    (errno.EXDEV, "trash_refused"), (errno.EACCES, "trash_refused"), (errno.ENOSPC, "trash_full"),
    (errno.EDQUOT, "trash_full"),
])
def test_a_file_no_trash_takes_keeps_its_place(media, monkeypatch, code, answer):
    film = copy(media, "Films/A")
    copy(media, "Films/A", "subtitle", "Test Movie.fr.srt")
    _another_volume(monkeypatch, media / "Films", code)

    assert put(film) == answer

    assert seen(media) == {"Films/A/Test Movie.mkv": "Films/A", "Films/A/Test Movie.fr.srt": "subtitle"}
    # Nor an empty trash to wonder about.
    assert [path.name for path in media.iterdir()] == ["Films"]


def test_a_refusal_leaves_the_trash_of_the_others_as_it_is(media, monkeypatch):
    put(copy(media, "A"))
    _another_volume(monkeypatch, media / "Films")

    assert put(copy(media, "Films")) == "trash_refused"

    assert [entry["folder"] for entry in waiting(media)] == ["A"]
    assert len(_trash.entries(media / TRASH)) == 1


def test_a_trash_that_is_a_link_is_none(media, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    link_folder(media / TRASH, outside)
    film = copy(media, "Films")

    assert _trash.trash_of(str(media)) is None
    assert put(film) == "trash_refused"
    assert film.exists() and list(outside.iterdir()) == []


def test_the_media_manager_does_not_tell_of_the_trash(media):
    copy(media, "Films", name="readme.txt")
    put(copy(media, "A"))

    assert media_manager.files._scan_dir(media)["hidden"] == 0


_BROKEN = {
    "gone": lambda card: card.unlink(),
    "empty": lambda card: card.write_text(""),
    "cut short": lambda card: card.write_bytes(card.read_bytes()[:40]),
    "a list": lambda card: card.write_text("[1, 2]"),
    "nested for ever": lambda card: card.write_text("[" * 100_000),
    "without a place": lambda card: card.write_text('{"name": "Test Movie.mkv"}'),
    "out of the media": lambda card: change_card(card, folder="../outside"),
    "a full path": lambda card: change_card(card, folder=str(card.anchor)),
    "into the trash": lambda card: change_card(card, folder=TRASH),
    "a path for a name": lambda card: change_card(card, name="../Test Movie.mkv"),
    "a hole in the name": lambda card: change_card(card, name="Test\0Movie.mkv"),
}


@pytest.mark.parametrize("broken", _BROKEN.values(), ids=_BROKEN)
def test_a_file_whose_card_says_nothing_is_still_listed_and_given_back(media, tmp_path, broken):
    """Never lost, never written out of its media folder: it comes back where it can be seen."""
    other = put_id(media, copy(media, "B"))
    entry_id = put_id(media, copy(media, "Films/A"))
    broken(media / TRASH / entry_id / "card.json")
    outside = set(tmp_path.iterdir())

    listed = {entry["id"]: entry for entry in waiting(media)}
    assert (listed[entry_id]["state"], listed[entry_id]["name"]) == ("unknown", "Test Movie.mkv")
    assert listed[entry_id]["size"] == len("Films/A")
    assert listed[other]["state"] == "here"

    assert give_back(media, entry_id).name == "Test Movie.mkv"
    assert (media / "Test Movie.mkv").read_text() == "Films/A"
    assert set(tmp_path.iterdir()) == outside


@pytest.mark.parametrize("values, expected", [
    ({"title": "Test \ud800", "size": -5, "at": "yesterday", "kept": "all", "every": 3}, ("Test ?", 0, 0, [], True)),
    ({"title": 12, "size": True, "at": None, "kept": [3, "a\0b"]}, ("Test Movie.mkv", 0, 0, [], False)),
    # One that cannot be read may be the one that had to stay.
    *(({"kept": [["Kept/Test Movie.mkv", 4, 0], broken]}, ("Test Movie", 1, ..., [], False))
      for broken in ("Kept/Test Movie.mkv", ["a\0b", 4, 0], ["Kept/Test Movie.mkv", -4, 0], ["Kept/Test Movie.mkv", 4])),
    ({"title": "x" * 600}, ("x" * 500, 1, ..., [], False)),
])
def test_what_a_card_says_badly_is_replaced(media, values, expected):
    entry_id = put_id(media, copy(media, "A"))
    change_card(media / TRASH / entry_id / "card.json", **values)

    [entry] = waiting(media)

    json.dumps(entry, ensure_ascii=False).encode()  # as the answer is written
    assert entry["state"] == "here"
    for value, wished in zip((entry[key] for key in ("title", "size", "at", "kept", "every")), expected, strict=True):
        assert wished is ... or value == wished


def test_a_content_replaced_by_a_link_leads_nowhere(media, tmp_path):
    entry_id = put_id(media, copy(media, "A"))
    outside = copy(tmp_path, "outside", "secret")
    content = media / TRASH / entry_id / "content"
    (content / "Test Movie.mkv").unlink()
    content.rmdir()
    link_folder(content, outside.parent)
    change_card(content.with_name("card.json"), at=LONG_AGO)

    rebuilt = copy(tmp_path, "outside", "of the system", "Thumbs.db")

    assert waiting(media)[0]["state"] == "missing"
    assert give_back(media, entry_id) == "not_found"
    assert not isinstance(_gestures.forget(media / TRASH, entry_id), str)

    assert (outside.read_text(), rebuilt.read_text()) == ("secret", "of the system")
    assert not (media / TRASH / entry_id).exists()


def test_a_film_on_its_way_in_is_not_told_of_as_gone(media, monkeypatch):
    """One reads the list while another fills it: to take that line off would be to delete the film."""
    put_in_place, listed = _gestures._put_in_place, []

    def look(src, target, *, replace):
        listed.append(waiting(media))
        put_in_place(src, target, replace=replace)

    monkeypatch.setattr(_gestures, "_put_in_place", look)
    entry_id = put_id(media, copy(media, "A"))

    assert listed == [[]]
    assert [(entry["id"], entry["state"]) for entry in waiting(media)] == [(entry_id, "here")]


@pytest.mark.parametrize("leads", ["out of the media", "into the trash"])
def test_a_folder_that_became_a_link_gets_nothing(media, tmp_path, leads):
    entry_id = put_id(media, copy(media, "Films"))
    aim = tmp_path / "outside" if leads == "out of the media" else media / TRASH / "elsewhere"
    aim.mkdir()
    (media / "Films").rmdir()
    link_folder(media / "Films", aim)

    assert give_back(media, entry_id) == "path_not_allowed"

    assert list(aim.iterdir()) == []
    assert waiting(media)[0]["state"] == "here"


def test_a_disk_that_refuses_leaves_the_file_in_the_trash(media, monkeypatch):
    film = copy(media, "Films")
    entry_id = put_id(media, film)

    def refused(*_args, **_kwargs):
        raise PermissionError("read only")

    with monkeypatch.context() as patch:
        patch.setattr(_gestures, "_put_in_place", refused)
        assert give_back(media, entry_id) == "restore_failed"
        assert waiting(media)[0]["state"] == "here"
        patch.setattr(_gestures, "_sync_delete", refused)
        assert _gestures.erase(media / TRASH, entry_id, by_hand=True) == "delete_failed"
        assert waiting(media)[0]["state"] == "leaving"

    done = _gestures.erase(media / TRASH, entry_id, by_hand=True)
    assert done == ("Test Movie", "Test Movie.mkv", len("Films"))
    assert _gestures.erase(media / TRASH, entry_id, by_hand=True) == "already_done"
    assert seen(media) == {}


def test_an_entry_that_could_not_go_once_emptied_does_not_hold_the_next_file(media, monkeypatch):
    """To take the place of a film, a file may turn out to have to be copied first: the film comes back, then leaves again."""
    film = copy(media, "Films/Test Movie")
    entry_id = "a" * 32
    assert _gestures.put_asked(film, [], entry_id) is None
    with monkeypatch.context() as broken:
        broken.setattr(_gestures, "drop_empty", lambda _: False)
        give_back(media, entry_id)
    assert _gestures.put_asked(film, [], entry_id) is None
    assert not film.exists()
    assert give_back(media, entry_id).name == film.name
    assert (film.exists(), waiting(media), list((media / TRASH).glob("a*"))) == (True, [], [])


def test_a_read_only_disc_can_be_erased(media):
    disc = copy(media, "Disc/BDMV", name="index.bdmv")
    disc.chmod(0o444)
    entry_id = put_id(media, media / "Disc")

    assert not isinstance(_gestures.erase(media / TRASH, entry_id, by_hand=True), str)

    assert seen(media) == {}
