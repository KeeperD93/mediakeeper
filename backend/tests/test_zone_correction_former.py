"""The correction takes back what the hour gave wrongly, never what the rule of the time gave on the saved clock."""
from datetime import datetime, timedelta

import pytest

from models.playback_stats import PlaybackPauseEvent
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from services.portal.achievements import seed_achievements
from services.portal.zone_correction import simulate_zone_correction
from services.settings import set_setting
from tests._zone_correction_helpers import at, freeze, hold, play, player, save_zone

HOUR = 3600
Plays = list[tuple[datetime, dict]]


@pytest.fixture(autouse=True)
def _mid_month(monkeypatch):
    freeze(monkeypatch)


def _films(*started: datetime, **fields) -> Plays:
    return [(moment, {"item_id": f"film-{moment.timestamp()}", **fields}) for moment in started]


def _given_up(*started: datetime, **fields) -> Plays:
    return _films(*started, completed_at=None, **fields)


def _hourly(first: datetime, count: int) -> list[datetime]:
    return [first + timedelta(hours=n) for n in range(count)]


def _episode(number: int, started: datetime, item_id: str) -> Plays:
    return [(started, {
        "item_id": item_id, "item_type": "Episode", "series_name": "Test Series", "season_number": 1, "episode_number": number,
    })]


def _days_of_eight_hours(in_paris_too: int, in_utc_only: int) -> Plays:
    """In winter, one day out of two. The last hour of some is already the day after in Paris."""
    winters = [day for n in range(0, 760, 2) if (day := at(2023, 11, 1) + timedelta(days=n)).month in (11, 12, 1, 2)]
    whole, cut = winters[:in_paris_too], winters[in_paris_too:in_paris_too + in_utc_only]
    return [
        *_films(*(day + timedelta(hours=10) for day in whole), seconds=8 * HOUR),
        *_films(*(day + timedelta(hours=10) for day in cut), seconds=7 * HOUR),
        *_films(*(day + timedelta(hours=23) for day in cut), seconds=HOUR),
    ]


# Paris is UTC+1 in winter, UTC+2 in summer. In each case today's rule only holds in UTC; in Paris the
# former one does, on a title given up, at another hour, or counted another way.
STAYS = {
    "speed_runner_1": _films(*_hourly(at(2026, 1, 10, 10), 4), at(2026, 1, 10, 23, 30)) + _given_up(at(2026, 1, 10, 18)),
    "weekend_warrior_1": _films(*_hourly(at(2026, 1, 10, 8), 9), at(2026, 1, 11, 23, 30)) + _given_up(at(2026, 1, 11, 9)),
    "all_nighter_1": _films(at(2026, 1, 10, 4, 30)) + _given_up(at(2026, 1, 12, 1)),
    # Two versions of the ninth episode were two episodes.
    "absolute_binge_1": [
        *(play for n in range(1, 10) for play in _episode(n, at(2026, 1, 10, 9 + n), f"episode-{n}")),
        *_episode(9, at(2026, 1, 10, 20), "episode-9-again"), *_episode(10, at(2026, 1, 10, 23, 30), "episode-10"),
    ],
    # From half past midnight: launched in the first hour of the year, not playing at midnight.
    "secret_newyear": _films(at(2025, 12, 31, 23, 30), seconds=HOUR),
    "secret_lonely": _films(at(2026, 1, 1, 1, 30)),
    "secret_ghost": _films(at(2026, 1, 10, 4, 30)) + _given_up(at(2026, 1, 12, 1)),
    # Two films of the saga that day in Paris, and another one.
    "secret_triple": _films(at(2026, 1, 10, 12), at(2026, 1, 10, 15), at(2026, 1, 10, 23, 30)) + _given_up(at(2026, 1, 10, 18)),
    # Ten short titles on the 10th in Paris, the first of them finished.
    "secret_indecisive": _films(at(2026, 1, 9, 23, 10)) + _given_up(*_hourly(at(2026, 1, 10, 12), 9), at(2026, 1, 10, 23, 30)),
    # The hours after midnight in Paris counted for the evening they began in.
    "secret_sunday": _films(at(2026, 1, 11, 18), seconds=6 * HOUR),
    "marathoner_1": _films(at(2026, 1, 10, 16), seconds=8 * HOUR),
    # Fifty days were enough.
    "marathoner_5": _days_of_eight_hours(60, 40),
    # The second night is one of Paris, with a pause of ten minutes nobody minded, and half of it is a
    # title the admin left out since.
    "secret_allnight": _films(at(2026, 1, 10, 22), seconds=8 * HOUR) + [
        (at(2026, 1, 20, 21), {"item_id": "paused", "seconds": 4 * HOUR}),
        (at(2026, 1, 21, 1), {"item_id": "left-out", "item_name": "Test Intro", "seconds": 4 * HOUR}),
    ],
    "secret_friday13": _films(at(2026, 3, 13, 23, 30), genres="Horror") + _given_up(at(2026, 3, 13, 12), genres="Horror", item_type="Episode"),
    "secret_summer": _films(at(2025, 9, 22, 23), genres="Action") + _given_up(at(2025, 7, 10, 12), genres="Action", item_type="Episode"),
    # A year in a row was enough.
    "secret_dedication": _films(at(2022, 12, 31, 23, 30), *(at(2023, 1, 1, 12) + timedelta(days=n) for n in range(999))),
}


async def _alice_holding(db, trophy: str, plays: Plays) -> dict:
    await seed_achievements(db)
    await save_zone(db)
    await set_setting(db, "stats.exclusions", '[{"mode": "exact", "value": "Test Intro"}]')
    alice = await player(db, "alice")
    play(db, "bob", at(2025, 11, 1, 12), item_id="somebody-else")
    for started, fields in plays:
        play(db, "alice", started, **fields)
        # The film given up is of no saga.
        if fields.get("completed_at", started) and trophy == "secret_triple":
            db.add(EmbyTmdbIndex(
                emby_item_id=fields["item_id"], tmdb_id=1, media_type="movie", title="Test Movie", collection_id=7, enriched_at=started,
            ))
        if fields["item_id"] == "paused":
            db.add(PlaybackPauseEvent(
                session_key="paused", user_id="emby-alice", user_name="alice", item_id="paused", item_name="Test Movie", item_type="Movie",
                pause_started_at=started + timedelta(hours=2), resumed_at=started + timedelta(hours=2, minutes=10), duration_seconds=600,
            ))
    await hold(db, alice, trophy)
    summary = await simulate_zone_correction(db)
    return {
        "taken": [removal["achievement_id"] for removal in summary["removals"]],
        "elsewhere": [kept["achievement_id"] for kept in summary["kept_nowhere"]], "failed": summary["players_failed"],
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("trophy", STAYS)
async def test_what_the_former_rule_gives_on_the_saved_clock_stays(db_session, trophy):
    assert await _alice_holding(db_session, trophy, STAYS[trophy]) == {"taken": [], "elsewhere": [], "failed": 0}


@pytest.mark.asyncio
@pytest.mark.parametrize(("trophy", "plays"), [
    # Given up at half past five in UTC: the hour alone gave it, whatever the rule asks since.
    ("secret_early_bird", _given_up(at(2026, 1, 5, 5, 30))),
    # Summer was July and August, and is over in Paris; that film was never finished either.
    ("secret_summer", _given_up(at(2025, 8, 31, 23), genres="Action")),
    # The ghost came between one and four: not at half past, when this film was given up in Paris.
    ("secret_ghost", _films(at(2026, 1, 10, 4, 30)) + _given_up(at(2026, 1, 12, 3, 30))),
    # Twenty-six started that weekend in UTC, twenty-two in Paris: twenty are enough today, once finished.
    ("weekend_warrior_2", _given_up(*(at(2026, 1, 10, 6) + timedelta(hours=n) for n in range(22)), *(at(2026, 1, 11, 23) + timedelta(minutes=n) for n in range(4)))),
    # Fifty days in UTC, forty in Paris.
    ("marathoner_5", _days_of_eight_hours(40, 10)),
    # A pause of ten minutes was no matter, and this night is one in UTC only.
    ("secret_allnight", [(at(2026, 1, 20, 22), {"item_id": "paused", "seconds": 8 * HOUR})]),
])
async def test_what_the_former_rule_gave_in_utc_only_is_taken_back(db_session, trophy, plays):
    assert await _alice_holding(db_session, trophy, plays) == {"taken": [trophy], "elsewhere": [], "failed": 0}


@pytest.mark.asyncio
@pytest.mark.parametrize("finished", [True, False])
async def test_the_former_rule_only_knew_a_genre_by_its_name(db_session, finished):
    """Finished on that Friday in Paris, a horror movie by its number earns it today; given up, it never did."""
    for item_id in ("film-utc", "film-paris"):
        db_session.add(EmbyTmdbIndex(
            emby_item_id=item_id, tmdb_id=1, media_type="movie", title="Test Movie", enriched_at=at(2026, 1, 1), genre_ids=[27],
        ))
    in_paris = at(2026, 3, 13, 12)
    plays = [
        (at(2026, 3, 13, 23, 30), {"item_id": "film-utc", "genres": "ホラー"}),
        (in_paris, {"item_id": "film-paris", "genres": "ホラー", "completed_at": in_paris if finished else None}),
    ]
    taken = [] if finished else ["secret_friday13"]
    assert await _alice_holding(db_session, "secret_friday13", plays) == {"taken": taken, "elsewhere": [], "failed": 0}
