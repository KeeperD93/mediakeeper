"""The same history, read again with each doubt answered the other way.

What the server never said, or what was left out since, may have counted the day a trophy was won: one
that any of these readings gives is not taken back. Two answers for the player's own plays and two for
those of the others are enough, as each rule leans the same way whichever play the doubt is about. The
titles left out are read with and without for the others too: nothing says since when each of them is.
"""
from collections import defaultdict
from collections.abc import Collection, Iterator
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from math import inf
from types import SimpleNamespace

from constants.playback import WATCH_ITEM_TYPES
from core.datetimes import to_utc
from services.portal.play_streak import longest_streak
from services.portal.trophy_rules import (
    EPISODE,
    FINISHED,
    RULES,
    Need,
    Others,
    Play,
    Player,
)
from services.portal.trophy_rules._play import (
    FinishedPlay,
    length_unknown,
    plain_name,
)
from services.portal.trophy_rules._titles import genres_of
from services.portal.trophy_rules._works import Series, Work
from services.portal.zone_correction._judge import run_days

_DAY = timedelta(days=1)
_GENRES = frozenset({"genre_diversity", "genre_master", "secret_butterfly"})
_SEASONS = "season_binge"
# What makes a season, or a series, more than a few episodes started.
_SOME_EPISODES = 3
# Every play in doubt had ended, or none had.
_ANSWERS = 2
# Of a title on the shelves, what tells which work it is.
_OF_A_TITLE = (
    "id", "library_id", "item_id", "item_type", "name", "series_id", "series_key", "season_number", "episode_number",
    "last_episode_number", "runtime_ticks", "tmdb_id", "missed_readings",
)


@dataclass(frozen=True)
class Doubts:
    """What else may have counted for one player, besides their plays."""

    # The plays of the titles the admin left out of the statistics, by session key.
    left_out: Collection[str] = frozenset()
    # What the others watched without those titles, when there are any.
    others: Others | None = None
    # Evenings where a guest may have come, erased since.
    evenings: int = 0
    # When the libraries were first listed: nothing says since when a title was there by then.
    first_reading: datetime | None = None
    # The days that broke no run once, and may today.
    paused_once: Collection[date] = frozenset()


class Careful:
    """One player, with every title, even left out of the statistics."""

    def __init__(self, player: Player, doubts: Doubts) -> None:
        player = replace(player, paused_days=frozenset({*player.paused_days, *doubts.paused_once}))
        self._readings, self._doubts = list(readings(player, doubts.left_out, doubts.others)), doubts
        self._most: dict[tuple[str, datetime | None], float] = {}

    def may_give(self, key: str, threshold: int, won_at: datetime) -> bool:
        """Whether the rule ``key`` may have given ``threshold``, on what was there that day."""
        return self.most(key, won_at) >= threshold

    def most(self, key: str, won_at: datetime) -> float:
        """As far as it may have got, on what was there that day."""
        asked = key, won_at if key in FINISHED else None  # the others say the same whatever the day
        if asked not in self._most:
            # What the others did changes nothing for most rules.
            some = self._readings if Need.OTHERS in RULES[key].needs else self._readings[:_ANSWERS]
            self._most[asked] = max(self._value(key, reading, won_at) for reading in some)
        return self._most[asked]

    def _value(self, key: str, player: Player, won_at: datetime) -> float:
        """No end to it when the rule cannot tell."""
        value = most_steps(key, player, won_at, self._doubts)
        return inf if value is None else value + _more_steps(key, player)


def readings(player: Player, left_out: Collection[str] = frozenset(), others: Others | None = None) -> Iterator[Player]:
    """The plays that may have reached the end of their title did, then did not: ``_ANSWERS``, for each thing
    the others may have done. A title left out counts with those that did, unless it was given up: that can
    count as well."""
    mine = [
        [
            _answered(play, player.now, ended) for play in player.plays
            if ended or not play.completed_at or play.session_key not in left_out
        ] for ended in (True, False)
    ]
    for some in (player.others, others):
        if some is None:
            continue
        theirs = [some]
        if any(play.may_have_ended for play in some.plays):
            theirs.append(Others([play._replace(completed_at=None) if play.may_have_ended else play for play in some.plays]))
        for one in theirs:
            yield from (replace(player, plays=plays, others=one) for plays in mine)


def _answered(play: Play, now: datetime, ended: bool) -> Play:
    """Closed, and heard in the language it was counted in then."""
    nobody_knows = play.ended_at is None or not play.length_ticks or length_unknown(play)
    if not (play.ended_at and play.file_name):
        play = play._replace(ended_at=play.ended_at or now, file_name=play.file_name or play.item_id)
    if play.completed_at or play.item_type not in WATCH_ITEM_TYPES or not nobody_knows:
        return play
    return play._replace(completed_at=play.ended_at) if ended else play._replace(runtime_ticks=play.runtime_ticks or 1)


def most_steps(key: str, player: Player, won_at: datetime, doubts: Doubts) -> int | None:
    """As far as the rule got, on these plays: the best run as well as the one in progress."""
    if key == "streak_days":
        # On the days watched or on those a play started, as the rule before this one had it.
        today = player.on_clock(player.now).date()
        return max(
            longest_streak((day for day in run_days(player, started=started) if day <= today), player.paused_days)
            for started in (True, False)
        )
    if key in FINISHED:
        return _whole_on_the_day(key, player, won_at, doubts.first_reading)
    progress = RULES[key].judge(player)
    if progress is None:
        return None
    return len(max(progress.steps, progress.record, key=len)) + (doubts.evenings if key == "events_created" else 0)


def _more_steps(key: str, player: Player) -> int:
    """One more for each title that may count and that nobody can tell of."""
    if key in _GENRES:
        return sum(not genres_of(play) for play in player.finished)
    if key == "secret_4k":
        return len({player.apart(play) for play in player.finished if play.imported and not play.resolution})
    rule = RULES[key]
    if not rule.title_field or key in FINISHED:  # those say it themselves
        return 0
    return len({_title_of(play) for play in player.unknown_titles(rule.title_field, rule.films_only, rule.on_day)})


def _title_of(play: Play) -> str | None:
    """An episode is known by its series, a film by itself."""
    return play.item_id if play.item_type != EPISODE else plain_name(play.series_name) or play.index_id


def _whole_on_the_day(key: str, player: Player, day: datetime, first_reading: datetime | None) -> int | None:
    """What was whole that day: what came out, or came in, afterwards was not asked for. What the libraries let
    go of took its proof with it, one episode or all: that series counts as soon as enough of it was watched."""
    then = replace(player, inventory=replace(
        player.inventory, titles=_held_by(player, day, first_reading), awaited=frozenset(), outlines={},
    ))
    progress = RULES[key].judge(then)
    if progress is None:
        return None
    whole = FINISHED[key](then)
    known = {(name, one.season_number) for one in whole for name in one.names}
    return max(progress.value, len(whole) + len(_untold(then, a_season=key == _SEASONS) - known))


def _held_by(player: Player, day: datetime, first_reading: datetime | None) -> list:
    works, seen = player.proofs.works, player.proofs.seen
    episodes = [title for title in player.inventory.titles if title.item_type == EPISODE]
    by_then = {work for work, plays in seen.items() if any(play.completed_at <= day for play in plays)}
    begun = {(title.series_key, title.season_number) for title in episodes if works.of(title) in by_then}

    def was_there(title) -> bool:
        released, arrived = to_utc(title.released_at), to_utc(title.arrived_at)
        if released and released > day:
            return False
        if arrived is None or arrived <= day:
            return True
        # Listed since: it has just come, unless it was there before anything was listed. Its season had been begun
        # by that day, then: one begun later may have come in between.
        return bool(first_reading and arrived <= first_reading + _DAY) and (title.series_key, title.season_number) in begun

    # Without the days they bear, that are not of that time: nothing was on its way.
    return [
        SimpleNamespace(**{name: getattr(title, name) for name in _OF_A_TITLE}, released_at=None, arrived_at=None)
        for title in episodes if was_there(title)
    ]


def _untold(then: Player, *, a_season: bool) -> set[tuple[str, int]]:
    """The series, by name, or their seasons watched within a day, that nothing proves nor denies: no title held
    that day is one of the episodes watched. Specials aside, that nothing asks for."""
    works, seen = then.proofs.works, then.proofs.seen
    on_shelf = {play.session_key for title in then.inventory.titles if (work := works.of(title)) for play in seen.get(work, ())}
    watched: dict[tuple[str, int], list[FinishedPlay]] = defaultdict(list)
    for play in then.finished:
        if play.item_type == EPISODE and play.season_number != 0 and (name := plain_name(play.series_name)):
            watched[name, (play.season_number or 0) if a_season else 0].append(play)
    asked = _least_held(then, a_season=a_season)
    return {
        series for series, plays in watched.items() if any(play.session_key not in on_shelf for play in plays)
        and any(len({then.apart(play) for play in some}) >= asked.get(series, _SOME_EPISODES) for some in (_days_of(plays) if a_season else [plays]))
    }


def _least_held(then: Player, *, a_season: bool) -> dict[tuple[str, int], int]:
    """How many episodes at least each of them had that day, by those the libraries hold still: with fewer watched,
    one was not. Two series can bear one name: the shorter tells."""
    works = then.proofs.works
    held: dict[tuple[str, int], dict[Series, set[Work]]] = defaultdict(lambda: defaultdict(set))
    for title in then.inventory.titles:
        if work := works.of(title):
            held[title.series_key or "", (title.season_number or 0) if a_season else 0][works.series_of(title)].add(work)
    return {series: max(_SOME_EPISODES, min(len(episodes) for episodes in some.values())) for series, some in held.items()}


def _days_of(plays: list[FinishedPlay]) -> Iterator[list[FinishedPlay]]:
    """What was watched within a day, up to the end of each play."""
    for last in plays:
        yield [play for play in plays if play.started_at and last.completed_at - _DAY <= play.started_at and play.completed_at <= last.completed_at]
