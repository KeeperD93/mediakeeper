"""Track removal with the real ffmpeg and ffprobe, on small films made here.

Every other test fakes both tools. This one is skipped where they are missing, except on GitHub:
``python -m pytest backend/tests/test_subtitle_real_ffmpeg.py -v -rs``.
"""
import json
import subprocess
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from _remux_fakes import serve_movie

from services import opensubtitles
from services.opensubtitles._ffmpeg import copy_without, probe_streams
from services.opensubtitles._tracks import what_else_changed
from tests._real_tools import needs_tools

pytestmark = needs_tools("ffmpeg", "ffprobe")

SRT = "1\n00:00:00,200 --> 00:00:01,500\n{}\n"
AUDIO = [("eng", "Original"), ("ger", "Kino"), ("fre", "VFF"), ("fre", "Commentary")]
SUBTITLES = [("eng", "English full"), ("fre", "French forced"), ("spa", "Spanish full")]
TRACKS = [("video", None, None), *(("audio", *t) for t in AUDIO), *(("subtitle", *t) for t in SUBTITLES)]


def _run(*command: str) -> str:
    done = subprocess.run(command, capture_output=True, text=True, timeout=120, check=False)
    assert done.returncode == 0, done.stderr
    return done.stdout


def _label_tag(movie: Path) -> str:
    """Where a track says its name: ffmpeg writes the title of an MP4 track, but never reads it back."""
    return "handler_name" if movie.suffix == ".mp4" else "title"


def _make_film(folder: Path, name: str, *, cover: bool = False) -> Path:
    """Two seconds of a test card, four audio tracks, three subtitles, no default subtitle."""
    folder.mkdir(parents=True, exist_ok=True)
    movie, is_mp4 = folder / name, name.endswith(".mp4")
    inputs = ["-f", "lavfi", "-i", "testsrc=duration=2:size=128x72:rate=10", "-f", "lavfi", "-i", "sine=duration=2"]
    maps = ["-map", "0:v", *["-map", "1:a"] * len(AUDIO)]
    labels = []
    for n, (_, title) in enumerate(SUBTITLES):
        text = folder.parent / f"{n}.srt"
        text.write_text(SRT.format(title))
        inputs += ["-i", str(text)]
        maps += ["-map", str(n + 2)]
    for kind, tracks in (("a", AUDIO), ("s", SUBTITLES)):
        for n, (language, title) in enumerate(tracks):
            for tag in (f"language={language}", f"{_label_tag(movie)}={title}"):
                labels += [f"-metadata:s:{kind}:{n}", tag]
    # The flags are all given, so that ffmpeg adds none of its own.
    flags = ["-disposition:v:0", "0", "-disposition:a:0", "default", "-disposition:s:0", "0", "-disposition:s:1", "forced"]
    codecs = ["-c:v:0", "mpeg4", "-c:a", "aac", "-c:s", "mov_text" if is_mp4 else "srt"]
    if cover:
        image = folder.parent / "cover.jpg"
        _run("ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=64x64", "-frames:v", "1", str(image))
        if is_mp4:
            inputs += ["-i", str(image)]
            maps += ["-map", str(len(SUBTITLES) + 2)]
            codecs += ["-c:v:1", "copy"]
            flags += ["-disposition:v:1", "attached_pic"]
        else:
            labels += ["-attach", str(image), "-metadata:s:t", "mimetype=image/jpeg"]
    _run("ffmpeg", "-v", "error", "-y", *inputs, *maps, *codecs, *labels, *flags, str(movie))
    return movie


def _probe(movie: Path) -> list[dict]:
    """Asked here, not through the code under test."""
    return json.loads(_run("ffprobe", "-v", "error", "-of", "json", "-show_streams", str(movie)))["streams"]


def _tracks(movie: Path) -> list[tuple]:
    """Kind, language and name of each track, in order, without the cover."""
    found = []
    for stream in _probe(movie):
        if stream["codec_type"] == "video":
            if not stream["disposition"]["attached_pic"]:
                found.append(("video", None, None))
        else:
            found.append((stream["codec_type"], stream["tags"]["language"], stream["tags"].get(_label_tag(movie))))
    return found


def _flagged(movie: Path, flag: str) -> list[tuple]:
    return [(s["codec_type"], s.get("tags", {}).get("language")) for s in _probe(movie) if s["disposition"][flag]]


@pytest.fixture
def film(monkeypatch, tmp_path):
    """Make a film and put it in a media folder the media server knows."""

    def make(name: str, **kwargs) -> Path:
        media = tmp_path / "media"
        movie = _make_film(media / "Films", name, **kwargs)
        serve_movie(monkeypatch, media, movie, [])
        return movie

    return make


async def _remove(movie: Path, *names: str, **asked: bool) -> dict:
    """What a screen does: read the tracks, then give back the chosen ones as they were listed."""
    chosen = [index for index, track in enumerate(_tracks(movie)) if track[2] in names]
    assert len(chosen) == len(names)
    listed = await opensubtitles.get_existing_subtitles(AsyncMock(), "item-1")
    streams = [
        {key: track[key] for key in ("index", "type", "language", "title")}
        for track in (*listed["audio_streams"], *listed["streams"]) if track["index"] in chosen
    ]
    return await opensubtitles.remove_streams(AsyncMock(), "item-1", streams, listed["file_size"], **asked)


def _name_a_region(movie: Path, title: str, tag: str) -> None:
    """ffmpeg cannot write a full language tag: this one takes the place of the name of a track, to the byte."""
    name = b"\x53\x6e" + bytes([0x80 | len(title)]) + title.encode()
    full = b"\x22\xb5\x9d" + bytes([0x80 | len(tag)]) + tag.encode()
    content, left = movie.read_bytes(), len(name) - len(full) - 2
    assert content.count(name) == 1
    movie.write_bytes(content.replace(name, full + b"\xec" + bytes([0x80 | left]) + bytes(left)))


def _without(*names: str) -> list[tuple]:
    return [track for track in TRACKS if track[2] not in names]


@pytest.mark.parametrize("name", ["movie.mkv", "movie.mp4"])
async def test_only_the_chosen_tracks_leave_in_their_order(film, name):
    movie = film(name)
    assert _tracks(movie) == TRACKS
    original = movie.read_bytes()

    first = await _remove(movie, "Original", "Kino", "Spanish full")

    assert first.get("error") is None
    assert _tracks(movie) == _without("Original", "Kino", "Spanish full")
    # The copy kept is the original, byte for byte, and nothing else is left.
    kept = movie.with_name(first["backup"]["file_name"])
    assert kept.read_bytes() == original
    assert sorted(p.name for p in movie.parent.iterdir()) == sorted([kept.name, movie.name])

    # A second one, from the tracks read again under their new numbers.
    second = await _remove(movie, "Commentary")

    assert second.get("error") is None
    assert _tracks(movie) == [
        ("video", None, None),
        ("audio", "fre", "VFF"),
        ("subtitle", "eng", "English full"),
        ("subtitle", "fre", "French forced"),
    ]


async def test_ffmpeg_marks_no_subtitle_as_the_default_one(film):
    """It does on its own, and players then show subtitles nobody chose."""
    movie = film("movie.mkv")
    assert _flagged(movie, "default") == [("audio", "eng")]

    assert (await _remove(movie, "Kino")).get("error") is None

    assert _flagged(movie, "default") == [("audio", "eng")]
    assert _flagged(movie, "forced") == [("subtitle", "fre")]


async def test_the_cover_of_an_mp4_stays_a_cover(film):
    movie = film("movie.mp4", cover=True)
    assert len(_flagged(movie, "attached_pic")) == 1

    assert (await _remove(movie, "Original")).get("error") is None

    assert len(_flagged(movie, "attached_pic")) == 1
    assert _tracks(movie) == _without("Original")


async def test_an_mkv_with_a_cover_is_left_as_it_was(film, tmp_path):
    movie = film("movie.mkv", cover=True)
    original = movie.read_bytes()

    assert await _remove(movie, "Original") == {"error": "remux_incomplete"}

    assert movie.read_bytes() == original
    assert [p.name for p in movie.parent.iterdir()] == [movie.name]

    # Why it is refused beforehand: once ffmpeg copied it, the cover is no longer one.
    # The day this fails, ffmpeg keeps it and the refusal can go.
    output = tmp_path / "copied.mkv"
    await copy_without(movie, [1], output, set())
    assert what_else_changed(await probe_streams(movie), await probe_streams(output), [1]) is not None


async def test_a_region_is_only_lost_once_accepted(film):
    movie = film("movie.mkv")
    _name_a_region(movie, "Commentary", "fr-FR")
    original = movie.read_bytes()

    assert await _remove(movie, "Original") == {"error": "remux_region_lost", "regions": ("fr-FR",)}
    assert movie.read_bytes() == original

    accepted = await _remove(movie, "Original", accept_region_loss=True)

    assert accepted.get("error") is None
    kept = [(kind, language, None if title == "Commentary" else title) for kind, language, title in _without("Original")]
    assert _tracks(movie) == kept
    assert movie.with_name(accepted["backup"]["file_name"]).read_bytes() == original
    assert b"fr-FR" not in movie.read_bytes()
