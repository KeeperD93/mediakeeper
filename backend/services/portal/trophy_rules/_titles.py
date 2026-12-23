"""Trophies about what a title is: its year, its language, its genres, its library, its picture."""
from datetime import timedelta

from services.portal.achievements_utils import _normalize_library_name
from services.portal.iso_lang_map import audio_matches_original

from ._player import Need, Play, Player, Rule
from ._progress import Progress, first_times, in_order, nth_times, once

_CLASSIC_BEFORE = 1970
_LATE_AFTER = timedelta(days=365)
_MASTERED_PLAYS = 100
_BUTTERFLY_GENRES = 5
_BILINGUAL_AUDIO = 2
_WITH_TITLES = frozenset({Need.PLAYS, Need.TITLES})


def genres_of(play: Play) -> list[str]:
    return [name.strip() for name in (play.genres or "").split(",") if name.strip()]


def audio_languages(player: Player) -> Progress:
    return Progress(first_times(
        (play.audio_language, play.started_at) for play in player.plays if play.audio_language is not None
    ))


def subtitle_languages(player: Player) -> Progress:
    return Progress(first_times(
        (play.subtitle_language, play.started_at) for play in player.plays
        if play.subtitle_language is not None
    ))


def bilingual(player: Player) -> Progress:
    """One title heard in two languages."""
    heard: dict[str, set[str]] = {}
    for play in player.plays:
        if play.audio_language is not None:
            languages = heard.setdefault(play.item_id, set())
            languages.add(play.audio_language)
            if len(languages) >= _BILINGUAL_AUDIO:
                return once([play.started_at])
    return Progress()


def genre_diversity(player: Player) -> Progress:
    return Progress(first_times(
        (genre, play.started_at) for play in player.plays for genre in genres_of(play)
    ))


def genre_master(player: Player) -> Progress:
    """Genres played a hundred times."""
    return Progress(nth_times(
        ((genre, play.started_at) for play in player.plays for genre in genres_of(play)), _MASTERED_PLAYS,
    ))


def butterfly(player: Player) -> Progress:
    """A day of five genres."""
    return once(in_order(
        moment for plays in player.days.values()
        for moment in first_times((genre, play.started_at) for play in plays for genre in genres_of(play))[
            _BUTTERFLY_GENRES - 1:_BUTTERFLY_GENRES
        ]
    ))


def explorer(player: Player) -> Progress:
    """A play in every library of the server, or in any at all while none is known.

    Not dated: nothing says which libraries there were by then.
    """
    left = set(player.libraries)
    for play in player.plays:
        library = _normalize_library_name(play.library_name)
        left.discard(library)
        if library and not left:
            return once([None])
    return Progress()


def uhd(player: Player) -> Progress:
    return Progress([play.started_at for play in player.plays if play.resolution == "4K"])


def classic(player: Player) -> Progress:
    return once(
        play.started_at for play in player.plays
        if (title := player.title_of(play)) and title.production_year is not None
        and title.production_year < _CLASSIC_BEFORE
    )


def decades(player: Player) -> Progress:
    """Different years: the decades its text promises were never what was counted."""
    return Progress(first_times(
        (title.production_year, play.started_at) for play in player.plays
        if (title := player.title_of(play)) and title.production_year is not None
    ))


def purist(player: Player) -> Progress:
    """Plays in the original language of the title."""
    return Progress([
        play.started_at for play in player.plays
        if (title := player.title_of(play))
        and audio_matches_original(play.audio_language, title.original_language)
    ])


def late(player: Player) -> Progress:
    """A title started a year after it joined the library."""
    return once(
        play.started_at for play in player.dated
        if (title := player.title_of(play)) and title.date_created is not None
        and play.started_at - title.date_created >= _LATE_AFTER
    )


RULES = {
    "audio_languages": Rule(audio_languages),
    "subtitle_languages": Rule(subtitle_languages),
    "secret_bilingual": Rule(bilingual),
    "genre_diversity": Rule(genre_diversity),
    "genre_master": Rule(genre_master),
    "secret_butterfly": Rule(butterfly, by_the_clock=True),
    "library_explorer": Rule(explorer, frozenset({Need.PLAYS, Need.LIBRARIES})),
    "secret_4k": Rule(uhd),
    "secret_classic": Rule(classic, _WITH_TITLES, title_field="production_year"),
    "decades_watched": Rule(decades, _WITH_TITLES, title_field="production_year"),
    "secret_purist": Rule(purist, _WITH_TITLES, title_field="original_language"),
    "secret_late": Rule(late, _WITH_TITLES, title_field="date_created"),
}
