"""A check announcing trophies one by one, and the member reaching the same rows meanwhile: whoever
comes second waits, and the database kills neither."""
import asyncio

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import NOTIF_ACHIEVEMENT_UNLOCKED
from models.portal.achievement import UserAchievement
from services.portal import notifications as notifs
from services.portal.achievement_defs import ACHIEVEMENT_DEFS
from services.portal.achievements import seed_achievements
from services.portal.achievements_utils import _load_user_achievement_map
from services.portal.gdpr_erased import _lock_trophies
from services.portal.notification_prefs import save_choices
from services.portal.progress_notifications import notify_unlocks
from services.portal.unlock_window import forget_if_turned_on, mark_shown
from services.portal.zone_correction._run import _trophies_before
from tests._portal_profile_helpers import make_portal_user
from tests._postgres_database import needs_postgres
from tests._unlock_window_helpers import due, owe

NAMES = {trophy["id"]: trophy["name_key"] for trophy in ACHIEVEMENT_DEFS}
# Won in this order, which is neither that of their names nor its reverse.
WON = ["movie_buff_2", "movie_buff_1", "requester_1", "movie_buff_3"]


@pytest.fixture
async def alice(db_session) -> int:
    await seed_achievements(db_session)
    user, _ = await make_portal_user(db_session, username="alice")
    return user.id


async def _somebody_waits(engine) -> None:
    waiting = text(
        "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND wait_event_type = 'Lock'"
    )
    blocked = 0
    while not blocked:
        await asyncio.sleep(0.01)
        # A new transaction each time: this view does not move within one.
        async with engine.connect() as connection:
            blocked = await connection.scalar(waiting)


async def _during_the_announcement(db, user_id: int, monkeypatch, reach):
    """The check has told of its first trophy when ``reach`` comes for them all."""
    # Numbered against the order they lie in: only an explicit order takes them the same way.
    await db.execute(UserAchievement.__table__.update().values(id=-UserAchievement.id))
    await db.commit()
    begun = asyncio.Event()
    create = notifs.create

    async def tell(session, *args):
        told = await create(session, *args)
        if not begun.is_set():
            begun.set()
            await _somebody_waits(db.bind)
        return told

    monkeypatch.setattr(notifs, "create", tell)

    async def check():
        async with AsyncSession(db.bind, expire_on_commit=False) as session:
            await notify_unlocks(session, user_id, await _load_user_achievement_map(session, user_id), NAMES)
            await session.commit()

    async def member():
        await begun.wait()
        async with AsyncSession(db.bind, expire_on_commit=False) as session:
            return await reach(session)

    async with asyncio.timeout(30):
        _, answer = await asyncio.gather(check(), member())
    return answer


async def _untold(db, user_id: int) -> list[str]:
    return (await db.scalars(select(UserAchievement.achievement_id).where(
        UserAchievement.user_id == user_id, UserAchievement.notified.is_(False),
    ))).all()


@needs_postgres
@pytest.mark.parametrize("reach", [_lock_trophies, lambda db, user_id: _trophies_before(db, user_id, WON)], ids=["purge", "correction"])
async def test_a_purge_and_a_time_zone_correction_wait_for_the_announcement(db_session, alice, monkeypatch, reach):
    await owe(db_session, alice, *WON)

    async def admin(session):
        await reach(session, alice)
        await session.rollback()

    await _during_the_announcement(db_session, alice, monkeypatch, admin)

    assert await _untold(db_session, alice) == []


@needs_postgres
async def test_turning_the_choice_back_on_waits_for_the_announcement(db_session, alice, monkeypatch):
    await save_choices(db_session, alice, {NOTIF_ACHIEVEMENT_UNLOCKED: False})
    await owe(db_session, alice, *WON)

    async def turn_on(session):
        await forget_if_turned_on(session, alice, {NOTIF_ACHIEVEMENT_UNLOCKED: True})
        await save_choices(session, alice, {NOTIF_ACHIEVEMENT_UNLOCKED: True})

    await _during_the_announcement(db_session, alice, monkeypatch, turn_on)

    assert await _untold(db_session, alice) == []
    assert await due(db_session, alice) == set()


@needs_postgres
async def test_a_page_that_shows_them_waits_for_the_announcement(db_session, alice, monkeypatch):
    """Taken back then won again, they were still waiting for their window."""
    await owe(db_session, alice, *WON)
    await db_session.execute(UserAchievement.__table__.update().values(window_due=True))
    await db_session.commit()

    shown = await _during_the_announcement(
        db_session, alice, monkeypatch, lambda session: mark_shown(session, alice, WON),
    )

    assert sorted(shown) == sorted(WON)
    assert await _untold(db_session, alice) == []
    assert await due(db_session, alice) == set()
