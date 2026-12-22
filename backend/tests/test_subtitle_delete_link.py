"""Deleting an external subtitle: a link goes alone, the file it leads to stays."""
import os
from pathlib import Path

import pytest
from _media_helpers import link_file, single_media_root

from services.opensubtitles import delete_external_subtitle

OUTSIDE = {"error": "path_outside_configured_zones"}


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    media = single_media_root(monkeypatch, tmp_path)
    for folder in ("Films", "Shared"):
        (media / folder).mkdir()
    return media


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
    ("secret.srt", "media/Films/movie.fr.srt", OUTSIDE),
    # What is deleted is the link: its own name counts, not that of its original.
    ("media/Shared/subtitle.srt", "media/Films/movie.mkv", {"error": "File type not allowed"}),
])
def test_what_is_no_subtitle_of_a_media_folder_stays(media, link_to, tmp_path, original, link, refusal):
    (tmp_path / original).write_text("the only copy")

    assert delete_external_subtitle(link_to(tmp_path / link, tmp_path / original)) == refusal

    assert os.path.lexists(tmp_path / link)
    assert (tmp_path / original).read_text() == "the only copy"


async def test_the_answer_names_no_path_of_the_server(authed_client, media):
    subtitle, neighbour = media / "Films" / "movie.fr.srt", media / "Films" / "movie.en.srt"
    subtitle.write_text("fr")
    neighbour.write_text("en")

    first, again = [
        (await authed_client.post("/api/subtitles/delete", json={"path": str(subtitle)})).json() for _ in range(2)
    ]

    assert (first, again) == ({"success": True}, {"error": "path_not_found"})
    assert [p.name for p in (media / "Films").iterdir()] == ["movie.en.srt"]
