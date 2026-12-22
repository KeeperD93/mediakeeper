"""The tracks a file really holds, compared with those a screen showed."""
from ._lang import _normalize_lang
from .streams import _parse_ffprobe_streams

_COMPARED_TYPES = {"video", "audio", "subtitle"}


def _language(code: str) -> str:
    """One spelling per language (``fr``, ``fra``, ``fr-CA`` → ``fre``), none when unknown."""
    code = _normalize_lang((code or "").split("-")[0])
    return "" if code in {"?", "und"} else code


def _identity(track: dict) -> tuple[str, str, str]:
    return track["type"], _language(track["language"]), " ".join((track["title"] or "").split())


def find_moved_track(shown: list[dict], probe: dict) -> dict | None:
    """The first track of *shown* that *probe* does not find at its number."""
    subtitles, audio = _parse_ffprobe_streams(probe)
    held = {track["index"]: track for track in (*subtitles, *audio)}
    for track in shown:
        found = held.get(track["index"])
        if found is None or _identity(found) != _identity(track):
            return track
    return None


def lost_a_track(before: dict, after: dict, dropped: list[int]) -> bool:
    """Whether *after* misses more than the *dropped* streams of *before*."""

    def types(probe: dict, without: list[int]) -> list[str]:
        return [
            stream["codec_type"]
            for stream in probe.get("streams", [])
            if stream.get("codec_type") in _COMPARED_TYPES and stream.get("index") not in without
        ]

    return types(before, dropped) != types(after, [])
