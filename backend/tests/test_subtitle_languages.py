"""One language bears several codes: the profile, the file and OpenSubtitles each have theirs."""
import json
from unittest.mock import AsyncMock

import pytest

from models.subtitle_history import SubtitleDownload
from models.subtitle_profile import SubtitleProfile
from services import subtitle_auto
from services.opensubtitles import short_lang, suggest_subtitle_path
from services.settings import set_setting
from services.subtitle_history import get_history
from tests._subtitle_fakes import _FakeResponse


@pytest.mark.parametrize("codes, short", [
    ("fre fra fr", "fr"), ("ger deu", "de"), ("nld dut", "nl"), ("ces cze", "cs"), ("ron rum", "ro"), ("ell gre", "el"),
    ("chi zho", "zh"), ("tlh", "tlh"), ("pt-BR", "pt-BR"),
])
def test_every_code_of_a_language_gives_the_same_two_letters(codes, short):
    assert {short_lang(code) for code in codes.split()} == {short}


@pytest.mark.parametrize("language, name", [("cze", "Test Movie.cs.srt"), ("fr", "Test Movie.fr.srt"), ("pt-BR", "Test Movie.pt.srt")])
def test_a_subtitle_is_named_after_two_letters(language, name):
    assert suggest_subtitle_path("/media/Test Movie.mkv", language).endswith(name)


@pytest.fixture
def searches(monkeypatch):
    """What the automatic download asks OpenSubtitles, for one film that has subtitles in ``present``."""
    async def run(db, wanted: str, present: str) -> list[str]:
        db.add(SubtitleProfile(name="Test", is_default=True, auto_download=True, languages=json.dumps([wanted])))
        await db.commit()
        await set_setting(db, "subtitle_auto.last_check", "2026-01-01T00:00:00+00:00")
        film = {"Id": "12345", "Name": "Test Movie", "Type": "Movie", "MediaSources": [{
            "Path": "/media/Test Movie.mkv", "MediaStreams": [{"Type": "Subtitle", "Codec": "subrip", "Language": present}],
        }]}
        client = AsyncMock()
        client.get.return_value = _FakeResponse(200, {"Items": [film]})
        search = AsyncMock(return_value={"results": []})
        monkeypatch.setattr("services.emby._get_emby_config", AsyncMock(return_value=("http://emby.test", "k")))
        monkeypatch.setattr("core.http_client.get_internal_client", lambda: client)
        monkeypatch.setattr(subtitle_auto, "search_subtitles", search)
        monkeypatch.setattr(subtitle_auto, "_resolve_local_path", AsyncMock(return_value="/media/Test Movie.mkv"))
        monkeypatch.setattr(subtitle_auto, "compute_file_hash", lambda path: "")
        monkeypatch.setattr("asyncio.sleep", AsyncMock())
        await subtitle_auto.check_and_download_new(db)
        return [call.kwargs["languages"] for call in search.await_args_list]
    return run


@pytest.mark.asyncio
@pytest.mark.parametrize("wanted, present, asked", [
    ("fre", "fra", []), ("nld", "dut", []), ("nld", "nld", []), ("ces", "cze", []), ("ron", "rum", []), ("ell", "gre", []),
    ("nld", "eng", ["nl"]), ("ell", "eng", ["el"]),
])
async def test_a_subtitle_the_file_has_is_not_looked_for(db_session, searches, wanted, present, asked):
    assert await searches(db_session, wanted, present) == asked


@pytest.mark.asyncio
async def test_the_history_tells_the_languages_to_choose_from(db_session):
    db_session.add_all([
        SubtitleDownload(emby_item_id="12345", media_name="Test Movie", os_file_id=1, language=language, destination="/media/a.srt")
        for language in ("nl", "fr", "nl")
    ])
    await db_session.commit()
    history = await get_history(db_session, language="fr")
    assert (history["total"], history["languages"]) == (1, ["fr", "nl"])
