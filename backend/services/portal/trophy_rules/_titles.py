"""Trophies about what a title is: its year, its language, its genres, its library, its picture.

A title counts once it was watched to the end. What the index knows of an episode is what it
knows of its series."""
from collections import defaultdict
from collections.abc import Collection, Hashable, Iterable
from datetime import datetime, timedelta

from constants.playback import RESOLUTION_4K
from services.portal.achievements_utils import _normalize_library_name
from services.portal.iso_lang_map import audio_matches_original, language_of
from services.portal.personal_utils import genres_by_number

from ._play import MOVIE, FinishedPlay, Play, same_film
from ._player import Need, Player, Rule
from ._progress import Progress, first_times, in_order, nth_different, nth_times, once

_CLASSIC_BEFORE = 1980
_LATE_AFTER = timedelta(days=365)
_MASTERED_TITLES = 100
_BUTTERFLY_GENRES = 5
_TRILOGY = 3
_WITH_TITLES = frozenset({Need.PLAYS, Need.TITLES})


def genres_of(play: Play) -> Collection[int | str]:
    """By their TMDB numbers: the media server can change its language, and take those of a series elsewhere."""
    return genres_by_number(play.genres).keys()


def _different(dated: Iterable[tuple[Hashable | None, datetime]]) -> Progress:
    """One step per different thing, whatever names none left out."""
    return Progress(first_times((thing, moment) for thing, moment in dated if thing is not None))


def _titles(player: Player, plays: Iterable[FinishedPlay]) -> Progress:
    return _different((player.apart(play), play.completed_at) for play in plays)


def audio_languages(player: Player) -> Progress:
    return _different((language_of(play.heard), play.completed_at) for play in player.finished)


def subtitle_languages(player: Player) -> Progress:
    """Those of a play recorded before its file was kept are the first ones of the file, on screen or not."""
    return _different(
        (language_of(play.subtitle_language), play.completed_at) for play in player.finished if play.file_name
    )


def original_languages(player: Player) -> Progress:
    return _different(
        (language_of(title.original_language), play.completed_at) for play in player.finished
        if (title := player.title_of(play))
    )


def bilingual(player: Player) -> Progress:
    """One film heard in two languages. The one of a play recorded before its file was kept may never
    have been: next to one that was, it would make two."""
    heard: dict[str, list[tuple[str, FinishedPlay]]] = defaultdict(list)
    for play in player.finished:
        language = language_of(play.audio_language)
        if play.item_type == MOVIE and language and play.file_name:
            if any(spoken != language and same_film(before, play) for spoken, before in heard[play.item_id]):
                return once([play.completed_at])
            heard[play.item_id].append((language, play))
    return Progress()


def genre_diversity(player: Player) -> Progress:
    return _different((genre, play.completed_at) for play in player.finished for genre in genres_of(play))


def genre_master(player: Player) -> Progress:
    """Genres of a hundred different titles."""
    titles: dict[tuple[int | str, Hashable], datetime] = {}
    for play in player.finished:
        for genre in genres_of(play):
            titles.setdefault((genre, player.apart(play)), play.completed_at)
    return Progress(nth_times(((genre, moment) for (genre, _), moment in titles.items()), _MASTERED_TITLES))


def butterfly(player: Player) -> Progress:
    """A day of five genres."""
    return once(in_order(
        moment for plays in player.finished_on.values()
        for moment in nth_different(
            ((genre, play.completed_at) for play in plays for genre in genres_of(play)), _BUTTERFLY_GENRES,
        )
    ))


def explorer(player: Player) -> Progress:
    """A title in every library of films or series, by its id: the name only stands in for one the
    server no longer has, or a play recorded before the id was kept.

    Not dated: nothing says which libraries there were by then.
    """
    if not player.libraries:
        return Progress()
    by_name = {name: library_id for library_id, name in player.libraries.items()}
    left = set(player.libraries)
    for play in player.finished:
        if play.library_id in player.libraries:
            left.discard(play.library_id)
        else:
            left.discard(by_name.get(_normalize_library_name(play.library_name), ""))
        if not left:
            return once([None])
    return Progress()


def uhd(player: Player) -> Progress:
    return _titles(player, (play for play in player.finished if play.resolution == RESOLUTION_4K))


def classic(player: Player) -> Progress:
    return once(
        play.completed_at for play in player.finished
        if play.item_type == MOVIE and (title := player.title_of(play)) and title.production_year is not None
        and title.production_year < _CLASSIC_BEFORE
    )


def decades(player: Player) -> Progress:
    """An episode is of the year its series began in."""
    return _different(
        (title.production_year // 10, play.completed_at) for play in player.finished
        if (title := player.title_of(play)) and title.production_year is not None
    )


def purist(player: Player) -> Progress:
    """Titles heard in their original language."""
    return _titles(player, (
        play for play in player.finished
        if (title := player.title_of(play))
        and audio_matches_original(play.heard, title.original_language)
    ))


def late(player: Player) -> Progress:
    """A title watched a year after it, or its series, joined the library."""
    return once(
        play.completed_at for play in player.finished
        if (title := player.title_of(play)) and title.date_created is not None
        and play.completed_at - title.date_created >= _LATE_AFTER
    )


def triple(player: Player) -> Progress:
    """A day of three films of one collection."""
    films: dict[tuple[Hashable, int], list[tuple[str, datetime]]] = defaultdict(list)
    for day, plays in player.finished_on.items():
        for play in plays:
            title = player.title_of(play) if play.item_type == MOVIE else None
            if title and title.collection_id is not None:
                films[day, title.collection_id].append((play.item_id, play.completed_at))
    return once(in_order(moment for seen in films.values() for moment in nth_different(seen, _TRILOGY)))


RULES = {
    "audio_languages": Rule(audio_languages),
    "original_languages": Rule(original_languages, _WITH_TITLES, title_field="original_language"),
    "subtitle_languages": Rule(subtitle_languages),
    "secret_bilingual": Rule(bilingual),
    "genre_diversity": Rule(genre_diversity),
    "genre_master": Rule(genre_master),
    "secret_butterfly": Rule(butterfly, by_the_clock=True),
    "library_explorer": Rule(explorer, frozenset({Need.PLAYS, Need.LIBRARIES})),
    "secret_4k": Rule(uhd),
    "secret_classic": Rule(classic, _WITH_TITLES, title_field="production_year", films_only=True),
    "decades_watched": Rule(decades, _WITH_TITLES, title_field="production_year"),
    "secret_purist": Rule(purist, _WITH_TITLES, title_field="original_language"),
    "secret_late": Rule(late, _WITH_TITLES, title_field="date_created"),
    "secret_triple": Rule(triple, _WITH_TITLES, title_field="collection_id", films_only=True, by_the_clock=True),
}
