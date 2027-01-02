"""The subtitle files beside a video, and which of them are its own."""
import re
import unicodedata
from pathlib import Path

from constants.video_files import VIDEO_SUFFIXES

from ._constants import _SUBTITLE_FILE_EXTENSIONS, logger
from ._lang import _LANG_ALIASES
from ._tracks import KNOWN_CODES

# Every two-letter code of ISO 639-1 but "ii", the second film, then what releases write instead of one.
_LANGUAGES = _LANG_ALIASES.keys() | KNOWN_CODES | set("""
aa ab ae af ak am an ar as av ay az ba be bg bh bi bm bn bo br bs ca ce ch co cr cs cu cv cy da de dv dz ee el en eo es
et eu fa ff fi fj fo fr fy ga gd gl gn gu gv ha he hi ho hr ht hu hy hz ia id ie ig ik io is it iu ja jv ka kg ki kj
kk kl km kn ko kr ks ku kv kw ky la lb lg li ln lo lt lu lv mg mh mi mk ml mn mr ms mt my na nb nd ne ng nl nn no nr nv
ny oc oj om or os pa pi pl ps pt qu rm rn ro ru rw sa sc sd se sg si sk sl sm sn so sq sr ss st su sv sw ta te tg th ti
tk tl tn to tr ts tt tw ty ug uk ur uz ve vi vo wa wo xh yi yo za zh zu
cmn fil français francais mul truefrench und yue vf vff vfi vfq vo vost vostfr
""".split())
_FORCED = {"forced", "forcé", "forcés"}
_FLAGS = _FORCED | {"cc", "commentary", "default", "foreign", "full", "hi", "sdh", "défaut"}
_REGION_RE = re.compile(r"[a-z]{2}|419|hans|hant|latn|cyrl")
_TRACK_RE = re.compile(r"track\d{1,2}")
_NUMBER_RE = re.compile(r"\d{1,2}")
# A space alone does not open the marks: "Movie 2" and "Movie It" are other films.
_MARKS_RE = re.compile(r" ?[._\-\[(]")
_SEPARATORS_RE = re.compile(r"[\s._\-\[\]()]+")


def _marks_after(video_stem: str, subtitle_stem: str) -> list[str] | None:
    """The marks between the name of a video and the extension of a subtitle.

    ``None`` when what follows the name is anything else: another title, a year."""
    if not subtitle_stem.startswith(video_stem):
        return None
    # Some disks keep an accent apart from its letter.
    rest = unicodedata.normalize("NFC", subtitle_stem[len(video_stem):]).lower()
    if rest and not _MARKS_RE.match(rest):
        return None
    marks = [mark for mark in _SEPARATORS_RE.split(rest) if mark]
    for previous, mark in zip(["", *marks], marks, strict=False):
        known = (
            mark in _LANGUAGES
            or mark in _FLAGS
            or _TRACK_RE.fullmatch(mark)
            or (previous in _LANGUAGES and _REGION_RE.fullmatch(mark))
            # Never first: "Movie.2" is the sequel before it is a second track.
            or (previous and _NUMBER_RE.fullmatch(mark))
        )
        if not known:
            return None
    return marks


def is_subtitle_of(video_stem: str, file: Path) -> bool:
    """Whether a file is a subtitle of the video of this name, as far as the two names tell."""
    return file.suffix.lower() in _SUBTITLE_FILE_EXTENSIONS and _marks_after(video_stem, file.stem) is not None


def scan_external_subtitles(local_path: str) -> list[dict]:
    """The subtitle files that belong to a video, none of those of its neighbours."""
    video = Path(local_path)
    try:
        neighbours = list(video.parent.iterdir())
    except OSError as exc:
        logger.warning("[opensubtitles] Folder unreadable, external subtitles not listed: %s", exc)
        return []
    closer_names = [
        other.stem for other in neighbours
        if other.suffix.lower() in VIDEO_SUFFIXES and len(other.stem) > len(video.stem)
    ]
    streams = []
    for file in neighbours:
        if file.suffix.lower() not in _SUBTITLE_FILE_EXTENSIONS:
            continue
        marks = _marks_after(video.stem, file.stem)
        if marks is None or any(file.stem.startswith(name) for name in closer_names):
            continue
        streams.append({
            "index": -1,
            "type": "subtitle",
            "language": next((mark for mark in marks if mark in _LANGUAGES), "?"),
            "title": file.name,
            "codec": file.suffix.lstrip(".").upper(),
            "is_external": True,
            "is_forced": bool(_FORCED & set(marks)),
            "is_default": False,
            "is_image_based": False,
            "path": str(file),
        })
    return streams
