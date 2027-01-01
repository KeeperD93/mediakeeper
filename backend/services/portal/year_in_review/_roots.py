"""Where the titles of a year come from, their decades and the oldest of them, and the languages they were heard in."""
from collections import Counter
from fractions import Fraction
from typing import Final, NamedTuple

from services.portal.iso_lang_map import language_of
from services.portal.trophy_rules import Player, Title

from ._titles import TitleKey, Titles

# Below it, the languages heard would be those of the few plays that tell theirs, not those of the year.
_NEARLY_ALL: Final[Fraction] = Fraction(9, 10)


class Roots(NamedTuple):
    # Decade -> different titles. What nobody knows of one leaves it out.
    decades: Counter[int]
    # The languages the titles were made in.
    originals: frozenset[str]
    # Language -> different titles heard in it. Empty until nearly all the plays tell theirs.
    heard: Counter[str]
    oldest: tuple[int, TitleKey] | None
    # How many different titles, known or not.
    titles: int

    def told(self, titles: Titles) -> dict:
        return {
            "decades": [{"decade": decade, "titles": count} for decade, count in sorted(self.decades.items())],
            "languages": [
                {"language": language, "titles": count}
                for language, count in sorted(self.heard.items(), key=lambda told: (-told[1], told[0]))
            ],
            "oldest": {"title": titles.line(self.oldest[1]), "year": self.oldest[0]} if self.oldest else None,
        }


def roots_of(player: Player, titles: Titles) -> Roots:
    """As the trophies read them, of the films and the series something was finished of: a series is of the
    year it began in."""
    finished: dict[TitleKey, Title | None] = {}
    plays: list[tuple[TitleKey, str | None]] = []
    for play in player.finished:
        if key := titles.key_of(play):
            finished[key] = finished.get(key) or player.title_of(play)
            plays.append((key, language_of(play.heard)))
    known = {key: title for key, title in finished.items() if title}
    dated = [(title.production_year, key) for key, title in known.items() if title.production_year is not None]
    return Roots(
        decades=Counter(year // 10 * 10 for year, _ in dated),
        originals=frozenset(language for title in known.values() if (language := language_of(title.original_language))),
        heard=_languages_heard(plays),
        oldest=min(dated, key=lambda one: (one[0], titles.called(one[1])), default=None),
        titles=len(finished),
    )


def _languages_heard(plays: list[tuple[TitleKey, str | None]]) -> Counter[str]:
    """Once per title, however many of its plays were in that language."""
    known = [(key, language) for key, language in plays if language]
    if len(known) < len(plays) * _NEARLY_ALL:
        return Counter()
    return Counter(language for _, language in set(known))
