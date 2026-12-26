"""Where the titles of a year come from: their decades, their languages, and the oldest of them."""
from collections import Counter
from typing import NamedTuple

from services.portal.iso_lang_map import language_of
from services.portal.trophy_rules import Player, Title

from ._titles import TitleKey, Titles


class Roots(NamedTuple):
    # Decade -> different titles, and language -> different titles. What nobody knows of one leaves it out.
    decades: Counter[int]
    languages: Counter[str]
    oldest: tuple[int, TitleKey] | None
    # How many different titles, known or not.
    titles: int

    def told(self, titles: Titles) -> dict:
        return {
            "decades": [{"decade": decade, "titles": count} for decade, count in sorted(self.decades.items())],
            "languages": [
                {"language": language, "titles": count}
                for language, count in sorted(self.languages.items(), key=lambda told: (-told[1], told[0]))
            ],
            "oldest": {"title": titles.line(self.oldest[1]), "year": self.oldest[0]} if self.oldest else None,
        }


def roots_of(player: Player, titles: Titles) -> Roots:
    """As the trophies read them, of the films and the series something was finished of: a series is of the
    year it began in."""
    finished: dict[TitleKey, Title | None] = {}
    for play in player.finished:
        if key := titles.key_of(play):
            finished[key] = finished.get(key) or player.title_of(play)
    known = {key: title for key, title in finished.items() if title}
    dated = [(title.production_year, key) for key, title in known.items() if title.production_year is not None]
    return Roots(
        decades=Counter(year // 10 * 10 for year, _ in dated),
        languages=Counter(language for title in known.values() if (language := language_of(title.original_language))),
        oldest=min(dated, key=lambda one: (one[0], titles.called(one[1])), default=None),
        titles=len(finished),
    )
