"""Deleting an external subtitle: only in the folders given to MediaKeeper, and a link goes alone."""
import os
from pathlib import Path

import pytest
from _media_helpers import link_file, link_folder, write_file

from services import media_manager
from services.opensubtitles import delete_external_subtitle
from services.path_config import get_configured_path_roots

OUTSIDE = {"error": "path_outside_configured_zones"}


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    """The folder given to MediaKeeper: backups in it, and one library the media manager does not show."""
    media = tmp_path / "media"
    for folder in ("Films", "Shared", "Backups"):
        (media / folder).mkdir(parents=True)
    monkeypatch.setenv("MEDIAKEEPER_PATH_ROOTS", f"{media};{media / 'Backups'}")
    monkeypatch.setenv("BACKUP_PATH", str(media / "Backups"))
    _show_in_media_manager(monkeypatch, media / "Films")
    return media


def _show_in_media_manager(monkeypatch, folder: Path) -> None:
    monkeypatch.setattr(
        media_manager.categories, "_categories_cache", [{"key": "films", "label": "Films", "path": str(folder)}],
    )


@pytest.fixture(params=[False, True], ids=["real", "played"])
def link_to(request, monkeypatch):
    def make(link: Path, original: Path) -> str:
        link_file(monkeypatch, link, original, played=request.param)
        return str(link)

    return make


def test_the_original_stays(media, link_to):
    original, link = media / "Shared" / "subtitle.srt", media / "Films" / "movie.fr.srt"
    original.write_text("the only copy")

    assert delete_external_subtitle(link_to(link, original)) == {"success": True}

    assert not os.path.lexists(link)
    assert original.read_text() == "the only copy"


def test_a_link_that_leads_nowhere_can_go(media, link_to):
    link = media / "Films" / "movie.fr.srt"

    assert delete_external_subtitle(link_to(link, media / "Shared" / "gone.srt")) == {"success": True}

    assert not os.path.lexists(link)


@pytest.mark.parametrize(("original", "link", "refusal"), [
    # It leads into a media folder, which does not make it one of its files.
    ("media/Shared/subtitle.srt", "movie.fr.srt", OUTSIDE),
    ("media/Shared/subtitle.srt", "media-other/movie.fr.srt", OUTSIDE),
    ("secret.srt", "media/Films/movie.fr.srt", OUTSIDE),
    ("media/Shared/subtitle.srt", "media/Backups/movie.fr.srt", OUTSIDE),
    # What is deleted is the link: its own name counts, not that of its original.
    ("media/Shared/subtitle.srt", "media/Films/movie.mkv", {"error": "File type not allowed"}),
])
def test_what_is_no_subtitle_of_a_media_folder_stays(media, link_to, tmp_path, original, link, refusal):
    (tmp_path / original).write_text("the only copy")
    (tmp_path / link).parent.mkdir(exist_ok=True)

    assert delete_external_subtitle(link_to(tmp_path / link, tmp_path / original)) == refusal

    assert os.path.lexists(tmp_path / link)
    assert (tmp_path / original).read_text() == "the only copy"


@pytest.mark.parametrize("library", ["Films", "Shared"])
def test_a_library_out_of_the_media_manager_counts_too(media, library):
    subtitle = write_file(media / library / "movie.fr.srt", "fr")

    assert delete_external_subtitle(str(subtitle)) == {"success": True}

    assert not subtitle.exists()


@pytest.mark.parametrize(("asked", "reached"), [
    ("media/Films/../../secret.srt", "secret.srt"),
    ("media-other/movie.fr.srt", "media-other/movie.fr.srt"),
    ("media/Films/Linked/movie.fr.srt", "outside/movie.fr.srt"),
    ("media/Backups/movie.fr.srt", "media/Backups/movie.fr.srt"),
    ("media/Films/../Backups/movie.fr.srt", "media/Backups/movie.fr.srt"),
    ("media/Films/To backups/movie.fr.srt", "media/Backups/movie.fr.srt"),
], ids=["climbing", "neighbour of a like name", "linked folder", "backups", "climbing to backups", "linked backups"])
def test_the_usual_attacks_are_refused(media, tmp_path, asked, reached):
    target = write_file(tmp_path / reached, "not to delete")
    (tmp_path / "outside").mkdir(exist_ok=True)
    link_folder(media / "Films" / "Linked", tmp_path / "outside")
    link_folder(media / "Films" / "To backups", media / "Backups")

    attack = f"{tmp_path}{os.sep}{asked}"
    assert os.path.samefile(attack, target)
    assert media_manager._ensure_within_media_roots(attack, get_configured_path_roots()) is None
    assert delete_external_subtitle(attack) == OUTSIDE

    assert target.read_text() == "not to delete"


@pytest.mark.parametrize("given", ["other folder", "none"])
def test_a_folder_of_the_media_manager_alone_is_not_enough(media, monkeypatch, tmp_path, given):
    subtitle = write_file(tmp_path / "elsewhere" / "movie.fr.srt", "fr")
    _show_in_media_manager(monkeypatch, subtitle.parent)
    if given == "none":
        monkeypatch.delenv("MEDIAKEEPER_PATH_ROOTS")

    assert delete_external_subtitle(str(subtitle)) == OUTSIDE

    assert subtitle.exists()


async def test_the_answer_names_no_path_of_the_server(authed_client, media):
    subtitle, neighbour = media / "Films" / "movie.fr.srt", media / "Films" / "movie.en.srt"
    subtitle.write_text("fr")
    neighbour.write_text("en")

    first, again = [
        (await authed_client.post("/api/subtitles/delete", json={"path": str(subtitle)})).json() for _ in range(2)
    ]

    assert (first, again) == ({"success": True}, {"error": "path_not_found"})
    assert [p.name for p in (media / "Films").iterdir()] == ["movie.en.srt"]
