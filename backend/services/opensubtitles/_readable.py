"""The languages a title can be read in: one rule for the library, the grid, the searches and the audit."""
from collections.abc import Iterable

from ._constants import _IMAGE_CODECS
from ._lang import _normalize_lang


def is_image_subtitle(stream: dict) -> bool:
    return (stream.get("Codec") or "").lower() in _IMAGE_CODECS


def readable_languages(streams: Iterable[dict]) -> set[str]:
    """Those of its subtitles made of text. Pictures, as a disc has, do not count: a text is still to be found."""
    return {
        _normalize_lang(language) for stream in streams
        if stream.get("Type") == "Subtitle" and not is_image_subtitle(stream)
        and (language := (stream.get("Language") or "").strip())
    }
