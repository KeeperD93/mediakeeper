"""The words folders and files are named with, in every language titles can be looked up in."""
from typing import Final, NamedTuple


class NameWords(NamedTuple):
    """How a language names the folder of a season, and an episode without a title."""
    season: str
    episode: str


NAME_WORDS: Final[dict[str, NameWords]] = {
    "fr-FR": NameWords("Saison", "Épisode"),
    "en-US": NameWords("Season", "Episode"),
    "de-DE": NameWords("Staffel", "Folge"),
    "es-ES": NameWords("Temporada", "Episodio"),
    "it-IT": NameWords("Stagione", "Episodio"),
    "pt-BR": NameWords("Temporada", "Episódio"),
    "ja-JP": NameWords("Season", "Episode"),
}

# The folder of what belongs to no season, whole: a title may hold the word.
SPECIALS_FOLDERS: Final[frozenset[str]] = frozenset({
    "specials", "special", "spéciaux", "episodes speciaux", "épisodes spéciaux", "hors-série", "hors série",
    "especiales", "especiais", "speciali",
})

# Tells a release from a title whatever the list of words to ignore: what follows is never the title.
SURE_TAGS: Final[tuple[str, ...]] = (
    r"\d{3,4}[pi]", "4k", "uhd", r"\d{3,4}x\d{3,4}", r"[xh][ .]?26[456]", "hevc", "av1", "xvid", "divx",
    "blu-?ray", "b[dr]rip", r"web(?:[ .-]?(?:rip|dl))", "hdtv", "dvdrip", "hdlight", "hdrip", "remux",
)

# The names given when nobody chose: what the media server reads best.
SERIES_MODEL: Final[str] = "{title} - S{season}E{episode} - {name}"
MOVIE_MODEL: Final[str] = "{title} ({year})"
