"""One language bears several codes: the profile, the file and OpenSubtitles each have theirs."""
import pytest

from models.subtitle_history import SubtitleDownload
from services.opensubtitles import short_lang, suggest_subtitle_path
from services.subtitle_history import get_history
from tests._library_inventory_helpers import MediaServer, film
from tests._subtitle_arrivals_bench import Automatic


@pytest.mark.parametrize("codes, short", [
    ("fre fra fr", "fr"), ("ger deu", "de"), ("nld dut", "nl"), ("ces cze", "cs"), ("ron rum", "ro"), ("ell gre", "el"),
    ("chi zho", "zh"), ("tlh", "tlh"), ("pt-BR", "pt-BR"),
])
def test_every_code_of_a_language_gives_the_same_two_letters(codes, short):
    assert {short_lang(code) for code in codes.split()} == {short}


@pytest.mark.parametrize("language, name", [("cze", "Test Movie.cs.srt"), ("fr", "Test Movie.fr.srt"), ("pt-BR", "Test Movie.pt.srt")])
def test_a_subtitle_is_named_after_two_letters(language, name):
    assert suggest_subtitle_path("/media/Test Movie.mkv", language).endswith(name)


@pytest.mark.asyncio
@pytest.mark.parametrize("wanted, present, asked", [
    ("fre", "fra", []), ("nld", "dut", []), ("nld", "nld", []), ("ces", "cze", []), ("ron", "rum", []), ("ell", "gre", []),
    ("nld", "eng", ["nl"]), ("ell", "eng", ["el"]),
])
async def test_a_subtitle_the_file_has_is_not_looked_for(db_session, monkeypatch, wanted, present, asked):
    server = MediaServer(films=[film(1)])
    automatic = Automatic(db_session, monkeypatch, server)
    await automatic.settled(wanted)
    server.titles["films"].append(film(2))
    automatic.streams["Test Movie 2"] = [{"Type": "Subtitle", "Codec": "subrip", "Language": present}]
    await automatic.reads()

    await automatic.passes()

    assert automatic.languages == asked


@pytest.mark.asyncio
async def test_the_history_tells_the_languages_to_choose_from(db_session):
    db_session.add_all([
        SubtitleDownload(emby_item_id="12345", media_name="Test Movie", os_file_id=1, language=language, destination="/media/a.srt")
        for language in ("nl", "fr", "nl")
    ])
    await db_session.commit()
    history = await get_history(db_session, language="fr")
    assert (history["total"], history["languages"]) == (1, ["fr", "nl"])
