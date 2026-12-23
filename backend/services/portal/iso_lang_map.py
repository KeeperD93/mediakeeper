"""Bridge between Emby audio tags (ISO 639-2) and TMDB original_language (ISO 639-1).

Emby's ``PlaybackSession.audio_language`` carries 3-letter codes such as
``"fre"`` or ``"jpn"`` — sometimes suffixed with a region (``"fre-FR"``).
TMDB returns 2-letter codes (``"fr"``, ``"ja"``).

The mapping below covers the languages we expect to actually meet in a
self-hosted media library. A language outside of it keeps the code it came
with: :func:`audio_matches_original` then finds no match, better than to
falsely unlock the Purist trophy on an ambiguous code.
"""
from __future__ import annotations


# 2-letter (TMDB) → 3-letter (Emby) for the languages we care about.
# Source order: top library hits + any locale we ship the UI in.
ISO_639_1_TO_2: dict[str, str] = {
    "fr": "fre",
    "en": "eng",
    "ja": "jpn",
    "ko": "kor",
    "es": "spa",
    "de": "ger",
    "it": "ita",
    "ru": "rus",
    "pt": "por",
    "zh": "chi",
    "ar": "ara",
    "hi": "hin",
    "nl": "dut",
    "sv": "swe",
    "tr": "tur",
    "pl": "pol",
}

# Reverse lookup, including the alternative ISO 639-2/T forms Emby may
# emit for languages where 639-2/B and 639-2/T diverge (e.g. ``"fra"`` vs
# ``"fre"``, ``"deu"`` vs ``"ger"``). Built once at import-time.
_ISO_639_2_TO_1: dict[str, str] = {v: k for k, v in ISO_639_1_TO_2.items()}
_ISO_639_2_TO_1.update({
    "fra": "fr",
    "deu": "de",
    "zho": "zh",
    "nld": "nl",
})
# More of them, to tell a language from another. ``to_display_code`` leaves them out: an episode
# only shows its first few languages, and these would push out the ones people look for.
_MORE_LANGUAGES: dict[str, str] = {
    "da": "dan",
    "no": "nor",
    "fi": "fin",
    "is": "ice",
    "cs": "cze",
    "sk": "slo",
    "hu": "hun",
    "ro": "rum",
    "bg": "bul",
    "el": "gre",
    "uk": "ukr",
    "sr": "srp",
    "hr": "hrv",
    "sl": "slv",
    "et": "est",
    "lv": "lav",
    "lt": "lit",
    "ca": "cat",
    "eu": "baq",
    "he": "heb",
    "fa": "per",
    "ur": "urd",
    "bn": "ben",
    "ta": "tam",
    "te": "tel",
    "ml": "mal",
    "th": "tha",
    "vi": "vie",
    "id": "ind",
    "ms": "may",
    "tl": "tgl",
    "ka": "geo",
    "hy": "arm",
    # What TMDB calls Cantonese.
    "cn": "yue",
}
_LANGUAGE_NAMES: dict[str, str] = _ISO_639_2_TO_1 | {v: k for k, v in _MORE_LANGUAGES.items()} | {
    "isl": "is",
    "ces": "cs",
    "slk": "sk",
    "ron": "ro",
    "ell": "el",
    "eus": "eu",
    "fas": "fa",
    "msa": "ms",
    "kat": "ka",
    "hye": "hy",
    # The two written forms of Norwegian, for a file and for TMDB, then the official name of Tagalog.
    "nob": "no",
    "nno": "no",
    "nb": "no",
    "nn": "no",
    "fil": "tl",
}
# Undetermined, several, none, or kept for private use; "xx" is what TMDB says of a film without words.
_NO_LANGUAGE = frozenset({"", "und", "unk", "mul", "mis", "zxx", "qaa", "xx"})


def language_of(code: str | None) -> str | None:
    """One name per language, however a file or TMDB spells it: ``fre``, ``fra``, ``fr-FR``.

    ``None`` when the code names no language at all.
    """
    code = (code or "").strip().lower().replace("_", "-").split("-", 1)[0]
    return None if code in _NO_LANGUAGE else _LANGUAGE_NAMES.get(code, code)


def audio_matches_original(
    audio_lang: str | None,
    original_lang: str | None,
) -> bool:
    """True iff the Emby audio code names the TMDB original language."""
    language = language_of(audio_lang)
    return language is not None and language == language_of(original_lang)


def to_display_code(audio_lang: str | None) -> str | None:
    """Map an Emby audio language code to a 2-letter uppercase display code.

    Tolerant of region suffixes (``"fre-FR"`` → ``"FR"``) and of either
    639-2/B (``"fre"``) or 639-2/T (``"fra"``) variants. Returns ``None``
    for unknown or empty input — never raises. Used by the watchlist
    scanner to surface available audio languages on episodes.
    """
    if not audio_lang:
        return None
    code = audio_lang.strip().lower().split("-", 1)[0]
    if not code:
        return None
    if len(code) == 2 and code in ISO_639_1_TO_2:
        return code.upper()
    mapped = _ISO_639_2_TO_1.get(code)
    return mapped.upper() if mapped else None
