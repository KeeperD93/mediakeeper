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

    def told(self, titles: Titles) -> dict:
        return {
            "decades": [{"decade": decade, "titles": count} for decade, count in sorted(self.decades.items())],
            "languages": [
                {"language": language, "titles": count}
                for language, count in sorted(self.languages.items(), key=lambda told: (-told[1], told[0]))
            ],
            "oldest": {"title": titles.line(self.oldest[1]), "year": self.oldest[0]} if self.oldest else None,
        }


def roots_of(player: Player) -> Roots:
    """As the trophies read them, of the films and the series something was finished of: a series is of the
    year it began in."""
    known: dict[tuple[str, int | str | None], tuple[Title, TitleKey]] = {}
    for play in player.finished:
        title, key = player.title_of(play), TitleKey.of(play)
        if title and key:
            # Two copies of a film bear one number.
            known.setdefault((play.item_type, title.tmdb_id or play.index_id), (title, key))
    dated = [(title.production_year, key) for title, key in known.values() if title.production_year is not None]
    return Roots(
        decades=Counter(year // 10 * 10 for year, _ in dated),
        languages=Counter(language for title, _ in known.values() if (language := language_of(title.original_language))),
        oldest=min(dated, key=lambda one: (one[0], one[1].name), default=None),
    )
