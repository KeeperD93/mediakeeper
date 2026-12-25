"""A trophy is told once on the bell, however many checks of the same player cross."""
import asyncio
from collections import Counter
from datetime import UTC, datetime

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import NOTIF_ACHIEVEMENT_UNLOCKED
from models.portal.achievement import Achievement, UserAchievement
from models.portal.event import MKNotification
from services.portal.achievements_utils import _load_user_achievement_map
from services.portal.progress_notifications import notify_unlocks
from tests._portal_profile_helpers import make_portal_user
from tests._postgres_database import needs_postgres

NAMES = {f"test_{n}": f"trophy.{n}" for n in range(4)}


@pytest.fixture
async def alice(db_session) -> int:
    """Alice, whose trophies are won and told to nobody yet."""
    user, _ = await make_portal_user(db_session, username="alice")
    db_session.add_all(
        Achievement(
            id=trophy, category="watch", name_key=name, description_key="d", icon="i", condition_type="probe",
        )
        for trophy, name in NAMES.items()
    )
    await db_session.flush()
    db_session.add_all(
        UserAchievement(
            user_id=user.id, achievement_id=trophy, progress=1, unlocked=True,
            unlocked_at=datetime(2026, 1, 1, tzinfo=UTC), notified=False,
        )
        for trophy in NAMES
    )
    await db_session.commit()
    return user.id


async def _told(db) -> Counter:
    rows = await db.scalars(select(MKNotification.payload).where(MKNotification.type == NOTIF_ACHIEVEMENT_UNLOCKED))
    return Counter(payload["name_key"] for payload in rows)


async def _marks(db) -> dict[str, bool]:
    rows = await db.execute(select(UserAchievement.achievement_id, UserAchievement.notified))
    return {trophy: told for trophy, told in rows}


async def test_a_trophy_another_check_told_meanwhile_is_not_told_again(db_session, alice):
    read_before = await _load_user_achievement_map(db_session, alice)
    await db_session.execute(
        update(UserAchievement).where(UserAchievement.achievement_id == "test_0").values(notified=True)
        .execution_options(synchronize_session=False)
    )

    told = await notify_unlocks(db_session, alice, read_before, NAMES)
    await db_session.commit()

    assert told == 3
    assert await _told(db_session) == Counter({"trophy.1": 1, "trophy.2": 1, "trophy.3": 1})
    assert await _marks(db_session) == dict.fromkeys(NAMES, True)


async def test_a_trophy_taken_back_meanwhile_is_neither_told_nor_marked(db_session, alice):
    read_before = await _load_user_achievement_map(db_session, alice)
    await db_session.execute(
        update(UserAchievement).where(UserAchievement.achievement_id == "test_0")
        .values(unlocked=False, unlocked_at=None).execution_options(synchronize_session=False)
    )

    await notify_unlocks(db_session, alice, read_before, NAMES)
    await db_session.commit()

    assert "trophy.0" not in await _told(db_session)
    # Won again later, it is news again.
    assert (await _marks(db_session))["test_0"] is False


@needs_postgres
@pytest.mark.parametrize("order", [sorted, lambda ids: sorted(ids, reverse=True)], ids=["same order", "opposite orders"])
async def test_two_checks_at_once_tell_each_trophy_once(db_session, alice, order):
    both_have_read = asyncio.Barrier(2)

    async def check(read_in):
        async with AsyncSession(db_session.bind, expire_on_commit=False) as session:
            rows = await _load_user_achievement_map(session, alice)
            await both_have_read.wait()
            told = await notify_unlocks(session, alice, {trophy: rows[trophy] for trophy in read_in(rows)}, NAMES)
            await session.commit()
            return told

    async with asyncio.timeout(30):
        told = await asyncio.gather(check(sorted), check(order))

    assert sum(told) == len(NAMES)
    assert await _told(db_session) == Counter(NAMES.values())
