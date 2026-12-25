"""Four readings of a history say as much as every combination of what is in doubt in it."""
import random
from dataclasses import replace
from datetime import UTC, datetime, time, timedelta
from itertools import product

import pytest

from services.portal.full_recalc._careful import (
    Careful,
    Doubts,
    most_steps,
    readings,
)
from services.portal.full_recalc._policy import TAKEN_BECAUSE
from services.portal.trophy_rules import (
    RULES,
    Need,
    Others,
    Title,
    _calendar,
    _endurance,
    _titles,
    _viewing,
)
from services.portal.trophy_rules._others import OtherPlay
from tests._trophy_rule_helpers import a_play, player_of

NOW = datetime(2026, 6, 15, 12, tzinfo=UTC)
# Halloween, Christmas and the days around, a Friday the 13th before Valentine's Day, Easter, a day of summer.
DAYS = [datetime(*day, tzinfo=UTC) for day in (
    (2025, 7, 14), (2025, 10, 31), (2025, 12, 24), (2025, 12, 25), (2025, 12, 26), (2026, 2, 13), (2026, 2, 14), (2026, 4, 5),
)]
MINUTE, HOUR, DAY = timedelta(minutes=1), timedelta(hours=1), timedelta(days=1)
LONG = 5400 * 10_000_000
# What the rules on the plays can take back. The series have the shelves to say more (their own tests).
JUDGED = sorted(
    rule for rule in TAKEN_BECAUSE
    if Need.PLAYS in RULES[rule].needs and Need.INVENTORY not in RULES[rule].needs
)


@pytest.fixture(autouse=True)
def _within_reach(monkeypatch):
    """So little is asked for that a handful of plays decides."""
    for module, small in (
        (_viewing, {"_REWATCHED_TIMES": 2, "_SPEED_RUNNER_MOVIES": 2, "_BINGE_EPISODES": 2, "_ZAPPER_ITEMS": 2, "_INDECISIVE_ITEMS": 2, "_NOSTALGIA_DAYS": 30}),
        (_titles, {"_MASTERED_TITLES": 2, "_BUTTERFLY_GENRES": 3, "_TRILOGY": 2, "_LATE_AFTER": 5 * DAY}),
        (_calendar, {"_GOURMET_DAYS": 2}),
        (_endurance, {
            "_MARATHON_HOURS": 2, "_SUNDAY_HOURS": 2, "_BACKGROUND_NOISE_HOURS": 1, "_ULTRAMARATHON_HOURS": 2, "_NO_LIFE_HOURS": 3,
            "_NIGHT_BEGINS": time(23), "_NIGHT_ENDS": time(0, 30),
        }),
    ):
        for name, value in small.items():
            monkeypatch.setattr(module, name, value)


def _play(rng: random.Random, n: int, kind: str):
    """« seen » or « given up », for certain; « maybe »: nobody knows; « open »: still running."""
    at = rng.choice(DAYS) + rng.choice((0, 1, 5, 12, 23)) * HOUR + rng.randrange(rng.choice((6, 60))) * MINUTE
    seconds = rng.choice((300, 3600, 7200))
    end = at + timedelta(seconds=seconds)
    item = rng.randrange(5)
    title = {"item_id": f"film-{item}", "item_name": f"Test Movie {item}"} if rng.random() < 0.6 else {
        "item_id": f"show-{item}", "item_type": "Episode", "series_name": "Test Series", "series_id": "s", "season_number": 1, "episode_number": item,
        "item_name": f"Story {item}",
    }
    imported = kind == "maybe" and rng.random() < 0.5
    return a_play(at, **title, **{
        "session_key": f"{'js_' if imported else 'play-'}{n}", "genres": rng.choice(("Drama", "Horror,Comedy", "Romance", "Family,Action")),
        "resolution": "4K" if rng.random() < 0.3 else "1080p", "audio_language": rng.choice(("fre", "eng")),
        "file_name": rng.choice(("a.mkv", None)), "watched_seconds": seconds, "counted_seconds": seconds,
        "watched_by_hour": {at.strftime("%Y-%m-%dT%H"): seconds}, "length_ticks": None if kind == "maybe" else LONG,
        "ended_at": None if kind == "open" else end, "completed_at": end if kind == "seen" else None,
    })


def _world(rng: random.Random):
    """A few certain plays, and up to four in doubt: whether they were finished, whether they count at all."""
    kinds = [rng.choice(("seen", "seen", "given up")) for _ in range(rng.randrange(2, 9))]
    doubts = [rng.choice(("maybe", "maybe", "open", "out")) for _ in range(rng.randrange(1, 5))]
    plays = [_play(rng, n, kind) for n, kind in enumerate(kinds)]
    maybe, out = [], []
    for n, kind in enumerate(doubts, len(plays)):
        play = _play(rng, n, rng.choice(("seen", "given up", "maybe")) if kind == "out" else kind)
        plays.append(play)
        if not play.completed_at and (not play.length_ticks or not play.ended_at):
            maybe.append(play.session_key)
        if kind == "out":
            out.append(play.session_key)
    others = []
    for _ in range(rng.randrange(4)):
        at = rng.choice(DAYS)
        others.append(OtherPlay(f"film-{rng.randrange(5)}", at, at + HOUR, at + HOUR, watched_seconds=3600, may_have_ended=rng.random() < 0.5))
    titles = {f"film-{n}": Title(rng.choice((1970, 2000)), "fr", rng.choice(DAYS) - rng.randrange(40) * DAY, rng.choice((1, None)), False, name=f"Test Movie {n}",
                                 genre_ids=(27,) if n % 2 else (), christmas=n == 1, tmdb_id=n) for n in range(5)}
    titles["s"] = Title(1990, "en", DAYS[2], None, False, name="Test Series", is_series=True, genre_ids=(18,), christmas=False, tmdb_id=99)
    player = player_of(plays, now=NOW, titles=titles, others=Others(others))
    return player, maybe, out


def _every_answer(player, maybe: list[str], out: list[str]):
    """Each play in doubt finished or not, each title left out counted or not, each of the others' as well."""
    theirs = [n for n, play in enumerate(player.others.plays) if play.may_have_ended]
    for ended, counted, finished in product(product((True, False), repeat=len(maybe)), product((True, False), repeat=len(out)),
                                            product((True, False), repeat=len(theirs))):
        ends, counts, first = dict(zip(maybe, ended, strict=True)), dict(zip(out, counted, strict=True)), dict(zip(theirs, finished, strict=True))
        plays = []
        for play in player.plays:
            if not counts.get(play.session_key, True):
                continue
            play = play._replace(ended_at=play.ended_at or NOW, file_name=play.file_name or "as it was")
            if play.session_key in ends:
                play = play._replace(completed_at=play.ended_at) if ends[play.session_key] else play._replace(runtime_ticks=1)
            plays.append(play)
        yield replace(player, plays=plays, others=Others([
            play if first.get(n, True) else play._replace(completed_at=None) for n, play in enumerate(player.others.plays)
        ]))


def _found(rule: str, player) -> int:
    return most_steps(rule, player, NOW, Doubts()) or 0


@pytest.mark.parametrize("seed", range(80))
def test_no_combination_gives_more_than_the_four_readings(seed):
    rng = random.Random(seed)
    for _ in range(12):
        player, maybe, out = _world(rng)
        few, all_of_them = list(readings(player, out)), list(_every_answer(player, maybe, out))
        careful = Careful(player, Doubts(left_out=frozenset(out)))
        assert len(few) <= 4
        for rule in JUDGED:
            best = max(_found(rule, one) for one in few)
            assert best == max(_found(rule, one) for one in all_of_them), (rule, player.plays)
            # And what it takes is what is asked for, no less.
            if best:
                assert careful.may_give(rule, best, NOW)


def test_each_rule_is_put_to_the_question():
    """In some world, the doubt decides: the certain plays alone give less. Or the test above proves nothing."""
    moved = set()
    for seed in range(80):
        rng = random.Random(seed)
        for _ in range(12):
            player, maybe, out = _world(rng)
            certain = replace(player, plays=[play for play in player.plays if play.session_key not in {*maybe, *out}])
            moved |= {rule for rule in JUDGED if max(_found(rule, one) for one in readings(player, out)) > _found(rule, certain)}
    assert set(JUDGED) - moved == set()
