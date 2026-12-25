"""The dates a recalculation will write for good: the true ones, and none where nothing tells."""
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select, update

from constants.requests import REQUEST_APPROVED, REQUEST_AVAILABLE, REQUEST_PENDING
from core.datetimes import to_utc
from models.portal.chat import ChatMessage, ChatRoom
from models.portal.event import MKEvent, MKEventInvitation
from models.portal.profile import UserProfile
from models.portal.request import MediaRequest
from models.portal.social import (
    PRIVACY_PRIVATE,
    PRIVACY_PUBLIC_READONLY,
    UserList,
    UserListHistory,
)
from models.portal.xp_ledger import XpLedger
from services.portal.lists import create_list, delete_list, update_list
from services.portal.lists_items import add_items, remove_items
from services.portal.mk_events_crud import update_event
from services.portal.requests_status import delete_request
from services.portal.trophy_rules import RULES, load_player
from services.portal.trophy_rules._others import OtherPlay, Others
from services.portal.trophy_rules._player import Title
from services.portal.xp import level_from_xp, xp_for_level
from services.watch_hours import spread_over_hours
from tests._portal_profile_helpers import make_portal_user
from tests._trophy_rule_helpers import a_play, player_of

NOON = datetime(2026, 3, 10, 12, tzinfo=UTC)
DAY = timedelta(days=1)


async def _read(db, user_id: int, key: str):
    return RULES[key].read(await load_player(db, user_id, [key], dated=True))


def _hours(key: str, *plays: tuple[int, int, int]):
    """``(first hour, last hour or None, hours counted)`` per play, from noon."""
    return RULES[key].read(player_of([
        a_play(
            NOON + timedelta(hours=start), item_id=f"item-{start}", counted_seconds=counted * 3600,
            watched_by_hour=spread_over_hours(NOON + timedelta(hours=start), counted * 3600),
            ended_at=None if end is None else NOON + timedelta(hours=end),
        ) for start, end, counted in plays
    ]))


def test_the_hours_count_when_each_play_ends():
    """One left open for three days on the television, others meanwhile on the phone."""
    hours = _hours("total_watch_hours", (0, 72, 6), (8, 10, 2), (11, 13, 2))
    assert [hours.reached(n) for n in (1, 2, 3, 4, 5, 10)] == [
        NOON + timedelta(hours=end) for end in (10, 10, 13, 13, 72, 72)
    ]
    assert _hours("marathon_hours", (0, 11, 7), (1, 3, 2), (4, 5, 1)).reached(1) == NOON + timedelta(hours=11)


def test_a_play_that_never_closed_leaves_no_date_after_its_start():
    hours = _hours("total_watch_hours", (0, 2, 2), (3, None, 1), (4, 6, 2))
    assert (hours.value, [hours.reached(n) for n in (1, 2, 3, 5)]) == (5, [NOON + timedelta(hours=2)] * 2 + [None] * 2)


@pytest.mark.parametrize(("key", "plays"), [
    ("secret_allnight", [(9, 13, 4), (13, None, 0), (17, 19, 2)]),  # from 21:00 to 07:00
    ("secret_allnight", [(5.95, None, 0), (10.02, 19, 9)]),  # it alone leads to ten o'clock
    ("secret_no_life", [(0, 21, 21), (22, None, 0)]),
    ("secret_no_life", [(0, 5, 5), (6, None, 0), (11, 26, 15)]),
])
def test_a_play_that_never_closed_holds_no_exploit(key, plays):
    """Its time is not all there: the check that follows its end will tell."""
    assert _hours(key, *plays).value == 0
    closed = _hours(key, *[(start, start + 4 if end is None else end, counted or 4) for start, end, counted in plays])
    assert closed.reached(1) is not None


def test_an_exploit_the_closed_plays_hold_alone_is_dated():
    assert _hours("secret_allnight", (5, None, 0), (9, 13, 4), (13, 19, 6)).reached(1) == NOON + timedelta(hours=18)
    assert _hours("secret_no_life", (0, 20, 20), (21, 25, 4), (26, None, 0)).reached(1) == NOON + timedelta(hours=25)


def test_plays_side_by_side_count_when_each_of_them_ends():
    """The short one ends first, and the day is only full with the long one."""
    side_by_side = _hours("secret_no_life", (0, 25, 20), (1, 5, 4))
    assert (side_by_side.value, side_by_side.reached(1)) == (1, NOON + timedelta(hours=25))


@pytest.mark.parametrize("zone", [UTC, ZoneInfo("Europe/Paris")])
def test_a_run_is_dated_by_the_first_one_that_got_that_far(zone):
    """Five days in a row in March, then three up to today, whether a zone was chosen or not."""
    days = [NOON + DAY * n for n in (*range(5), 60, 61, 62)]
    plays = [
        a_play(at, item_id=f"item-{n}", watched_by_hour={at.strftime("%Y-%m-%dT%H"): 3600}, watched_seconds=3600)
        for n, at in enumerate(days)
    ]
    run = RULES["streak_days"].read(player_of(plays, zone, now=days[-1] + timedelta(hours=1)))
    assert (run.value, [run.reached(length) for length in (1, 2, 3)]) == (3, days[:3])


def test_a_play_without_a_start_leaves_no_date_at_all():
    plays = [a_play(NOON + DAY * n, item_id=f"item-{n}") for n in range(3)]
    movies = RULES["watch_movies"]
    assert movies.read(player_of(plays)).reached(1) == NOON
    with_one_more = movies.read(player_of([*plays, a_play(None, item_id="item-9", completed_at=NOON + DAY * 9)]))
    assert (with_one_more.value, with_one_more.reached(1), with_one_more.reached(4)) == (4, None, None)


@pytest.mark.parametrize("lost", ["given to another title", "never known", "not asked yet"])
@pytest.mark.parametrize("played", [
    {"item_type": "Movie"},
    {"item_type": "Episode", "session_key": "js_1", "series_name": "Test Show"},  # an import names the series
])
def test_a_title_nobody_knows_any_more_leaves_no_date_after_it(lost, played):
    """It may have been the first classic of all: the trophy was given on what was known then."""
    plays = [a_play(NOON + DAY * n, item_id=f"item-{n}", audio_language="fre", **played) for n in range(3)]
    bob = Others([OtherPlay("item-9", NOON, NOON)])
    episodes = played["item_type"] == "Episode"

    def dates(key: str, first: Title, gone: str | None = None) -> list:
        titles = {"item-0": first, "item-1": first, "item-2": first._replace(production_year=1950)}
        if gone and lost == "never known":
            del titles[gone]
        elif gone:
            unsaid = {"production_year": None, "original_language": None, "date_created": None}
            titles[gone] = titles[gone]._replace(
                **{"removed": True, "name": "Another Title"} if lost == "given to another title" else unsaid,
            )
        return list(RULES[key].read(player_of(plays, others=bob, titles=titles)).steps)

    old = Title(1960, "fr", NOON - DAY * 400, None, removed=False, name="Test Show" if episodes else "Test Movie", is_series=episodes)
    new = old._replace(date_created=NOON)
    # No episode is a classic, whose text names a movie, and an imported one proves no pilot.
    for key, first in (("secret_late", old),) if episodes else (
        ("secret_classic", old), ("secret_late", old), ("secret_pilot", new),
    ):
        assert dates(key, first) == [NOON]
        assert dates(key, first, "item-1") == [NOON]
        assert dates(key, first, "item-0") == [None]
    assert dates("decades_watched", old) == [NOON, NOON + DAY * 2]
    assert dates("decades_watched", old, "item-1") == [NOON, None]
    assert dates("secret_purist", old, "item-0") == [None, None]


@pytest.mark.parametrize(("key", "read"), [
    ("secret_classic", "production_year"), ("decades_watched", "production_year"), ("secret_purist", "original_language"),
    ("secret_late", "date_created"), ("secret_pilot", "date_created"),
])
@pytest.mark.parametrize("unknown", ["production_year", "original_language", "date_created"])
def test_a_rule_doubts_a_film_for_the_one_thing_it_reads_of_it(key, read, unknown):
    full = Title(1960, "fr", NOON - DAY * (0 if key == "secret_pilot" else 400), None, removed=False, name="Test Movie")
    plays = [a_play(NOON + DAY * n, item_id=f"item-{n}", audio_language="fre") for n in range(2)]
    bob = Others([OtherPlay("item-9", NOON, NOON)])
    titles = {"item-0": full._replace(**{unknown: None}), "item-1": full}
    first, *_ = RULES[key].read(player_of(plays, others=bob, titles=titles)).steps
    assert first == (None if unknown == read else NOON)


@pytest.mark.parametrize(("key", "added"), [("secret_late", NOON - DAY * 900), ("secret_pilot", NOON - DAY)])
def test_a_film_the_server_recreated_leaves_no_date(key, added):
    """Its folder was renamed two days after it was played, and it now looks added that day."""
    later = NOON + DAY * 60
    plays = [a_play(NOON), a_play(later, item_id="item-2")]
    bob = Others([OtherPlay("item-9", NOON, NOON)])

    def dates(first_added: datetime) -> list:
        titles = {
            "item-1": Title(None, None, first_added, None, removed=False, name="Test Movie"),
            "item-2": Title(None, None, added + DAY * 60, None, removed=False, name="Test Movie"),
        }
        return list(RULES[key].read(player_of(plays, others=bob, titles=titles)).steps)

    assert dates(added) == [NOON]
    assert dates(NOON + DAY * 2) == [None]


@pytest.mark.parametrize("key", ["secret_ghost", "secret_lonely", "secret_pilot"])
def test_what_came_before_anybody_else_has_no_date(key):
    """Given the day somebody else played for the first time, on a night when nobody did."""
    night = datetime(2026, 1, 1, 0, 30, tzinfo=UTC)
    play = a_play(night, ended_at=night + timedelta(hours=1), completed_at=night + timedelta(hours=1))
    titles = {"item-1": Title(2025, "fr", night - DAY, None, removed=False, name="Test Movie")}

    def dates(somebody_since: datetime) -> list:
        others = Others([OtherPlay("item-9", since, since) for since in (somebody_since, night + DAY * 90)])
        return list(RULES[key].read(player_of([play], others=others, titles=titles)).steps)

    assert dates(night - DAY) == [play.completed_at]
    assert dates(night + DAY) == [None]


def test_nothing_says_which_libraries_there_were():
    explorer = RULES["library_explorer"].read(player_of([a_play(NOON)], libraries={"lib-1": "movies"}))
    assert explorer.steps == (None,)


def test_each_year_of_membership_is_dated_by_its_anniversary():
    member = player_of([], joined_at=NOON, now=NOON + DAY * 800)
    assert RULES["member_years"].read(member).steps == [NOON + DAY * 365, NOON + DAY * 730]


@pytest.mark.asyncio
async def test_a_level_is_dated_by_the_gain_that_reached_it(db_session):
    alice, _ = await make_portal_user(db_session, username="alice")
    db_session.add_all([
        XpLedger(user_id=alice.id, action="watch_movie", reference=f"test-{n}", xp=xp, created_at=NOON + DAY * n)
        for n, xp in enumerate((10, xp_for_level(3), xp_for_level(5)))
    ])

    async def veteran(total: int):
        await db_session.execute(update(UserProfile).values(xp=total, level=level_from_xp(total)))
        await db_session.commit()
        return await _read(db_session, alice.id, "profile_level")

    explained = 10 + xp_for_level(3) + xp_for_level(5)
    dated = await veteran(explained)
    assert [dated.reached(level) for level in (2, 3, 4, 5)] == [NOON + DAY, NOON + DAY, NOON + DAY * 2, NOON + DAY * 2]
    # XP from before the ledger: it brought some of the levels, and nothing says when.
    older = await veteran(explained + xp_for_level(10))
    assert older.value >= 10 and not any(older.steps)


@pytest.mark.asyncio
async def test_a_request_is_dated_by_its_acceptance_only_when_it_is_known(db_session):
    alice, _ = await make_portal_user(db_session, username="alice")

    def request(n: int, status: str, **fields) -> MediaRequest:
        return MediaRequest(
            user_id=alice.id, tmdb_id=n, media_type="movie", title="Test Movie", status=status,
            created_at=NOON + DAY * n, **fields,
        )

    db_session.add_all([request(1, REQUEST_AVAILABLE, auto_approved=True), request(0, REQUEST_PENDING)])
    await db_session.commit()
    assert (await _read(db_session, alice.id, "requests_approved")).steps == [NOON + DAY]
    assert (await _read(db_session, alice.id, "requests_created")).steps == [NOON, NOON + DAY]

    # Accepted by hand, some day after it was made: before or after the first one, nobody knows.
    db_session.add(request(2, REQUEST_APPROVED))
    await db_session.commit()
    assert (await _read(db_session, alice.id, "requests_approved")).steps == [None, None]


@pytest.mark.asyncio
async def test_a_request_deleted_for_good_leaves_the_others_without_a_date(db_session):
    """It was the first one, and only the XP it gave says there ever was one."""
    alice, _ = await make_portal_user(db_session, username="alice")
    bob, _ = await make_portal_user(db_session, username="bob")
    asked = [
        MediaRequest(
            user_id=user.id, tmdb_id=n, media_type="movie", title="Test Movie", status=REQUEST_AVAILABLE,
            auto_approved=True, created_at=NOON + DAY * n,
        ) for n, user in enumerate((alice, alice, bob))
    ]
    db_session.add_all(asked)
    await db_session.flush()
    db_session.add_all([
        XpLedger(user_id=request.user_id, action="request_created", reference=str(request.id), xp=5) for request in asked
    ])
    await db_session.commit()
    keys = ("requests_created", "requests_approved")
    assert [(await _read(db_session, alice.id, key)).steps for key in keys] == [[NOON, NOON + DAY]] * 2

    await delete_request(db_session, asked[0].id)
    assert [(await _read(db_session, alice.id, key)).steps for key in keys] == [[None]] * 2
    assert [(await _read(db_session, bob.id, key)).steps for key in keys] == [[NOON + DAY * 2]] * 2


@pytest.mark.asyncio
async def test_an_evening_moved_after_its_guests_came_is_not_dated(db_session):
    host, _ = await make_portal_user(db_session, username="alice")
    guest, _ = await make_portal_user(db_session, username="bob")
    evening = MKEvent(
        creator_user_id=host.id, title="Test evening", tmdb_ids=[], scheduled_at=NOON,
        room_opened_at=NOON - timedelta(minutes=15),
    )
    db_session.add(evening)
    await db_session.flush()
    db_session.add(MKEventInvitation(event_id=evening.id, user_id=guest.id, status="accepted", seat_index=0))
    await db_session.commit()
    assert (await _read(db_session, host.id, "events_created")).steps == [NOON - timedelta(minutes=15)]

    moved = await update_event(db_session, evening.id, host.id, scheduled_at=datetime.now(UTC) + DAY)
    assert "error" not in moved
    assert (await _read(db_session, host.id, "events_created")).steps == [None]


@pytest.mark.asyncio
async def test_the_chat_is_not_dated(db_session):
    """Its messages are erased with time: the first one left is not the first one sent."""
    alice, _ = await make_portal_user(db_session, username="alice")
    db_session.add(ChatRoom(id=1, type="general", name="Test room"))
    await db_session.flush()
    db_session.add(ChatMessage(room_id=1, user_id=alice.id, content="Hello"))
    await db_session.commit()
    assert (await _read(db_session, alice.id, "chat_messages")).steps == [None]


async def _a_day_goes_by(db) -> None:
    """Everything logged so far moves a day back."""
    for entry in (await db.execute(select(UserListHistory))).scalars():
        entry.created_at = to_utc(entry.created_at) - DAY
    await db.commit()


def _days_ago(progress) -> list[int | None]:
    return [moment and round((datetime.now(UTC) - moment) / DAY) for moment in progress.steps]


@pytest.mark.asyncio
async def test_lists_are_dated_by_what_they_went_through(db_session):
    alice, _ = await make_portal_user(db_session, username="alice")
    films = [{"tmdb_id": n, "media_type": "movie", "title": "Test Movie"} for n in range(1, 4)]
    kept = (await create_list(db_session, alice.id, {"name": "Test List", "privacy": PRIVACY_PRIVATE}))["id"]
    await _a_day_goes_by(db_session)
    gone = (await create_list(db_session, alice.id, {"name": "Gone", "privacy": PRIVACY_PUBLIC_READONLY}))["id"]
    await add_items(db_session, kept, alice.id, films[:2])
    await _a_day_goes_by(db_session)
    await delete_list(db_session, gone, alice.id)
    await remove_items(db_session, kept, alice.id, items=films[:1])
    await _a_day_goes_by(db_session)
    await update_list(db_session, kept, alice.id, {"privacy": PRIVACY_PUBLIC_READONLY})
    await add_items(db_session, kept, alice.id, films[2:])

    # One shared list today, but the first ever was the one deleted since. Two items today, held
    # by then as well.
    assert _days_ago(await _read(db_session, alice.id, "lists_public_created")) == [2]
    assert _days_ago(await _read(db_session, alice.id, "lists_max_items")) == [2, 2]


@pytest.mark.asyncio
@pytest.mark.parametrize("trouble", ["older than its log", "changed behind it"])
async def test_a_list_its_log_does_not_explain_is_not_dated(db_session, trouble):
    alice, _ = await make_portal_user(db_session, username="alice")
    if trouble == "older than its log":
        db_session.add(UserList(user_id=alice.id, name="Test List", privacy=PRIVACY_PUBLIC_READONLY))
    else:
        await create_list(db_session, alice.id, {"name": "Test List", "privacy": PRIVACY_PRIVATE})
        await db_session.execute(update(UserList).values(privacy=PRIVACY_PUBLIC_READONLY))
    await db_session.commit()
    assert (await _read(db_session, alice.id, "lists_public_created")).steps == [None]
    # One the log explains is no better: it says when it was shared, not that it was the first.
    await create_list(db_session, alice.id, {"name": "Another List", "privacy": PRIVACY_PUBLIC_READONLY})
    assert (await _read(db_session, alice.id, "lists_public_created")).steps == [None, None]
