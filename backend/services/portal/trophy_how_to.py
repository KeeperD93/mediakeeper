"""What each trophy rule asks, in the numbers it really uses: the catalogue of the administrator puts them in
its texts (``portal.admin.debug.howTo`` in the locales, one per rule).

Read where the rules keep them, private or not: a text can then never tell another number than the rule. The
threshold of the tier comes with the trophy. A day of the year reads « 10-31 », an hour of the day « 23:59 ».
"""
from datetime import time, timedelta

from constants.libraries import SETTLED_READINGS
from constants.playback import COMPLETION_WINDOW
from services.portal._watch_threshold import WATCHED_THRESHOLD
from services.portal.achievement_defs import ACHIEVEMENT_DEFS
from services.portal.monthly_ranking import COMPETITOR_MIN_PLAYERS
from services.portal.trophy_rules import (
    COMPETITOR_POSITIONS,
    SETTLING,
    _account,
    _calendar,
    _company,
    _endurance,
    _series,
    _titles,
    _viewing,
    _works,
    rule_key,
)
from services.portal.watch_days import MIN_WATCHED_SECONDS_PER_DAY
from services.stats_collector._completions import WATCHED_TIME_RATIO

type Values = dict[str, int | str]

_READINGS_PER_DAY = 24


def _minutes(length: timedelta) -> int:
    return length // timedelta(minutes=1)


def _hours(length: timedelta) -> int:
    return length // timedelta(hours=1)


def _day(month_and_day: tuple[int, int]) -> str:
    return "{:02}-{:02}".format(*month_and_day)


def _clock(hour_and_minute: tuple[int, int]) -> str:
    return f"{time(*hour_and_minute):%H:%M}"


_EPISODES: Values = {"episodes": _series._MIN_EPISODES, "days": SETTLING.days}
_SETTLED: Values = {"days": SETTLED_READINGS // _READINGS_PER_DAY}
_LONGEST_BREAK: Values = {"minutes": _minutes(_endurance._LONGEST_BREAK)}
_NIGHT: Values = {"to": _calendar._NIGHT_ENDS}
_RANKED: Values = {"players": COMPETITOR_MIN_PLAYERS}
_TEN_YEARS: Values = {"years": next(d["threshold"] for d in ACHIEVEMENT_DEFS if d["id"] == "longtime_member_4")}

# What « finished » means to all of them (``howToFinished``).
FINISHED_MEANS: Values = {
    "reached": round(100 * WATCHED_THRESHOLD), "watched": round(100 * WATCHED_TIME_RATIO), "days": COMPLETION_WINDOW.days,
}

# By rule; those left out only ask for the threshold of the tier.
VALUES: dict[str, Values] = {
    "rewatch_count": {"times": _viewing._REWATCHED_TIMES},
    "speed_runner": {"movies": _viewing._SPEED_RUNNER_MOVIES},
    "binge_session": {"episodes": _viewing._BINGE_EPISODES},
    "secret_indecisive": {"titles": _viewing._INDECISIVE_ITEMS},
    "secret_nostalgia": {"days": _viewing._NOSTALGIA_DAYS},
    "secret_double": {"minutes": _minutes(_viewing._BACK_TO_BACK_MAX_GAP)},
    "secret_zapper": {"titles": _viewing._ZAPPER_ITEMS, "minutes": _minutes(_viewing._ZAPPER_WINDOW)},
    "secret_pipi": {"from": _viewing._BREAK_SECONDS[0] // 60, "to": _viewing._BREAK_SECONDS[-1] // 60},
    "genre_master": {"titles": _titles._MASTERED_TITLES},
    "library_explorer": _SETTLED,
    "secret_classic": {"year": str(_titles._CLASSIC_BEFORE)},
    "secret_late": {"days": _titles._LATE_AFTER.days},
    "secret_triple": {"movies": _titles._TRILOGY},
    "secret_butterfly": {"genres": _titles._BUTTERFLY_GENRES},
    "season_binge": _EPISODES | {"hours": _hours(_series._BINGE_WINDOW)},
    "series_completed": _EPISODES,
    "secret_total": _SETTLED | {
        "movies": _series._MIN_FILMS, "episodes": _series._MIN_LIBRARY_EPISODES,
        "hours": _works._QUIET_READINGS,  # one reading an hour
    },
    "night_watch": _NIGHT,
    "streak_days": {"minutes": MIN_WATCHED_SECONDS_PER_DAY // 60},
    "secret_early_bird": {"from": _calendar._NIGHT_ENDS, "to": _calendar._NIGHT_ENDS + 1},
    "secret_countdown": {
        "from": _clock(_calendar._COUNTDOWN_MINUTES[0]), "to": _clock(_calendar._COUNTDOWN_MINUTES[-1]),
    },
    "secret_halloween": {"day": _day(_calendar._HALLOWEEN)},
    "secret_valentine": {"day": _day(_calendar._VALENTINE)},
    "secret_christmas": {"day": _day(_calendar._CHRISTMAS)},
    "secret_summer": {"from": _day(_calendar._SUMMER_BEGINS), "to": _day(_calendar._SUMMER_ENDS)},
    "secret_gourmet": {"from": _calendar._NOON, "to": _calendar._NOON + 1},
    "marathon_hours": {"hours": _endurance._MARATHON_HOURS},
    "secret_sunday": {"hours": _endurance._SUNDAY_HOURS},
    "secret_no_life": {"hours": _endurance._NO_LIFE_HOURS, "within": _hours(_endurance._NO_LIFE_WINDOW)},
    "secret_bgNoise": _LONGEST_BREAK | {"hours": _endurance._BACKGROUND_NOISE_HOURS},
    "secret_ultramarathon": _LONGEST_BREAK | {"hours": _endurance._ULTRAMARATHON_HOURS},
    "secret_allnight": _LONGEST_BREAK | {
        "from": _endurance._NIGHT_BEGINS.hour, "to": _endurance._NIGHT_ENDS.hour,
        "breaks": _minutes(_endurance._NIGHT_BREAKS),
    },
    "secret_ghost": {"to": _company._NIGHT_ENDS},
    "secret_lonely": {
        "from": _company._EVE_BEGINS, "to": _company._EVE_ENDS,
        "first": _day(_company._EVES[0]), "second": _day(_company._EVES[1]),
    },
    "secret_sync": {"minutes": _minutes(_company._TOGETHER)},
    "secret_pilot": {"days": _company.PILOT_FRESHNESS.days},
    **{rule: _RANKED | {"position": position} for rule, position in COMPETITOR_POSITIONS.items()},
    "leaderboard_first": _RANKED,
    "secret_king": _RANKED,
    "member_years": {"days": _account._YEAR.days},
    "secret_ultimate_collector": _TEN_YEARS,
    "meta_master_dedication": _TEN_YEARS,
}


def how_to(definition: dict) -> dict:
    """The rule a trophy follows, that names its text, and the numbers this text needs. No rule for a
    trophy declared before it can be earned."""
    rule = rule_key(definition["id"], definition["condition_type"])
    return {"rule": rule, "values": VALUES.get(rule or "", {})}
