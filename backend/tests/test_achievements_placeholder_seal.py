"""A hidden trophy must not seal the one that asks for all the others.

A trophy declared before anything can give it goes in ``PLACEHOLDER_IDS``. Hiding it from the
profile was not enough on its own: the Ultimate Collector counted every row of the catalogue,
placeholders included, so it stayed out of reach for everyone while a single trophy could never
be earned. What is asked for lives in ``achievements_required`` now, and has tests of its own.
"""
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from models.playback_stats import PlaybackSession
from models.portal.achievement import Achievement, UserAchievement
from services.portal import (
    achievements,
    achievements_profile,
    achievements_required,
)
from services.portal.achievement_defs_constants import PLACEHOLDER_IDS
from services.portal.achievements import (
    check_all_achievements,
    get_achievements_for_profile,
    seed_achievements,
)
from services.portal.achievements_required import master_thresholds, required_trophies
from tests._portal_profile_helpers import make_portal_user

COLLECTOR = "secret_ultimate_collector"
# None is hidden today: this one stands for the next that will be, earned by a single play.
HIDDEN = "secret_4k"
# An earnable trophy no pass can grant an account with no history, so leaving it
# locked is the test's doing and not a side effect. Picking whichever row came
# first would have made the result depend on the order the catalogue was seeded.
MISSING = "secret_no_life"  # a day of watching within two
# The mastery whose category holds the hidden trophy, and whose threshold the
# seed therefore sizes one lower than before.
MASTERY = "meta_master_watching"


@pytest.fixture(autouse=True)
def _hide_one(monkeypatch):
    for module in (achievements, achievements_profile, achievements_required):
        monkeypatch.setattr(module, "PLACEHOLDER_IDS", frozenset({HIDDEN}))


async def _unlock_everything_but(db, user_id: int, spared: set[str]) -> int:
    """Mark every catalogue trophy unlocked except ``spared``. Returns how many."""
    ids = (await db.execute(select(Achievement.id))).scalars().all()
    granted = [ach_id for ach_id in ids if ach_id not in spared]
    for ach_id in granted:
        db.add(UserAchievement(
            user_id=user_id, achievement_id=ach_id,
            progress=1, unlocked=True,
        ))
    await db.commit()
    return len(granted)


async def _is_unlocked(db, user_id: int, achievement_id: str) -> bool:
    row = (await db.execute(
        select(UserAchievement).where(
            UserAchievement.user_id == user_id,
            UserAchievement.achievement_id == achievement_id,
        )
    )).scalar_one_or_none()
    return bool(row and row.unlocked)


@pytest.mark.asyncio
async def test_the_collector_unlocks_without_the_hidden_trophy(db_session):
    """What no one can earn cannot be required: the placeholder is out of the count."""
    alice, _ = await make_portal_user(db_session, username="Alice")
    await seed_achievements(db_session)
    granted = await _unlock_everything_but(
        db_session, alice.id, spared={COLLECTOR, HIDDEN},
    )
    assert granted  # the catalogue is seeded, so the setup proves something

    await check_all_achievements(db_session, alice.id)

    assert await _is_unlocked(db_session, alice.id, COLLECTOR)


@pytest.mark.asyncio
async def test_the_collector_stays_locked_while_a_reachable_trophy_is_missing(db_session):
    """The count still bites: one earnable trophy short and it does not unlock."""
    alice, _ = await make_portal_user(db_session, username="Alice")
    await seed_achievements(db_session)
    await _unlock_everything_but(
        db_session, alice.id, spared={COLLECTOR, HIDDEN, MISSING},
    )

    await check_all_achievements(db_session, alice.id)

    assert not await _is_unlocked(db_session, alice.id, MISSING)  # the premise
    assert not await _is_unlocked(db_session, alice.id, COLLECTOR)


@pytest.mark.asyncio
async def test_a_restart_lowers_a_mastery_threshold_left_too_high(db_session):
    """Instances already running hold the old threshold; a restart must fix it.

    The seed sizes each mastery from its category, so hiding a trophy only
    reaches a live instance if the seed rewrites the threshold it stored. If it
    stopped doing that, the mastery would stay sealed wherever it already runs,
    and every test on a fresh database would keep passing.
    """
    await seed_achievements(db_session)
    mastery = (await db_session.execute(
        select(Achievement).where(Achievement.id == MASTERY)
    )).scalar_one()
    expected = mastery.threshold

    mastery.threshold = expected + 1  # as a database seeded before the fix holds it
    await db_session.commit()

    await seed_achievements(db_session)
    await db_session.refresh(mastery)

    assert expected == master_thresholds(required_trophies(alone=True))[MASTERY]
    assert mastery.threshold == expected


@pytest.mark.asyncio
async def test_the_hidden_trophy_is_absent_from_the_profile(db_session):
    """Hidden means out of the total too, so progress is not capped under 100 %."""
    alice, _ = await make_portal_user(db_session, username="Alice")
    await seed_achievements(db_session)

    payload = await get_achievements_for_profile(db_session, alice.id)

    shown = {item["id"] for item in payload["items"]}
    assert HIDDEN not in shown
    assert payload["total_count"] == sum(item["required"] for item in payload["items"]) < len(shown)
    # Still in the catalogue, for whoever was given it.
    assert await db_session.get(Achievement, HIDDEN)
    db_session.add(UserAchievement(user_id=alice.id, achievement_id=HIDDEN, progress=1, unlocked=True))
    await db_session.commit()
    assert HIDDEN in {item["id"] for item in (await get_achievements_for_profile(db_session, alice.id))["items"]}


@pytest.mark.asyncio
async def test_no_check_gives_the_hidden_trophy(db_session):
    alice, _ = await make_portal_user(db_session, username="Alice")
    await seed_achievements(db_session)
    now = datetime.now(UTC)
    db_session.add(PlaybackSession(
        session_key="play-1", user_id="emby-alice", user_name="Alice", item_id="item-1", item_name="Test Movie",
        item_type="Movie", resolution="4K", started_at=now, last_seen_at=now, ended_at=now, completed_at=now, is_active=False,
    ))
    await db_session.commit()

    unlocked = {unlock["achievement_id"] for unlock in await check_all_achievements(db_session, alice.id)}

    assert "secret_first_play" in unlocked and HIDDEN not in unlocked


def test_every_trophy_can_be_earned_today():
    """One with no rule left out of ``PLACEHOLDER_IDS`` stops the start: here, none is in it."""
    assert not PLACEHOLDER_IDS
