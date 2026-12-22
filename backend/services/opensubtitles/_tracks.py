"""The tracks a file really holds, compared with those a screen showed."""
from itertools import zip_longest

from ._lang import _normalize_lang
from .streams import _parse_ffprobe_streams

_COMPARED_TYPES = {"video", "audio", "subtitle", "attachment"}

# The codes ISO 639 gives one language, beyond those of ``_lang``: the media
# server and ffprobe do not always pick the same one.
_CODES = """alb sqi sq;arm hye hy;baq eus eu;bur mya my;geo kat ka;ice isl is;mac mkd mk;mao mri mi;may msa ms;
per fas fa;slo slk sk;tib bod bo;wel cym cy;afr af;amh am;aze az;bel be;ben bn;bos bs;bul bg;cat ca;epo eo;est et;
gle ga;glg gl;guj gu;hrv hr;kan kn;kaz kk;khm km;kur ku;lao lo;lat la;lav lv;lit lt;ltz lb;mal ml;mar mr;mlt mt;
mon mn;nep ne;nno nn;nob nb;pan pa;sin si;slv sl;som so;srp sr;swa sw;tam ta;tel te;tgl tl;urd ur;uzb uz;zul zu"""
_ONE_CODE = {code: group.split()[0] for group in _CODES.replace("\n", "").split(";") for code in group.split()}
KNOWN_CODES = frozenset(_ONE_CODE)

# The tracks of a film never end at the very same moment: the longest may be the one that leaves.
_LENGTH_SLACK_S = 5

# A title Emby drops from what it lists.
_UNLISTED_TITLE = "cc"


def one_code(code: str) -> str:
    """One spelling per language (``fr``, ``fra`` → ``fre``), none when unknown.

    A region is kept: ``fr-CA`` is not ``fre``."""
    code = _normalize_lang(code or "")
    return "" if code in {"?", "und"} else _ONE_CODE.get(code, code)


def _language(code: str) -> str:
    return one_code((code or "").split("-")[0])


def _title(text: str | None) -> str:
    return " ".join((text or "").split())


def _is_shown(track: dict, held: dict) -> bool:
    title, shown_title = _title(held["title"]), _title(track["title"])
    return (
        held["type"] == track["type"]
        and _language(held["language"]) == _language(track["language"])
        and (title == shown_title or (not shown_title and title.lower() == _UNLISTED_TITLE))
    )


def find_moved_track(shown: list[dict], probe: dict) -> dict | None:
    """The first track of *shown* that *probe* does not find at its number."""
    subtitles, audio = _parse_ffprobe_streams(probe)
    held = {track["index"]: track for track in (*subtitles, *audio)}
    for track in shown:
        found = held.get(track["index"])
        if found is None or not _is_shown(track, found):
            return track
    return None


def flags_of(stream: dict) -> set[str]:
    """The flags of a stream, as ffprobe names them and ``-disposition`` takes them."""
    return {name for name, is_set in stream.get("disposition", {}).items() if is_set}


def _content(stream: dict) -> dict:
    """What a stream copied as it is must still say of itself."""
    tags = {name.lower(): value for name, value in stream.get("tags", {}).items()}
    return {
        "type": stream["codec_type"],
        "codec": stream.get("codec_name"),
        "language": _language(tags.get("language", "")),
        "title": _title(tags.get("title")),
        "file": (tags.get("filename"), tags.get("mimetype")),
        # An MP4 always has a default track per type: that flag moves when the
        # default one leaves, and loses nothing.
        "flags": flags_of(stream) - {"default"},
    }


def _length(probe: dict) -> float:
    """In seconds, 0 when the container does not say it."""
    return float(probe.get("format", {}).get("duration") or 0)


def what_else_changed(before: dict, after: dict, dropped: list[int]) -> str | None:
    """What *after* no longer holds of *before*, besides the *dropped* streams."""

    def kept(probe: dict, without: list[int]) -> list[dict]:
        return [
            stream for stream in probe.get("streams", [])
            if stream.get("codec_type") in _COMPARED_TYPES and stream.get("index") not in without
        ]

    for old, new in zip_longest(kept(before, dropped), kept(after, [])):
        if old is None or new is None:
            return "the number of tracks"
        was, now = _content(old), _content(new)
        changed = [name for name in was if was[name] != now[name]]
        # Dolby Vision, HDR and 3D descriptions, among others.
        extras = {data.get("side_data_type") for data in old.get("side_data_list", [])}
        changed += sorted(extras - {data.get("side_data_type") for data in new.get("side_data_list", [])})
        if changed:
            return f"{', '.join(changed)} of track {old.get('index')}"
    if len(after.get("chapters", [])) < len(before.get("chapters", [])):
        return "chapters"
    if _length(before) - _length(after) > _LENGTH_SLACK_S:
        return "the end of the film"
    return None
