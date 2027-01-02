"""The language a release announces, and the mark the folder of its season bears."""
import re

from constants.media_names import (
    AUDIO_TAGS,
    SHORT_AUDIO,
    SURE_AUDIO_TAGS,
    SURE_TAGS,
)


def _words(tags: tuple[str, ...]) -> re.Pattern[str]:
    return re.compile(rf"(?<![a-z0-9])(?:{'|'.join(tags)})(?![a-z0-9])", re.IGNORECASE)


_AUDIO_RE = _words(AUDIO_TAGS)
# Where a title is over: "The.Italian.Job.2003.ITALIAN" tells its language once.
_AFTER_TITLE_RE = _words((r"(?:19|20)\d{2}", r"s\d{1,4}(?:[ ._-]?e\d{1,4})?", r"\d{1,2}x\d{2,3}", *SURE_TAGS, *SURE_AUDIO_TAGS))
# "(MULTI)", "[VOSTFR]": a mark made of languages alone.
_MARK_RE = re.compile(rf"(?P<open>[(\[])\s*(?:(?:{'|'.join(AUDIO_TAGS)})[ .+-]*)+(?P<close>[)\]])", re.IGNORECASE)


def audio_in(text: str) -> str:
    """The languages the name of a file or of a folder announces, nothing of what its title says."""
    over = _AFTER_TITLE_RE.search(text)
    return " ".join(dict.fromkeys(one.upper() for one in _AUDIO_RE.findall(text[over.start():]))) if over else ""


def mark_with(name: str, audio: str) -> str:
    """The name of a season folder with the mark of this language in place of its own: "Season 2 (MULTI)".

    One that bears no mark is given none. Nothing is known of the language: no mark is better than a wrong one."""
    languages = audio.split()
    short = "MULTI" if "MULTI" in languages else SHORT_AUDIO.get(languages[0], languages[0]) if languages else ""
    marked = _MARK_RE.sub(lambda mark: f"{mark['open']}{short}{mark['close']}" if short else "", name)
    return " ".join(marked.split())
