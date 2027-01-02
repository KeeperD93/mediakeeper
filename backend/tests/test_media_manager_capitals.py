"""A name changed by its capitals alone, on a disk that takes the two for one as on one that does not."""
import os

import pytest

from services.media_manager import apply_rename, rename
from tests._media_helpers import single_media_root, write_file

pytestmark = pytest.mark.asyncio


@pytest.fixture
def media(monkeypatch, tmp_path):
    return single_media_root(monkeypatch, tmp_path).resolve()


@pytest.mark.parametrize(("name", "wanted"), [("the film.mkv", "The Film.mkv"), ("a folder", "A Folder")])
async def test_capitals_alone_are_changed(media, name, wanted):
    write_file(media / name if "." in name else media / name / "x.mkv", "kept")

    result = await apply_rename(str(media / name), wanted)

    assert result == {"success": True, "new_path": str(media / wanted)}
    assert os.listdir(media) == [wanted]


async def test_the_name_comes_back_when_the_second_step_fails(media, monkeypatch):
    write_file(media / "the film.mkv", "kept")
    # As a disk that ignores capitals answers, whatever the one these tests run on does.
    monkeypatch.setattr("pathlib.Path.exists", lambda path: os.path.lexists(path) or path.name == "The Film.mkv")
    monkeypatch.setattr("pathlib.Path.samefile", lambda path, other: path.name.lower() == other.name.lower())
    real = rename._fast_move

    async def refuses(src, target, **kwargs):
        if target.endswith("The Film.mkv"):
            raise PermissionError
        await real(src, target, **kwargs)

    monkeypatch.setattr(rename, "_fast_move", refuses)

    assert await apply_rename(str(media / "the film.mkv"), "The Film.mkv") == {"error": "rename_failed"}
    assert os.listdir(media) == ["the film.mkv"]
