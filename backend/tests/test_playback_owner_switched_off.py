"""What an account that is not live reads when another profile holds its media server id."""
from datetime import UTC, datetime, timedelta

import pytest

from models.playback_stats import PlaybackPauseEvent, PlaybackSession
from services.portal.achievements import seed_achievements
from services.portal.trophy_rules import RULES, load_player
from services.portal.zone_correction import simulate_zone_correction
from tests._portal_profile_helpers import make_portal_user
from tests._zone_correction_helpers import (
    DAWN_IN_PARIS,
    DAWN_UTC_ONLY,
    EARLY,
    freeze,
    hold,
    save_zone,
)

AT = datetime(2025, 1, 1, 12, tzinfo=UTC)
FAMILY = "emby-family"


async def _member(db, name, *, live):
    user, _ = await make_portal_user(db, username=name, emby_user_id=FAMILY)
    user.is_active = live
    return user


def _film(db, name, started, *, minutes=60, emby_id=FAMILY):
    key, ended = f"{name}-{started.timestamp()}", started + timedelta(minutes=minutes)
    db.add(PlaybackSession(
        session_key=key, user_id=emby_id, user_name=name, item_id=key, item_name="Test Movie",
        item_type="Movie", started_at=started, ended_at=ended, completed_at=ended,
    ))


def _films(db, name, count, **fields):
    """One a month."""
    for month in range(count):
        _film(db, name, AT + timedelta(days=31 * month), **fields)


async def _read(db, user, key):
    return RULES[key].read(await load_player(db, user.id, [key])).value


@pytest.mark.asyncio
async def test_a_switched_off_account_reads_only_the_plays_in_its_name(db_session):
    alice = await _member(db_session, "alice", live=True)
    eve = await _member(db_session, "eve", live=False)
    _films(db_session, "alice", 4)
    _films(db_session, "eve", 2)
    db_session.add_all([
        PlaybackPauseEvent(session_key=key, user_id=FAMILY, user_name=name, item_id="m", item_name="Test Movie", item_type="Movie",
                           pause_started_at=AT, resumed_at=AT + timedelta(minutes=5), duration_seconds=300)
        for key, name in (("a1", "alice"), ("a2", "alice"), ("e1", "eve"))
    ])
    await db_session.commit()

    assert await _read(db_session, eve, "watch_movies") == 2
    # The live account still answers for the whole id.
    assert await _read(db_session, alice, "watch_movies") == 6
    assert len((await load_player(db_session, eve.id, ["secret_pipi"])).breaks) == 1
    assert len((await load_player(db_session, alice.id, ["secret_pipi"])).breaks) == 3


@pytest.mark.asyncio
async def test_two_switched_off_accounts_each_read_their_own_name(db_session):
    bob, eve = [await _member(db_session, name, live=False) for name in ("bob", "eve")]
    _films(db_session, "bob", 3)
    _films(db_session, "eve", 1)
    await db_session.commit()

    assert [await _read(db_session, user, "watch_movies") for user in (bob, eve)] == [3, 1]


@pytest.mark.asyncio
async def test_a_switched_off_account_alone_on_its_id_keeps_every_play(db_session):
    """Renamed on the media server before it was switched off: both names are its own."""
    eve = await _member(db_session, "eve", live=False)
    _films(db_session, "eve", 1)
    _films(db_session, "evelyn", 2)
    await db_session.commit()

    assert await _read(db_session, eve, "watch_movies") == 3


@pytest.mark.asyncio
async def test_a_switched_off_account_does_not_reign_with_the_months_of_another(db_session):
    await _member(db_session, "alice", live=True)
    eve = await _member(db_session, "eve", live=False)
    _films(db_session, "alice", 13, minutes=120)
    _films(db_session, "eve", 13, minutes=30)
    _films(db_session, "bob", 13, minutes=60, emby_id="emby-bob")
    await db_session.commit()

    assert await _read(db_session, eve, "secret_king") == 0


@pytest.mark.asyncio
async def test_the_zone_correction_judges_a_switched_off_account_on_its_own_plays(db_session, monkeypatch):
    freeze(monkeypatch)
    await seed_achievements(db_session)
    await save_zone(db_session)
    await _member(db_session, "alice", live=True)
    eve = await _member(db_session, "eve", live=False)
    _film(db_session, "eve", DAWN_UTC_ONLY, minutes=1)
    _film(db_session, "alice", DAWN_IN_PARIS, minutes=1)
    await hold(db_session, eve.id, EARLY)

    summary = await simulate_zone_correction(db_session)
    assert [(line["achievement_id"], line["direct"]) for line in summary["removals"]] == [(EARLY, 1)]
