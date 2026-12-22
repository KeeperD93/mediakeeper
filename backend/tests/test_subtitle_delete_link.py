"""Deleting an external subtitle that is a link: the link goes, the file it leads to stays."""
import os
from pathlib import Path

import pytest

from services.opensubtitles import delete_external_subtitle


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    media = tmp_path / "media"
    for folder in ("Films", "Shared"):
        (media / folder).mkdir(parents=True)
    monkeypatch.setenv("MEDIAKEEPER_PATH_ROOTS", str(media))
    return media


def _link(link: Path, original: Path) -> None:
    try:
        link.symlink_to(original)
    except OSError as exc:
        pytest.skip(f"no right to create a link here: {exc}")


def _play_link(monkeypatch, link: Path, original: Path) -> None:
    """A link where none may be created (Windows): a file whose path resolves to the other one."""
    link.write_text("the link itself")
    resolve = Path.resolve
    monkeypatch.setattr(Path, "resolve", lambda self, strict=False: resolve(original if self == link else self, strict))


@pytest.mark.parametrize("allow_any_path", [False, True])
@pytest.mark.parametrize("make_link", ["real", "played"])
def test_the_original_stays(monkeypatch, media, make_link, allow_any_path):
    original, link = media / "Shared" / "subtitle.srt", media / "Films" / "movie.fr.srt"
    original.write_text("the only copy")
    if make_link == "real":
        _link(link, original)
    else:
        _play_link(monkeypatch, link, original)

    result = delete_external_subtitle(str(link), allow_any_path=allow_any_path)

    assert result == {"success": True, "path": str(link)}
    assert not os.path.lexists(link)
    assert original.read_text() == "the only copy"


def test_a_link_placed_outside_the_media_folders_is_refused(monkeypatch, media, tmp_path):
    """It leads into a media folder, which does not make it one of its files."""
    original, link = media / "Shared" / "subtitle.srt", tmp_path / "movie.fr.srt"
    original.write_text("the only copy")
    _play_link(monkeypatch, link, original)

    assert delete_external_subtitle(str(link)) == {"error": "path_outside_configured_zones"}
    assert link.exists() and original.exists()


def test_a_link_that_leads_out_of_the_media_folders_is_refused(monkeypatch, media, tmp_path):
    original, link = tmp_path / "secret.srt", media / "Films" / "movie.fr.srt"
    original.write_text("not a media file")
    _play_link(monkeypatch, link, original)

    assert delete_external_subtitle(str(link)) == {"error": "path_outside_configured_zones"}
    assert link.exists() and original.exists()


def test_a_plain_file_is_deleted(media):
    subtitle, neighbour = media / "Films" / "movie.fr.srt", media / "Films" / "movie.en.srt"
    subtitle.write_text("fr")
    neighbour.write_text("en")

    assert delete_external_subtitle(str(subtitle))["success"] is True
    assert [p.name for p in (media / "Films").iterdir()] == ["movie.en.srt"]
