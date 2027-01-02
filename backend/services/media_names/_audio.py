"""The language a release announces, and the mark the folder of its season bears."""
import re
from collections import Counter
from collections.abc import Sequence

from constants.media_names import (
    AUDIO_TAGS,
    SHORT_AUDIO,
    SURE_AUDIO_TAGS,
    SURE_TAGS,
)


def _words(tags: tuple[str, ...]) -> re.Pattern[str]:
    return re.compile(rf"(?<![a-z0-9])(?:{'|'.join(tags)})(?![a-z0-9])", re.IGNORECASE)


_AUDIO_RE, _SURE_AUDIO_RE = _words(AUDIO_TAGS), _words(SURE_AUDIO_TAGS)
# Where a title is over: "The.Italian.Job.2003.ITALIAN" tells its language once.
_AFTER_TITLE_RE = _words((r"(?:19|20)\d{2}", r"s\d{1,4}(?:[ ._-]?e\d{1,4})?", r"\d{1,2}x\d{2,3}", *SURE_TAGS, *SURE_AUDIO_TAGS))
# "S06E15.The.French.Mistake.1080p": a word of the title of the episode, which goes on after it.
_MORE_TITLE_RE = re.compile(rf"[ ._]+(?!(?:{'|'.join((*AUDIO_TAGS, *SURE_TAGS, *SURE_AUDIO_TAGS))})(?![a-z0-9]))[^\W\d_]{{3,}}", re.IGNORECASE)
# "(MULTI)", "[VOSTFR]": a mark made of languages alone.
_MARK_RE = re.compile(rf"(?P<open>[(\[])\s*(?:(?:{'|'.join(AUDIO_TAGS)})[ .+-]*)+(?P<close>[)\]])", re.IGNORECASE)


def audio_in(text: str) -> str:
    """The languages the name of a file or of a folder announces, nothing of what its title says."""
    over = _AFTER_TITLE_RE.search(text)
    if not over:
        return ""
    rest = text[over.start():]
    return " ".join(dict.fromkeys(
        one[0].upper() for one in _AUDIO_RE.finditer(rest)
        if one[0].isupper() or _SURE_AUDIO_RE.fullmatch(one[0]) or not _MORE_TITLE_RE.match(rest, one.end())
    ))


def common_audio(names: Sequence[str]) -> str:
    """The languages these files announce, those most of them do when they differ."""
    told = Counter(filter(None, map(audio_in, names)))
    return told.most_common(1)[0][0] if told else ""


def mark_of(name: str) -> str:
    """The mark a season folder bears for its language, as it is written there."""
    found = _MARK_RE.search(name)
    return found[0] if found else ""


def mark_with(name: str, audio: str) -> str:
    """The name of a season folder with the mark of this language in place of its own: "Season 2 (MULTI)".

    One that bears no mark is given none. Nothing is known of the language: no mark is better than a wrong one."""
    languages = audio.split()
    short = "MULTI" if "MULTI" in languages else SHORT_AUDIO.get(languages[0], languages[0]) if languages else ""
    marked = _MARK_RE.sub(lambda mark: f"{mark['open']}{short}{mark['close']}" if short else "", name)
    return " ".join(marked.split())
