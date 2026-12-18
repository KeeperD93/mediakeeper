"""Adult-content filtering for TMDB-sourced portal catalog responses.

The viewer's ``UserProfile.hide_adult`` preference must drop pornographic
TMDB items across every catalog surface (search, lists, categories,
recommendations, person filmography, collection). TMDB's own signals are
not enough on their own, so several nets are combined:

1. the ``adult`` boolean — reliable for live-action porn, rarely set on
   animated adult content;
2. pornographic keyword IDs — only attached to titles someone tagged;
3. explicit wording in the title or overview, and the absence of any
   genre, which together catch the untagged leftovers.

Emby-sourced rows (recently added, Top 20) carry no adult metadata and
are filtered elsewhere.
"""
import re
from collections.abc import Iterable


# TMDB keyword IDs for unambiguous pornographic content. Fed to the
# /discover `without_keywords` filter and the request guard. Borderline-but-
# legit markers are deliberately EXCLUDED to avoid hiding mainstream titles:
# erotic (256466 — erotic thrillers), ecchi (195669 — fan-service anime),
# adult animation (161919 — South Park/Rick & Morty), adult humor, sex, nudity.
ADULT_KEYWORD_IDS = (
    198385,   # hentai
    155477,   # softcore
    325693,   # erotica
    445,      # pornography
    5593,     # pornographic video
    272027,   # pornographic animation
    356759,   # porn
    284535,   # adult video
)
ADULT_KEYWORDS_CSV = ",".join(str(k) for k in ADULT_KEYWORD_IDS)
_ADULT_KEYWORD_SET = frozenset(ADULT_KEYWORD_IDS)

# Explicit wording, matched on the title and the overview, in the languages
# TMDB actually serves to our viewers. Deliberately narrow: a word earns its
# place only when its presence leaves no doubt. Documentaries on the subject
# are hidden too — a documentary wrongly hidden beats a pornographic film
# left visible.
#
# Kept OUT on purpose, each for a concrete false positive:
#   erotic/erotique, sex/sexe, nude/nu, adult/adulte, sensual — mainstream
#   titles and synopses use them freely;
#   hardcore — action films carry it in their title;
#   xxx — a well-known action franchise is spelled exactly that way;
#   jav — three letters, too easy to hit inside an unrelated title.
_ADULT_WORDS = (
    "porn", "porno", "pornos",
    "pornographic", "pornography",       # en
    "pornographie", "pornographique",    # fr
    "pornografia", "pornografico",       # es / it / pt
    "pornografie", "pornografisch",      # de / nl
    "hentai",
    "bukkake", "gangbang", "creampie",
)
# Word-boundary match so "pornography" is caught while "Popcorn" is not: an
# accidental substring inside a longer word must never hide a legit title.
_ADULT_WORD_RE = re.compile(
    r"\b(?:%s)\b" % "|".join(re.escape(w) for w in _ADULT_WORDS),
    re.IGNORECASE,
)

# Tells "this source does not carry genres" apart from "TMDB knows no genre
# for this title". Only the latter is a signal; the former must never empty
# a whole list.
_GENRES_UNSET = object()


def has_adult_keyword(keyword_ids: Iterable[int] | None) -> bool:
    """True if any of the item's TMDB keyword IDs marks pornographic content."""
    return bool(_ADULT_KEYWORD_SET.intersection(keyword_ids or ()))


def has_adult_wording(*texts: str | None) -> bool:
    """True if any of the texts spells out pornographic content."""
    return any(_ADULT_WORD_RE.search(t) for t in texts if t)


def is_adult_item(item: dict, *, hide_genreless: bool = True) -> bool:
    """True if a normalized catalog item must be hidden from a viewer who
    hides adult content.

    Expects the shape produced by ``discover_lists._normalize``: ``adult``,
    ``title``, ``overview`` and ``genres`` (TMDB genre IDs). ``original_title``
    is read when the source carries it: TMDB localises ``title`` and
    ``overview``, so the original title is the one text that stays explicit
    whatever language the viewer reads. ``hide_genreless`` carries the admin
    flag for the "no genre at all" net — the one that can hide an obscure,
    poorly filled-in title by mistake.
    """
    if item.get("adult"):
        return True
    if has_adult_wording(
        item.get("title"), item.get("original_title"), item.get("overview"),
    ):
        return True
    if not hide_genreless:
        return False
    genres = item.get("genres", _GENRES_UNSET)
    return genres is not _GENRES_UNSET and not genres


def drop_adult(
    items: list[dict] | None, hide_adult: bool, *, hide_genreless: bool = True,
) -> list[dict]:
    """Remove pornographic items when the viewer hides adult content."""
    if not items:
        return items or []
    if not hide_adult:
        return items
    return [it for it in items if not is_adult_item(it, hide_genreless=hide_genreless)]
