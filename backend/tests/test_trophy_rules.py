"""The contract of the trophy rules: a value and its dates that agree, and nothing written."""
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, time, timedelta

import pytest
from sqlalchemy import event, update

from models.playback_stats import PlaybackSession
from services.instance_time import INSTANCE_TIMEZONE_KEY
from services.portal.achievement_defs import ACHIEVEMENT_DEFS
from services.portal.achievements import check_all_achievements, seed_achievements
from services.portal.trophy_rules import (
    RULES,
    Inventory,
    Need,
    Others,
    Play,
    Player,
    Progress,
    load_player,
    rule_key,
)
from services.portal.trophy_rules._counters import COUNTERS
from services.portal.trophy_rules._others import OtherPlay
from services.portal.trophy_rules._player import Title
from services.settings import set_setting
from tests._trophy_account_helpers import make_accounts
from tests._trophy_history_helpers import EXCLUDED, insert_rows, make_history
from tests._trophy_inventory_helpers import HOUR, a_season, shelve
from tests._trophy_rule_helpers import a_play, dropped, player_of

NOON = datetime(2026, 3, 10, 12, tzinfo=UTC)
# A date to the day: the day is held once enough was watched.
DAY_RULES = {"streak_days"}
# Taken when a title counts as watched, when a play ends, and otherwise when one starts.
WATCHED_RULES = {
    "watch_movies", "watch_series", "rewatch_count", "secret_nostalgia", "speed_runner", "binge_session",
    "night_watch", "weekend_plays", "secret_early_bird", "secret_gourmet", "secret_dedication", "secret_newyear",
    "audio_languages", "original_languages", "subtitle_languages", "secret_bilingual", "genre_diversity", "genre_master",
    "secret_butterfly", "secret_4k", "secret_classic", "decades_watched", "secret_purist", "secret_late", "secret_triple",
    "secret_pilot", "secret_ghost", "secret_lonely", "secret_double",
    "secret_friday13", "secret_halloween", "secret_valentine", "secret_easter", "secret_christmas", "secret_summer",
}
END_RULES = {
    "marathon_hours", "secret_sunday", "total_watch_hours", "secret_bgNoise", "secret_ultramarathon", "secret_indecisive",
    "secret_no_life",
}
# Taken while a play runs: in the morning, or once somebody else has stayed long enough.
LATER_THAN_A_START = {"secret_allnight", "secret_sync"}
# Met, or nothing: what it asks for may be out of sight.
NEVER_NOUGHT = {"secret_total"}
LIBRARIES = {"lib-1": "movies", "lib-2": "shows"}
THRESHOLDS = {
    key: sorted({
        definition["threshold"] for definition in ACHIEVEMENT_DEFS
        if rule_key(definition["id"], definition["condition_type"]) == key
    })
    for key in RULES
}


@pytest.fixture
async def history(db_session):
    """Four players in Paris with a year of plays, and everything else an account can do."""
    await seed_achievements(db_session)
    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, "Europe/Paris")
    await set_setting(db_session, "stats.exclusions", EXCLUDED)
    ids = await make_history(db_session, seed=5, plays=600)
    await make_accounts(db_session, 5, ids)
    return ids


def _played_until(player: Player, limit: datetime, *, included: bool, moment: str = "started_at") -> Player:
    """The same player before ``limit``, the plays of that very ``moment`` kept or not. One not
    watched to the end by then had only been started."""
    def kept(plays):
        for play in plays:
            at = getattr(play, moment)
            if at and (at < limit or included and at == limit):
                yield play
            elif moment == "completed_at":
                yield play._replace(completed_at=None)
    return replace(player, plays=list(kept(player.plays)))


def test_a_value_is_its_number_of_steps():
    progress = Progress([NOON, NOON + timedelta(days=1), None])
    assert (progress.value, progress.toward(3), progress.met(3), progress.met(4)) == (3, 3, True, False)
    assert progress.reached(1) == NOON
    assert progress.reached(2) == NOON + timedelta(days=1)
    assert progress.reached(3) is None  # taken, on a day nothing kept
    assert progress.reached(4) is None


def test_a_tier_a_past_run_reached_stays_earned():
    run = [NOON + timedelta(days=day) for day in range(5)]
    progress = Progress(steps=[NOON + timedelta(days=90)], record=run)
    assert (progress.value, progress.toward(5), progress.toward(6)) == (1, 5, 1)
    assert progress.reached(3) == run[2]
    assert progress.reached(6) is None


def test_one_ordinary_film_gives_next_to_nothing():
    """The players of the reference do so much that they hold the easy trophies whatever these ask."""
    end = NOON + timedelta(hours=2)
    film = a_play(NOON, ended_at=end, completed_at=end, counted_seconds=7200, audio_language="fre")
    player = player_of(
        [film], libraries=LIBRARIES, inventory=Inventory(has_aged=True), counters=dict.fromkeys(COUNTERS, ()),
        titles={"item-1": Title(2000, "en", NOON - timedelta(days=90), None, removed=False, name="Test Movie")},
        others=Others([OtherPlay("item-9", NOON - timedelta(days=9), NOON - timedelta(days=9))]),
    )
    assert {key: progress.value for key, rule in RULES.items() if (progress := rule.read(player)) and progress.value} == {
        "watch_movies": 1, "audio_languages": 1, "original_languages": 1, "total_watch_hours": 2, "decades_watched": 1, "secret_first_play": 1,
        "secret_dedication": 1,
    }


@pytest.mark.parametrize("kind", ["Movie", "Episode", "TvChannel", "Recording", "MusicVideo", "Video", "Trailer", "Audio"])
def test_every_rule_answers_whatever_was_played(kind):
    """One that breaks gives nothing for good, and only the log says so: the others are still asked."""
    end = NOON + timedelta(minutes=30)
    started = a_play(NOON, item_type=kind, completed_at=None)
    plays = [started, started._replace(started_at=None), started._replace(ended_at=end), started._replace(ended_at=end, completed_at=end)]
    player = player_of(
        plays, libraries=LIBRARIES, inventory=Inventory(has_aged=True), counters=dict.fromkeys(COUNTERS, ()),
        others=Others([OtherPlay("item-1", NOON, end)]),
    )
    answers = {key: rule.read(player) for key, rule in RULES.items()}
    assert {key for key, answer in answers.items() if not isinstance(answer, Progress)} == NEVER_NOUGHT
    assert all(answers[key] is None for key in NEVER_NOUGHT)


def _every(gap: timedelta, count: int, **fields) -> list[Play]:
    """As many films, each started ``gap`` after the one before."""
    return [a_play(NOON + gap * n, **{"item_id": f"item-{n}", **fields}) for n in range(count)]


def _dropped(count: int) -> list[Play]:
    return [dropped(NOON + timedelta(minutes=2 * n), item_id=f"item-{n}") for n in range(count)]


def _heard(*items: str) -> list[Play]:
    return [a_play(NOON, item_id=item, audio_language=language) for item, language in zip(items, ("fre", "eng"), strict=True)]


@pytest.mark.parametrize(("key", "enough", "one_short"), [
    ("secret_nostalgia", _every(timedelta(days=180), 2, item_id="item-1"), _every(timedelta(days=179), 2, item_id="item-1")),
    ("secret_nostalgia", _every(timedelta(days=180), 2, item_id="item-1"), _every(timedelta(days=180), 2)),
    ("secret_bilingual", _heard("item-1", "item-1"), _heard("item-1", "item-2")),
    ("library_explorer", [a_play(NOON, library_id=known) for known in LIBRARIES], [a_play(NOON), a_play(NOON)]),
    ("secret_zapper", _every(timedelta(minutes=2.5), 5), _every(timedelta(minutes=2.6), 5)),
    ("rewatch_count", _every(timedelta(days=1), 5, item_id="item-1"), _every(timedelta(days=1), 4, item_id="item-1")),
    ("secret_indecisive", _dropped(10), _dropped(9)),
    ("genre_master", _every(timedelta(hours=1), 100, genres="Drama"), _every(timedelta(hours=1), 99, genres="Drama")),
])
def test_a_trophy_asks_for_just_that_much(key, enough, one_short):
    assert [
        RULES[key].read(player_of(plays, libraries=LIBRARIES)).value for plays in (enough, one_short)
    ] == [1, 0]


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["alice", "bob"])
async def test_the_date_of_a_threshold_is_when_the_plays_reach_it(db_session, history, name):
    """Cut the history at that date: the rule is met with the last play, and not without it."""
    player = await load_player(db_session, history[name], RULES, dated=True)
    # Whatever leaves a doubt in this history is set aside: the rules alone are looked at.
    player = replace(
        player, plays=player.dated, doubts={},
        others=replace(player.others, plays=player.others.dated),
    )
    dates = 0
    for key, rule in RULES.items():
        if not {Need.PLAYS} <= rule.needs:
            continue
        progress = rule.read(player)
        if progress is None:
            assert key in NEVER_NOUGHT
            continue
        for threshold in THRESHOLDS[key]:
            at = progress.reached(threshold)
            if at is None:
                continue
            dates += 1
            if moment := {**dict.fromkeys(END_RULES, "ended_at"), **dict.fromkeys(WATCHED_RULES, "completed_at")}.get(key):
                assert rule.read(_played_until(player, at, included=True, moment=moment)).met(threshold), (key, at)
                assert not rule.read(_played_until(player, at, included=False, moment=moment)).met(threshold), (key, at)
                continue
            limit = datetime.combine(at.astimezone(player.zone), time.max, player.zone) if key in DAY_RULES else at
            assert rule.read(_played_until(player, limit, included=True)).met(threshold), (key, threshold, at)
            if key not in DAY_RULES | LATER_THAN_A_START:
                assert not rule.read(_played_until(player, at, included=False)).met(threshold), (key, threshold, at)
    assert dates > 25


def test_a_rule_on_the_titles_says_what_it_reads_of_them():
    """Without it, a film whose year or language nobody knows would leave no doubt."""
    for key, rule in RULES.items():
        assert (rule.title_field in Title._fields) == (Need.TITLES in rule.needs), key


class _LocalStart:
    """The local start of a play, that tells ``note`` once a rule looks at it."""

    def __init__(self, moment: datetime | None, note: Callable[[], None]) -> None:
        self._moment, self._note = moment, note

    def __getattr__(self, name: str):
        self._note()
        return getattr(self._moment, name)


@pytest.mark.asyncio
async def test_a_rule_says_whether_it_reads_the_clock_of_the_instance(db_session, history, monkeypatch):
    """The trophies a time zone can give or take: one left out would keep what the wrong clock gave."""
    looked = set()

    def noted(player, name):
        if name == "zone":
            looked.add(key)
        return object.__getattribute__(player, name)

    def spied(plays):
        return [play._replace(local_start=_LocalStart(play.local_start, lambda: looked.add(key))) for play in plays]

    player = await load_player(db_session, history["alice"], RULES)
    podiums = [((2025 + n // 12, n % 12 + 1), 1) for n in range(12)]
    player = replace(player, plays=spied(player.plays), podiums=podiums)
    players = {key: replace(player) for key in RULES}  # one each: a player remembers the days
    monkeypatch.setattr(Player, "__getattribute__", noted)
    for key, rule in RULES.items():
        rule.judge(players[key])

    assert {key for key, rule in RULES.items() if rule.by_the_clock} == looked


@pytest.mark.asyncio
async def test_dates_change_no_value(db_session, history):
    for user_id in history.values():
        counted = await load_player(db_session, user_id, RULES)
        dated = await load_player(db_session, user_id, RULES, dated=True)
        for key, rule in RULES.items():
            values = [progress and progress.value for progress in (rule.read(counted), rule.read(dated))]
            assert values[0] == values[1], key
        for key in COUNTERS:
            moments = dated.counters[key]
            assert len(moments) == len(counted.counters[key]), key
            known = [moment for moment in moments if moment]
            assert moments == sorted(known) + [None] * (len(moments) - len(known)), key


@contextmanager
def _statements(db):
    """What is sent to the database meanwhile."""
    sent: list[str] = []

    def note(_conn, _cursor, statement, *_rest):
        sent.append(statement)

    event.listen(db.get_bind(), "before_cursor_execute", note)
    try:
        yield sent
    finally:
        event.remove(db.get_bind(), "before_cursor_execute", note)


@pytest.mark.asyncio
async def test_a_check_reads_the_plays_once_and_the_level_at_the_turn_of_veteran(db_session, history):
    with _statements(db_session) as sent:
        await check_all_achievements(db_session, history["alice"])
    assert sum("FROM playback_sessions" in statement for statement in sent) == 5
    assert sum(statement.split()[:4] == ["SELECT", "user_profiles.level", "FROM", "user_profiles"] for statement in sent) == 1


@pytest.mark.asyncio
async def test_a_player_is_read_once_and_nothing_is_written(db_session, history):
    with _statements(db_session) as statements:
        player = await load_player(db_session, history["alice"], RULES, dated=True)
        for rule in RULES.values():
            rule.read(player)

    assert {statement.split()[0] for statement in statements} == {"SELECT"}
    # The player's plays and those of the others; the titles, in the index, removed and on the shelves,
    # look up which ones the player played; whose plays are whose; and what is left to compare with the XP already paid.
    assert sum("FROM playback_sessions" in statement for statement in statements) == 7


@pytest.mark.asyncio
async def test_what_is_held_costs_no_reading(db_session, history):
    """Only the rules a trophy still depends on have their data loaded."""
    player = await load_player(db_session, history["alice"], {"watch_movies": None})
    assert player.plays and not player.others.plays and not player.titles and not player.counters


@pytest.mark.asyncio
async def test_a_rule_asked_alone_answers_as_among_all_the_others(db_session, history):
    """It says all it needs: what it forgets is not read once the rules that asked for it are earned."""
    everything = await load_player(db_session, history["alice"], RULES)
    for key, rule in RULES.items():
        alone = await load_player(db_session, history["alice"], {key})
        assert rule.read(alone) == rule.read(everything), key
    # The plays of the whole instance are read at each check: no more of them than their moments, when it does.
    watched = (await load_player(db_session, history["alice"], {"secret_ghost"})).others.plays
    assert len(watched) == len(everything.others.plays) and not any(play.item_id for play in watched)


@pytest.mark.asyncio
async def test_a_title_left_out_of_the_statistics_reaches_no_rule(db_session, history):
    """Neither hers nor those of the others, and no music of theirs: that is nobody watching."""
    async def names() -> tuple[set[str], int]:
        player = await load_player(db_session, history["alice"], RULES)
        return {play.item_name for play in player.plays}, len(player.others.plays)

    kept, others = await names()
    assert kept and not any(name == "Test Intro" or "jingle" in name.lower() for name in kept)
    await set_setting(db_session, "stats.exclusions", "[]")
    everything, all_others = await names()
    left_out = everything - kept
    assert left_out and all(name == "Test Intro" or "jingle" in name.lower() for name in left_out)
    assert all_others > others
    await db_session.execute(update(PlaybackSession).values(item_type="Audio"))
    await db_session.commit()
    assert (await names())[1] == 0


@pytest.mark.asyncio
async def test_an_undated_play_comes_last_and_still_counts(db_session, history):
    await db_session.execute(
        update(PlaybackSession).where(PlaybackSession.session_key == "play-7").values(started_at=None)
    )
    await db_session.commit()
    plays = (await load_player(db_session, history["alice"], RULES)).plays
    moments = [play.started_at for play in plays]
    dated = [moment for moment in moments if moment]
    assert len(dated) < len(plays)
    assert moments == sorted(dated) + [None] * (len(plays) - len(dated))


def test_the_titles_watched_to_the_end_come_in_the_order_they_ended():
    late, early = NOON + timedelta(days=2), NOON
    player = player_of([
        a_play(NOON - timedelta(days=5), item_id="item-1", completed_at=late),
        dropped(NOON - timedelta(days=4), item_id="item-2"),
        a_play(NOON - timedelta(days=3), item_id="item-3", completed_at=early),
    ])
    assert [play.item_id for play in player.finished] == ["item-3", "item-1"]


def test_the_trophies_earned_by_holding_others():
    later = NOON + timedelta(days=1)
    held = {"secret_4k": later, "movie_buff_1": NOON, "photogenic_1": later}
    player = player_of([], held=held, required={"movie_buff_1", "secret_4k", "secret_ultimate_collector"})
    assert RULES["achievements_unlocked"].read(player).steps == [NOON, later, later]
    assert RULES["meta_master_watching"].read(player).steps == [NOON, later]
    ultimate = RULES["secret_ultimate_collector"].read(player)
    assert (ultimate.value, ultimate.reached(1)) == (1, later)
    # One unlocked nobody knows when could be the first of all, or the last, for those that count it.
    unknown = replace(player, held={**held, "photogenic_1": None})
    assert RULES["achievements_unlocked"].read(unknown).steps == [None] * 3
    assert RULES["secret_ultimate_collector"].read(unknown).steps == (later,)
    assert RULES["meta_master_watching"].read(unknown).steps == [NOON, later]
    asked_and_unknown = replace(player, held={**held, "secret_4k": None})
    assert RULES["secret_ultimate_collector"].read(asked_and_unknown).steps == (None,)
    # Three held, two of them asked for, and a third one missing.
    one_missing = replace(player, required={*player.required, "movie_buff_2"})
    assert RULES["secret_ultimate_collector"].read(one_missing).value == 0


@pytest.mark.asyncio
async def test_the_check_stores_what_the_rules_answer(db_session, history):
    """The simulation a recalculation needs and the check give the same trophies."""
    player = await load_player(db_session, history["bob"], RULES)
    direct = {
        definition["id"] for definition in ACHIEVEMENT_DEFS
        if (key := rule_key(definition["id"], definition["condition_type"]))
        and not RULES[key].at_its_turn and RULES[key].needs
        and (progress := RULES[key].read(player)) and progress.met(definition["threshold"])
    }
    unlocked = {unlock["achievement_id"] for unlock in await check_all_achievements(db_session, history["bob"])}
    assert direct and direct == {trophy for trophy in unlocked if not trophy.startswith(("veteran", "meta", "collector"))}


@pytest.mark.asyncio
async def test_trophies_given_together_are_announced_in_the_same_order_as_ever(db_session, history):
    """The bell and the level reached follow it, and it owes nothing to the file a rule lives in."""
    condition = {definition["id"]: definition["condition_type"] for definition in ACHIEVEMENT_DEFS}
    # An evening for a whole season, which her history lacks.
    season = a_season(1, 2, 3)
    await shelve(db_session, *season)
    await insert_rows(db_session, PlaybackSession, [
        {"session_key": f"season-{n}", "user_id": "emby-alice", "user_name": "alice", "item_id": title.item_id, "item_name": title.name,
         "item_type": "Episode", "series_id": title.series_id, "series_name": title.series_key, "season_number": 1, "episode_number": n + 1,
         "started_at": NOON + n * HOUR, "ended_at": NOON + (n + 1) * HOUR, "completed_at": NOON + (n + 1) * HOUR, "is_active": False}
        for n, title in enumerate(season)
    ])
    await db_session.commit()
    unlocks = await check_all_achievements(db_session, history["alice"])
    assert list(dict.fromkeys(condition[unlock["achievement_id"]] for unlock in unlocks)) == [
        "watch_movies", "watch_series", "audio_languages", "original_languages", "subtitle_languages",
        "rewatch_count", "genre_diversity", "requests_created", "season_binge", "library_explorer",
        "night_watch", "marathon_hours", "secret_early_bird", "secret_indecisive", "secret_ghost",
        "secret_sunday", "secret_butterfly", "streak_days", "leaderboard_top10", "leaderboard_top5",
        "leaderboard_top3", "leaderboard_first", "profile_level", "member_years", "tickets_created",
        "total_watch_hours", "requests_approved", "events_created", "surprise_used", "series_completed",
        "decades_watched", "lists_public_created", "lists_max_items", "secret_first_play", "secret_classic",
        "secret_nostalgia", "secret_bilingual", "secret_bgNoise", "secret_zapper", "secret_sync",
        "secret_no_life", "secret_pilot", "secret_pipi", "secret_late",
    ]
