"""One rule says in which languages a title can be read: every page and every search of the subtitles follows it."""
import pytest

from services.opensubtitles import _parse_ffprobe_streams
from services.subtitle_audit import run_audit
from services.subtitle_auto import _missing_languages
from tests._answering_services import services, shelf  # noqa: F401 -- fixture

LANGUAGES = ["fre", "eng"]
# As Emby writes them, then as ffmpeg does.
PICTURES = ["PGSSUB", "DVDSUB", "DVBSUB", "hdmv_pgs_subtitle", "dvd_subtitle", "dvb_subtitle", "xsub"]


async def _said_to_be_missing(client, db, stream: dict) -> dict[str, list[str]]:
    """The languages each reader misses in an episode whose only subtitle is ``stream``."""
    async def asked(path: str, **params) -> dict:
        answer = await client.get(f"/api/subtitles/{path}", params={"languages": "fre,eng"} | params)
        assert answer.status_code == 200
        return answer.json()

    def missing(status: dict[str, bool]) -> list[str]:
        return [language for language, held in status.items() if not held]

    [listed] = (await asked("library"))["items"]
    grid = await asked("series-matrix/s1")
    [searched] = (await client.post("/api/subtitles/scan-missing", json={"languages": LANGUAGES})).json()["items"]
    [audited] = (await run_audit(db, languages=LANGUAGES, checks=["missing"]))["items"]
    return {
        "library": missing(listed["subtitle_status"]),
        "grid": missing(grid["seasons"]["1"]["episodes"]["1"]["status"]),
        "search": searched["missing_langs"],
        "audit": [issue.removeprefix("missing_") for issue in audited["issues"]],
        "automatic": _missing_languages([stream], {"languages": LANGUAGES}),
    }


@pytest.fixture
def episode(services):
    """A media server with one episode, that bears the subtitle given."""
    def holds(stream: dict) -> None:
        services.gives |= {"/Items/s1": {"Name": "Test Show"}, "/Items": shelf([{
            "Id": "e1", "Type": "Episode", "Name": "Story 1", "SeriesId": "s1", "ParentId": "s1",
            "ParentIndexNumber": 1, "IndexNumber": 1,
            "MediaSources": [{"Path": "/media/e1.mkv", "MediaStreams": [stream]}],
        }])}
    return holds


@pytest.mark.parametrize("codec", PICTURES)
async def test_pictures_are_no_text_for_anybody(authed_client, db_session, episode, codec):
    stream = {"Type": "Subtitle", "Codec": codec, "Language": "fre"}
    episode(stream)
    said = await _said_to_be_missing(authed_client, db_session, stream)
    assert said == dict.fromkeys(said, LANGUAGES)

    page = await authed_client.get("/api/subtitles/library", params={"languages": "fre,eng", "status": "missing"})
    assert [item["item_id"] for item in page.json()["items"]] == ["e1"]
    [track], _ = _parse_ffprobe_streams({"streams": [{"codec_type": "subtitle", "codec_name": codec.lower()}]})
    assert track["is_image_based"] is True


@pytest.mark.parametrize("stream", [
    {"Codec": "subrip", "Language": "fra"}, {"Codec": "ass", "Language": " FR "}, {"Codec": None, "Language": "fre"},
], ids=["another code", "spaces and capitals", "no codec named"])
async def test_a_text_is_read_by_everybody(authed_client, db_session, episode, stream):
    stream = {"Type": "Subtitle"} | stream
    episode(stream)
    said = await _said_to_be_missing(authed_client, db_session, stream)
    assert said == dict.fromkeys(said, ["eng"])
