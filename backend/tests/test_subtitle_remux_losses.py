"""A track removal takes nothing else with it: ffmpeg leaves things out without a word."""
from pathlib import Path

import pytest
from _remux_fakes import TRACKS, read_tracks, remux_bench

from services.opensubtitles._matroska import Loss, lost_by_ffmpeg

DOLBY_VISION = {"side_data_type": "DOVI configuration record"}


@pytest.fixture
def bench(monkeypatch, tmp_path):
    return remux_bench(monkeypatch, tmp_path)


def _cover_becomes_a_track(streams, remuxed):
    streams.append({"index": 9, "codec_type": "video", "codec_name": "mjpeg", "disposition": {"attached_pic": 1 - remuxed}})


def _font_dropped(streams, remuxed):
    if not remuxed:
        streams.append({"index": 9, "codec_type": "attachment", "tags": {"filename": "font.ttf"}})


def _tracks_swapped(streams, remuxed):
    if remuxed:
        streams[2], streams[3] = streams[3], streams[2]


@pytest.mark.parametrize("loss", [
    _cover_becomes_a_track,
    _font_dropped,
    _tracks_swapped,
    lambda streams, remuxed: streams[0].update(side_data_list=[] if remuxed else [DOLBY_VISION]),
    lambda streams, remuxed: streams[-1].update(disposition={"forced": 1 - remuxed}),
    lambda streams, remuxed: streams[-1].update(tags={"language": "fre", "title": "" if remuxed else "Full"}),
    lambda streams, remuxed: streams[-1].update(tags={"language": "und" if remuxed else "fre"}),
    lambda streams, remuxed: streams[0].update(codec_name="h264" if remuxed else "hevc"),
])
async def test_a_loss_cancels_the_removal(bench, loss):
    bench.state.also_probed = lambda answer, remuxed: loss(answer["streams"], int(remuxed))

    assert await bench.remove(1) == {"error": "remux_incomplete"}

    bench.assert_only(TRACKS)


async def test_lost_chapters_cancel_the_removal(bench):
    bench.state.also_probed = lambda answer, remuxed: answer.update(chapters=[{"id": 1}] * (2 - remuxed))

    assert await bench.remove(1) == {"error": "remux_incomplete"}

    bench.assert_only(TRACKS)


@pytest.mark.parametrize("left_s, kept_whole", [(600, True), (7194, True), (7196, False)])
async def test_a_film_cut_short_never_takes_the_place_of_the_original(bench, left_s, kept_whole):
    """ffmpeg may stop reading half way, say so in its log alone, and still answer that all went well."""
    bench.state.also_probed = lambda answer, remuxed: answer.update(format={"duration": f"{left_s if remuxed else 7200}.0"})

    result = await bench.remove(1)

    assert result.get("error") == ("remux_incomplete" if kept_whole else None)
    if kept_whole:
        bench.assert_only(TRACKS)


async def test_the_default_track_may_leave(bench):
    """An MP4 then gives that flag to the next one: nothing is lost."""

    def default_moves(answer, remuxed):
        answer["streams"][1]["disposition"] = {"default": 1}
        answer["streams"][0]["side_data_list"] = [DOLBY_VISION]

    bench.state.also_probed = default_moves

    assert (await bench.remove(1))["success"] is True
    assert read_tracks(bench.movie) == TRACKS[:1] + TRACKS[2:]


async def test_ffmpeg_is_told_what_it_would_leave_out(bench):
    bench.state.also_probed = lambda answer, remuxed: answer["streams"][0].update(
        disposition={"default": 1, "dub": 0, "original": 1},
    )

    await bench.remove(1)

    assert {"-show_chapters", "-show_format"} <= set(bench.state.commands[0])
    command = bench.state.commands[1]
    # What it cannot read stops it, instead of ending the film there.
    assert "-xerror" in command
    # Dolby Vision in an MP4, and no track marked as the default one by ffmpeg itself.
    assert command[command.index("-strict") + 1] == "unofficial"
    assert command[command.index("-disposition:0") + 1] == "default+original"


def _element(identifier: str, content: bytes) -> bytes:
    return bytes.fromhex(identifier) + (len(content) | 1 << 28).to_bytes(4) + content


def _matroska(path: Path, *languages: tuple[str | None, str | None], before: bytes = b"") -> Path:
    """The head of a Matroska file, one track per plain language and full tag."""
    entries = b"".join(
        _element("ae", b"".join(
            _element(field, text.encode()) for field, text in (("22b59c", plain), ("22b59d", tag)) if text
        ))
        for plain, tag in languages
    )
    segment = before + _element("ec", b"void") + _element("1654ae6b", entries) + _element("1f43b675", b"film")
    path.write_bytes(_element("1a45dfa3", b"matroska") + _element("18538067", segment))
    return path


@pytest.mark.parametrize("languages, dropped, regions", [
    ([("und", None), ("fre", "fr"), ("eng", "en"), (None, "en"), ("slo", "sk")], [], None),
    ([("und", None), ("fre", "fr-CA"), ("fre", "fr")], [], ("fr-CA",)),
    ([("fre", "fr-FR"), ("eng", "en-US"), ("fre", "fr-FR"), ("fre", "fr-CA")], [3], ("fr-FR", "en-US")),
    ([("und", None), ("fre", "fr-CA"), ("fre", "fr")], [1], None),  # the one that leaves
    # More than a region: nobody can accept it.
    ([("und", "und"), ("und", "cmn")], [], ()),  # said nowhere else
    ([(None, "fr")], [], ()),  # no plain language means English
    ([("fre", "fr-CA"), (None, "fr-FR")], [], ()),
])
def test_a_regional_language_is_lost_by_ffmpeg(tmp_path, languages, dropped, regions):
    """ffprobe does not show it: the file itself has to be read."""
    movie = _matroska(tmp_path / "movie.mkv", *languages)
    probe = {"streams": [{"index": i, "codec_type": "audio"} for i in range(len(languages))]}

    loss = lost_by_ffmpeg(movie, probe, dropped)
    assert (loss and loss.regions) == regions


def test_numbers_that_do_not_match_the_file_excuse_no_loss(tmp_path):
    """ffprobe left a track out: the number 1 it gives may be the third of the file."""
    movie = _matroska(tmp_path / "movie.mkv", ("und", None), ("fre", "fr-CA"), ("eng", "en"))
    probe = {"streams": [{"index": i, "codec_type": "audio"} for i in range(2)]}

    assert lost_by_ffmpeg(movie, probe, [1]) is not None


def test_a_cover_is_only_a_loss_in_a_matroska_file(tmp_path):
    probe = {"streams": [{"index": 3, "disposition": {"attached_pic": 1}}]}
    movie, other = _matroska(tmp_path / "movie.mkv", ("fre", "fr")), tmp_path / "movie.mp4"
    other.write_bytes(b"\0\0\0\x20ftypisom")

    assert lost_by_ffmpeg(movie, probe, []) == Loss("its cover")
    # A region beside it changes nothing: the cover would go too.
    regional = _matroska(tmp_path / "regional.mkv", ("fre", "fr-FR"))
    assert lost_by_ffmpeg(regional, probe, []) == Loss("its cover")
    assert lost_by_ffmpeg(other, probe, []) is None


@pytest.mark.parametrize("content", [
    b"\x1a\x45\xdf\xa3",
    _element("1a45dfa3", b"matroska") + _element("18538067", _element("1f43b675", b"film")),
    _element("1a45dfa3", b"matroska") + _element("18538067", _element("1654ae6b", b"\xae\x85\x22")),
    _element("1a45dfa3", b"matroska") + bytes(20),
])
def test_a_head_that_cannot_be_read_is_not_trusted(tmp_path, content):
    movie = tmp_path / "movie.mkv"
    movie.write_bytes(content)

    loss = lost_by_ffmpeg(movie, {}, [])
    assert "could not be read" in loss.what and not loss.regions


async def test_a_loss_known_beforehand_costs_no_copy(bench):
    _matroska(bench.movie, ("und", None), ("eng", "en"), ("fre", "fr-CA"))
    bench.read_again()
    probed = [{"index": i, "codec_type": t, "tags": {"language": "eng"}} for i, t in enumerate(("video", "audio", "audio"))]
    bench.state.also_probed = lambda answer, remuxed: answer.update(streams=probed[:2] if remuxed else probed)
    original = bench.movie.read_bytes()

    result = await bench.remove(1, size=len(original))

    assert result == {"error": "remux_region_lost", "regions": ("fr-CA",)}
    assert bench.state.binaries == ["ffprobe"]
    assert bench.movie.read_bytes() == original

    # Told so, the administrator goes on.
    accepted = await bench.remove(1, size=len(original), accept_region_loss=True)
    assert accepted.get("success"), accepted
    assert "ffmpeg" in bench.state.binaries


async def test_accepting_a_region_accepts_nothing_else(bench):
    _matroska(bench.movie, ("und", None), ("eng", "en"), (None, "fr"))
    bench.read_again()
    probed = {"streams": [{"index": i, "codec_type": t, "tags": {"language": "eng"}} for i, t in enumerate(("video", "audio", "audio"))]}
    bench.state.also_probed = lambda answer, remuxed: answer.update(probed)
    original = bench.movie.read_bytes()

    result = await bench.remove(1, size=len(original), accept_region_loss=True)

    assert result == {"error": "remux_incomplete"}
    assert bench.movie.read_bytes() == original
