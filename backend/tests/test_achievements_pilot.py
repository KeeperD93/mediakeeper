"""The first viewer of a title freshly added, through the real check."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import update

from constants.playback import TICKS_PER_SECOND
from models.playback_stats import PlaybackSession
from services.portal.achievements import (
    check_all_achievements,
    seed_achievements,
)
from services.portal.trophy_rules import RULES, Others, Player, load_player
from services.portal.trophy_rules._company import PILOT_FRESHNESS
from services.portal.trophy_rules._others import OtherPlay
from services.portal.trophy_rules._player import Title
from services.settings import set_setting
from tests._trophy_rule_helpers import a_play, player_of
from tests._trophy_viewer_helpers import (
    ach_unlocked,
    index_row,
    make_session,
    make_viewer,
)


@pytest.mark.asyncio
async def test_pilot_unlocks_when_first_viewer_on_fresh_content(db_session):
    alice = await make_viewer(db_session, "alice")
    await make_viewer(db_session, "bob")
    await seed_achievements(db_session)

    now = datetime(2026, 4, 10, 18, 0, tzinfo=timezone.utc)
    created = now - timedelta(days=5)
    index_row(db_session, item_id="movie-fresh", date_created=created)
    # Bob has a session on a *different* item so the universe is N>=2,
    # but Alice is the only one to have seen the fresh item.
    make_session(
        db_session,
        emby_user_id="emby-bob",
        user_name="bob",
        item_id="movie-other",
        started_at=now - timedelta(days=10),
        ended_at=now - timedelta(days=10) + timedelta(hours=1),
        suffix="bob-other",
    )
    make_session(
        db_session,
        emby_user_id="emby-alice",
        user_name=alice.username,
        item_id="movie-fresh",
        started_at=now,
        ended_at=now + timedelta(hours=1),
        suffix="alice-fresh",
    )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert await ach_unlocked(db_session, alice.id, "secret_pilot")


@pytest.mark.asyncio
async def test_pilot_blocked_when_not_first_viewer(db_session):
    alice = await make_viewer(db_session, "alice")
    await make_viewer(db_session, "bob")
    await seed_achievements(db_session)

    now = datetime(2026, 4, 10, 18, 0, tzinfo=timezone.utc)
    created = now - timedelta(days=3)
    index_row(db_session, item_id="movie-fresh", date_created=created)
    # Bob saw the item 1 hour before Alice.
    make_session(
        db_session,
        emby_user_id="emby-bob",
        user_name="bob",
        item_id="movie-fresh",
        started_at=now - timedelta(hours=1),
        ended_at=now,
        suffix="bob",
    )
    make_session(
        db_session,
        emby_user_id="emby-alice",
        user_name=alice.username,
        item_id="movie-fresh",
        started_at=now,
        ended_at=now + timedelta(hours=1),
        suffix="alice",
    )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await ach_unlocked(db_session, alice.id, "secret_pilot")


def _bob_first(**fields) -> Player:
    """Alice watched an episode of a new series this evening, and Bob one an hour before."""
    evening = datetime(2026, 4, 10, 18, tzinfo=timezone.utc)
    hour = timedelta(hours=1)
    bob = OtherPlay("episode-1", evening - hour, evening, completed_at=evening - hour / 2)
    return player_of(
        [a_play(
            evening, item_id="episode-1", item_type="Episode", series_name="Test Show", series_id="show-1",
            completed_at=evening + hour,
        )],
        others=Others([bob._replace(**fields)]),
        titles={"show-1": Title(2026, "fr", evening - timedelta(days=5), None, removed=False, name="Test Show", is_series=True)},
    )


def test_the_first_to_finish_is_the_pilot_whoever_started():
    evening = datetime(2026, 4, 10, 18, tzinfo=timezone.utc)
    pilot = RULES["secret_pilot"]
    assert pilot.read(_bob_first()).value == 0
    for given_up_or_later in (None, evening + timedelta(hours=2)):
        assert pilot.read(_bob_first(completed_at=given_up_or_later)).steps == (evening + timedelta(hours=1),)
    # Another episode of the series is another title; one imported under the id of the series may be this one.
    assert pilot.read(_bob_first(item_id="episode-2")).value == 1
    assert pilot.read(_bob_first(item_id="show-1")).value == 0


def test_an_import_that_only_names_the_series_proves_no_pilot():
    """Nobody can tell which of the others saw that very episode before."""
    player = _bob_first(completed_at=None)
    imported = [play._replace(session_key="js_1", item_id="show-1") for play in player.plays]
    assert RULES["secret_pilot"].read(replace(player, plays=imported)).value == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(("runtime", "given"), [
    (None, False),  # an import whose length has not come yet, or never will
    (3600, False),
    (7200, True),  # given up half way
])
async def test_an_import_that_may_have_been_watched_first_leaves_no_pilot(db_session, runtime, given):
    alice = await make_viewer(db_session, "alice")
    await make_viewer(db_session, "bob")
    await seed_achievements(db_session)
    now = datetime(2026, 4, 10, 18, tzinfo=timezone.utc)
    index_row(db_session, item_id="movie-fresh", date_created=now - timedelta(days=5))
    for name, started in (("alice", now), ("bob", now - timedelta(days=2))):
        make_session(
            db_session, emby_user_id=f"emby-{name}", user_name=name, item_id="movie-fresh", started_at=started,
            ended_at=started + timedelta(hours=1),
        )
    await db_session.flush()
    await db_session.execute(update(PlaybackSession).where(PlaybackSession.user_name == "bob").values(
        session_key="jsplugin_1", completed_at=None, measured=False, runtime_ticks=runtime and runtime * TICKS_PER_SECOND,
    ))
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert await ach_unlocked(db_session, alice.id, "secret_pilot") is given


@pytest.mark.asyncio
async def test_pilot_leaves_out_what_the_admin_left_out(db_session):
    alice = await make_viewer(db_session, "alice")
    await make_viewer(db_session, "bob")
    await seed_achievements(db_session)
    await set_setting(db_session, "stats.exclusions", '[{"mode": "exact", "value": "Item movie-fresh"}]')
    now = datetime(2026, 4, 10, 18, tzinfo=timezone.utc)
    index_row(db_session, item_id="movie-fresh", date_created=now - timedelta(days=5))
    for name, item in (("alice", "movie-fresh"), ("bob", "movie-other")):
        make_session(
            db_session, emby_user_id=f"emby-{name}", user_name=name, item_id=item, started_at=now,
            ended_at=now + timedelta(hours=1),
        )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await ach_unlocked(db_session, alice.id, "secret_pilot")


@pytest.mark.asyncio
async def test_pilot_blocked_when_content_not_fresh(db_session):
    alice = await make_viewer(db_session, "alice")
    await make_viewer(db_session, "bob")
    await seed_achievements(db_session)

    now = datetime(2026, 4, 10, 18, 0, tzinfo=timezone.utc)
    # Item was added 60 days ago — well outside PILOT_FRESHNESS.
    created = now - PILOT_FRESHNESS - timedelta(days=30)
    index_row(db_session, item_id="movie-old", date_created=created)
    make_session(
        db_session,
        emby_user_id="emby-bob",
        user_name="bob",
        item_id="movie-other",
        started_at=now - timedelta(days=10),
        ended_at=now - timedelta(days=10) + timedelta(hours=1),
        suffix="bob",
    )
    make_session(
        db_session,
        emby_user_id="emby-alice",
        user_name=alice.username,
        item_id="movie-old",
        started_at=now,
        ended_at=now + timedelta(hours=1),
        suffix="alice",
    )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await ach_unlocked(db_session, alice.id, "secret_pilot")


@pytest.mark.asyncio
async def test_pilot_blocked_when_date_created_null(db_session):
    """No index row → no metadata → pilot cannot fire even if Alice is the
    sole viewer. The trophy demands a *proven* freshness claim."""
    alice = await make_viewer(db_session, "alice")
    await make_viewer(db_session, "bob")
    await seed_achievements(db_session)

    now = datetime(2026, 4, 10, 18, 0, tzinfo=timezone.utc)
    make_session(
        db_session,
        emby_user_id="emby-bob",
        user_name="bob",
        item_id="movie-other",
        started_at=now - timedelta(days=10),
        ended_at=now - timedelta(days=10) + timedelta(hours=1),
        suffix="bob",
    )
    make_session(
        db_session,
        emby_user_id="emby-alice",
        user_name=alice.username,
        item_id="movie-no-meta",
        started_at=now,
        ended_at=now + timedelta(hours=1),
        suffix="alice",
    )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await ach_unlocked(db_session, alice.id, "secret_pilot")


@pytest.mark.asyncio
@pytest.mark.parametrize(("bob_first", "given"), [(True, 0), (False, 1)])
async def test_the_pilot_asked_alone_still_knows_who_came_first(db_session, bob_first, given):
    """Once Synchronized is earned, no other rule asks for the titles of the others."""
    alice = await make_viewer(db_session, "alice")
    now = datetime(2026, 4, 10, 18, tzinfo=timezone.utc)
    index_row(db_session, item_id="movie-fresh", date_created=now - timedelta(days=5))
    for name, item_id, started in (
        ("bob", "movie-old", now - timedelta(days=9)), ("alice", "movie-fresh", now),
        ("bob", "movie-fresh", now + timedelta(days=-2 if bob_first else 2)),
    ):
        make_session(
            db_session, emby_user_id=f"emby-{name}", user_name=name, item_id=item_id,
            started_at=started, ended_at=started + timedelta(hours=1),
        )
    await db_session.commit()
    alone = await load_player(db_session, alice.id, {"secret_pilot"})
    assert RULES["secret_pilot"].read(alone).value == given


@pytest.mark.asyncio
async def test_pilot_blocked_when_single_user_universe(db_session):
    """Anti-trivial guard: a single-user instance must not unlock pilot
    even with a textbook fresh-first-viewer match."""
    alice = await make_viewer(db_session, "alice")
    await seed_achievements(db_session)

    now = datetime(2026, 4, 10, 18, 0, tzinfo=timezone.utc)
    created = now - timedelta(days=5)
    index_row(db_session, item_id="movie-fresh", date_created=created)
    make_session(
        db_session,
        emby_user_id="emby-alice",
        user_name=alice.username,
        item_id="movie-fresh",
        started_at=now,
        ended_at=now + timedelta(hours=1),
        suffix="alice",
    )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await ach_unlocked(db_session, alice.id, "secret_pilot")
