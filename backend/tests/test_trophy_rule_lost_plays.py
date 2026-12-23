"""Plays erased since, or gone to somebody else: the XP they brought still tells, whichever rule paid it."""
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from api.stats._activity import BulkDeleteRequest, delete_activities_bulk
from models.playback_stats import PlaybackSession
from models.portal.xp_ledger import XpLedger
from models.user import User
from services.portal.gdpr_erased import prepare_erasure
from services.portal.trophy_rules import load_player
from services.portal.trophy_rules._player import ALWAYS, Need
from services.stats_aggregator.users_admin import delete_user_stats, merge_user_stats
from tests._portal_profile_helpers import make_portal_user
from tests._trophy_loss_helpers import DAY, HOUR, NOON, REFERENCES, dates_of, watch

# When the film of the first day, started at noon, counted as watched.
SEEN = NOON + HOUR
whoever_paid = pytest.mark.parametrize("reference", REFERENCES)


async def _an_admin_erases(db, of, *which: int) -> None:
    """The plays of this player, counted from the first one."""
    plays = (await db.execute(
        select(PlaybackSession.id).where(PlaybackSession.user_name == of.username).order_by(PlaybackSession.id)
    )).scalars().all()
    await delete_activities_bulk(BulkDeleteRequest(ids=[plays[n] for n in which]), db, of)


@pytest.mark.asyncio
@whoever_paid
async def test_a_play_an_admin_erased_leaves_the_others_without_a_date(db_session, reference):
    """The first one is gone, and only the XP it brought still tells."""
    alice, _ = await make_portal_user(db_session, username="alice")
    await watch(db_session, alice, 0, 1, 2, reference=reference)
    keys = ("watch_movies", "secret_first_play", "secret_pipi")
    pause = timedelta(minutes=3)
    assert [await dates_of(db_session, alice, key) for key in keys] == [
        [SEEN, SEEN + DAY, SEEN + DAY * 2], [NOON], [NOON + pause, NOON + DAY + pause, NOON + DAY * 2 + pause],
    ]

    await _an_admin_erases(db_session, alice, 0)

    assert [await dates_of(db_session, alice, key) for key in keys] == [[None] * 2, [None], [None] * 3]


@pytest.mark.asyncio
@pytest.mark.parametrize("reference", [REFERENCES[0], REFERENCES[1]])
async def test_a_film_seen_again_does_not_answer_for_its_first_play(db_session, reference):
    alice, _ = await make_portal_user(db_session, username="alice")
    await watch(db_session, alice, 0, 60, item="film", reference=reference)
    assert await dates_of(db_session, alice, "secret_first_play") == [NOON]

    await _an_admin_erases(db_session, alice, 0)

    assert await dates_of(db_session, alice, "secret_first_play") == [None]


@pytest.mark.asyncio
@pytest.mark.parametrize(("started", "ended", "found"), [
    # One row used to serve every viewing of a film on the same device: two gains, and one play.
    (NOON, NOON + DAY * 50, True),
    # The server was stopped, and paid when it came back.
    (NOON - HOUR * 12, NOON - HOUR * 11, True),
    (NOON - DAY * 3, NOON - DAY * 2, False),
    # Seen again the day after: not yet begun when the XP came.
    (NOON + HOUR * 6, NOON + HOUR * 7, False),
])
async def test_a_gain_of_the_former_rule_came_when_its_play_closed(db_session, started, ended, found):
    alice, _ = await make_portal_user(db_session, username="alice")
    await watch(db_session, alice, 0, item="film", reference=REFERENCES[1])
    await db_session.execute(update(PlaybackSession).values(started_at=started, ended_at=ended))
    await db_session.commit()

    assert await dates_of(db_session, alice, "secret_first_play") == [started if found else None]


@pytest.mark.asyncio
@whoever_paid
async def test_a_play_erased_leaves_the_dates_long_before_it(db_session, reference):
    """Those of the player, and those of whoever looks at them."""
    alice, _ = await make_portal_user(db_session, username="alice")
    bob, _ = await make_portal_user(db_session, username="bob")
    for user in (alice, bob):
        await watch(db_session, user, 0, 100, 200, item="film-{n}", reference=reference)

    await _an_admin_erases(db_session, alice, 1)

    assert await dates_of(db_session, alice, "watch_movies") == [SEEN, None]
    assert await dates_of(db_session, bob, "watch_movies") == [SEEN + DAY * n for n in (0, 100, 200)]
    for user in (alice, bob):
        assert await dates_of(db_session, user, "secret_sync") == [NOON]


@pytest.mark.asyncio
@whoever_paid
async def test_a_film_of_two_evenings_leaves_no_date_from_the_first(db_session, reference):
    """The activity shows them on one line, erased at once, and only the second one paid."""
    alice, _ = await make_portal_user(db_session, username="alice")
    await watch(db_session, alice, 0, item="film", to_the_end=False)
    await watch(db_session, alice, 3, item="another film", reference=reference)
    await watch(db_session, alice, 6, item="film", reference=reference)
    assert await dates_of(db_session, alice, "secret_first_play") == [NOON]

    await _an_admin_erases(db_session, alice, 0, 2)

    assert await dates_of(db_session, alice, "secret_first_play") == [None]


@pytest.mark.asyncio
async def test_a_player_left_alone_on_a_family_account_has_no_dates(db_session):
    """The plays of the other profile come to her with its departure: her first film was not in 2026.
    Nor has anybody who is compared with the two of them."""
    alice, _ = await make_portal_user(db_session, username="alice", emby_user_id="emby-family")
    eve, _ = await make_portal_user(db_session, username="eve", emby_user_id="emby-family")
    bob, _ = await make_portal_user(db_session, username="bob")
    await watch(db_session, eve, 0, emby_id="emby-family")
    await watch(db_session, alice, 5, emby_id="emby-family")
    await db_session.execute(update(User).where(User.id == eve.id).values(is_active=False))
    await db_session.commit()
    assert await dates_of(db_session, alice, "watch_movies") == [None, None]
    assert (await load_player(db_session, bob.id, ["secret_king"], dated=True)).doubts == {Need.OTHERS: ALWAYS}

    # Erased for good, only the name on the plays still tells.
    await prepare_erasure(db_session, eve)
    await db_session.delete(eve)
    await db_session.commit()
    assert await dates_of(db_session, alice, "watch_movies") == [None, None]


@pytest.mark.asyncio
@whoever_paid
async def test_plays_merged_into_another_player_leave_no_date(db_session, reference):
    """Neither to the one who takes them, those that never paid included, nor to the one who loses them,
    nor to who was ahead of both."""
    alice, _ = await make_portal_user(db_session, username="alice")
    bob, _ = await make_portal_user(db_session, username="bob")
    carol, _ = await make_portal_user(db_session, username="carol")
    await watch(db_session, bob, -200, to_the_end=False)
    await watch(db_session, bob, 0, 2, reference=reference)
    await watch(db_session, alice, 1, reference=reference)
    await watch(db_session, carol, 1, reference=reference)
    assert await dates_of(db_session, alice, "watch_movies") == [SEEN + DAY]
    assert (await load_player(db_session, carol.id, ["secret_king"], dated=True)).doubts == {}

    await merge_user_stats(db_session, "emby-bob", "emby-alice")
    await watch(db_session, bob, 3, reference=reference)

    assert await dates_of(db_session, alice, "watch_movies") == [None] * 3
    assert await dates_of(db_session, alice, "secret_first_play") == [None]
    assert await dates_of(db_session, bob, "watch_movies") == [None]
    assert (await load_player(db_session, carol.id, ["secret_king"], dated=True)).doubts.keys() == {Need.OTHERS}


@pytest.mark.asyncio
@whoever_paid
async def test_a_play_erased_from_somebody_else_leaves_no_date_among_the_others(db_session, reference):
    """Together with him, or before him: nothing says so any more. Hers of the same evening does not answer for his."""
    alice, _ = await make_portal_user(db_session, username="alice")
    bob, _ = await make_portal_user(db_session, username="bob")
    for user in (bob, alice):
        await watch(db_session, user, 0, item="film", reference=reference)
        await watch(db_session, user, 1, item="another film", reference=reference)
    assert await dates_of(db_session, alice, "secret_sync") == [NOON]

    await _an_admin_erases(db_session, bob, 0)

    assert await dates_of(db_session, alice, "secret_sync") == [None]


@pytest.mark.asyncio
@whoever_paid
@pytest.mark.parametrize("to_the_end", [True, False])
async def test_a_player_keeps_the_dates_of_a_film_somebody_else_saw_too(db_session, reference, to_the_end):
    """His plays are erased, one of them of the same film the same evening: none of hers came from him."""
    alice, _ = await make_portal_user(db_session, username="alice")
    bob, _ = await make_portal_user(db_session, username="bob")
    await watch(db_session, bob, 0, item="film", reference=reference)
    await watch(db_session, alice, 0, item="film", reference=reference, to_the_end=to_the_end)

    await delete_user_stats(db_session, "emby-bob")

    assert await db_session.scalar(select(XpLedger.id).where(XpLedger.user_id == bob.id))
    assert await dates_of(db_session, alice, "secret_first_play") == [NOON]
