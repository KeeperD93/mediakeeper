"""The words folders and files are named with, in every language titles can be looked up in."""
from enum import StrEnum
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

# The folder of a season in languages titles are not looked up in: a library may be kept in any of them.
OTHER_SEASON_WORDS: Final[frozenset[str]] = frozenset({
    "seizoen", "säsong", "sæson", "sesong", "kausi", "sezon", "сезон", "シーズン", "시즌",
})

# How the cut of a film is written at the end of its name, by the names ``cuts_in`` gives them. Media servers show
# what follows the last dash as the version. Another cut keeps the words it came with.
CUT_LABELS: Final[dict[str, dict[str, str]]] = {
    "fr-FR": {
        "theatrical": "Version cinéma", "extended": "Version longue", "director": "Version du réalisateur",
        "final": "Final Cut", "uncut": "Version non censurée", "special": "Édition spéciale", "stereo": "3D",
    },
    "en-US": {
        "theatrical": "Theatrical Cut", "extended": "Extended Cut", "director": "Director's Cut",
        "final": "Final Cut", "uncut": "Uncut", "special": "Special Edition", "stereo": "3D",
    },
}

# The folder of what belongs to no season, whole: a title may hold the word.
SPECIALS_FOLDERS: Final[frozenset[str]] = frozenset({
    "specials", "special", "spéciaux", "episodes speciaux", "épisodes spéciaux", "hors-série", "hors série",
    "especiales", "especiais", "speciali",
})

# What a video is called when it is none of a film or of a show. TMDB has a film of each of these names.
UNTITLED: Final[frozenset[str]] = frozenset({
    "intro", "outro", "opening", "ending", "credits", "générique", "generique", "menu", "sample", "trailer", "teaser",
    "extrait", "video", "vidéo", "film", "movie", "untitled", "sans titre", "test", "making of", "bonus", "pilot", "pilote",
    "interview", "bande annonce", "bande-annonce", "featurette", "extras",
})

# Tells a release from a title whatever the list of words to ignore: what follows is never the title.
SURE_TAGS: Final[tuple[str, ...]] = (
    r"\d{3,4}[pi]", "4k", "uhd", r"\d{3,4}x\d{3,4}", r"[xh][ .]?26[456]", "hevc", "av1", "xvid", "divx",
    "blu-?ray", "b[dr]rip", r"web(?:[ .-]?(?:rip|dl))", "hdtv", "dvdrip", "hdlight", "hdrip", "remux",
)

# The names given when nobody chose: what the media server reads best.
SERIES_MODEL: Final[str] = "{title} - S{season}E{episode} - {name}"
MOVIE_MODEL: Final[str] = "{title} ({year})"

# The language of a release, as its name tells it: the marks no title holds, then the words one may hold.
SURE_AUDIO_TAGS: Final[tuple[str, ...]] = (
    "multi", "true-?french", "sub-?french", "vostfr", "vosta", "vost", "vff", "vfq", "vfi", "vf2", "vof", "dual[ .-]?audio",
)
AUDIO_TAGS: Final[tuple[str, ...]] = (
    *SURE_AUDIO_TAGS, "french", "vf", "vo", "english", "german", "italian", "spanish", "castellano", "latino", "dubbed",
)
# What a release says after its language, in the small letters or not of its team: the title is over by then.
RELEASE_WORDS: Final[tuple[str, ...]] = (
    r"dts\w*", r"e?ac-?3", "aac", r"ddp?\d?", "truehd", "atmos", "flac", "opus", "web", r"hdr\w*", "sdr", "hd", r"\d{1,2}bit",
    "proper", "repack", "rerip", "complete", "internal", "subbed", "dubbed", "remastered", r"v\d",
)
# The same said shorter, as the folder of a season is marked: "Saison 01 (VF)".
SHORT_AUDIO: Final[dict[str, str]] = {"FRENCH": "VF", "TRUEFRENCH": "VFF", "SUBFRENCH": "VOSTFR", "VF2": "VF"}


class State(StrEnum):
    """What the page says of a proposed name."""
    SURE = "sure"
    CHECK = "check"
    # Nothing to propose, or not yet: the file keeps its name.
    UNKNOWN = "unknown"
    WAITING = "waiting"
    # It bears it already.
    DONE = "done"


class Why(StrEnum):
    TITLE_UNKNOWN = "title_unknown"
    TITLE_UNSURE = "title_unsure"
    TMDB_SILENT = "tmdb_silent"
    # Its name and its folder tell two seasons, or neither tells one.
    SEASON_DIFFERS = "season_differs"
    SEASON_GUESSED = "season_guessed"
    # Its number: from the order of the list, from a bare one no other file confirms, or counted from the first season.
    BY_ORDER = "by_order"
    NUMBER_ALONE = "number_alone"
    COUNTED_ON = "counted_on"
    NO_NUMBER = "no_number"
    NOT_ON_TMDB = "not_on_tmdb"
    SEASON_NOT_ON_TMDB = "season_not_on_tmdb"
    # Its season comes from another order of TMDB, as another site counts them.
    OTHER_ORDER = "other_order"
    # Another file would bear this name, of the selection or already there.
    SAME_NAME = "same_name"
    NAME_TAKEN = "name_taken"
    NOTHING_LEFT = "nothing_left"
    # A folder that is that of no film nor show, or that holds one season under the name of a release.
    NOT_A_TITLE = "not_a_title"
    SEVERAL_TITLES = "several_titles"
    ONE_SEASON = "one_season"
    # An extra, which media servers read by its folder or by the end of its name.
    BONUS = "bonus"
