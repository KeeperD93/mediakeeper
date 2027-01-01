"""A whole trophy check, and whoever reaches the same rows meanwhile: each waits for the other, the database
kills neither, and a check cut on its way loses nothing."""
import asyncio
import threading
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import NOTIF_ACHIEVEMENT_UNLOCKED
from models.playback_stats import PlaybackSession
from models.portal.achievement import UserAchievement
from models.portal.event import MKNotification
from models.portal.xp_ledger import XpLedger
from models.user import User
from services.portal import achievements, gdpr_erased
from services.portal.achievement_defs import ACHIEVEMENT_DEFS
from services.portal.achievements import (
    check_all_achievements,
    safe_check_all_achievements,
    seed_achievements,
)
from services.portal.achievements_utils import _progress
from services.portal.gdpr import purge_pending_deletions
from services.portal.xp import ACHIEVEMENT_XP_ACTION, locked_profile
from services.settings import set_setting
from tests._portal_profile_helpers import make_portal_user
from tests._postgres_database import needs_postgres, somebody_waits

NOW = datetime.now(UTC)
HOUR = timedelta(hours=1)
NAMES = {trophy["id"]: trophy["name_key"] for trophy in ACHIEVEMENT_DEFS}
# Its rule had not answered yet, or the version before did not have it.
NEVER_JUDGED = "requester_1"


@pytest.fixture
async def alice(db_session) -> int:
    await seed_achievements(db_session)
    user, _ = await make_portal_user(db_session, username="alice")
    return user.id


async def _watch(db, *films: int) -> None:
    db.add_all(PlaybackSession(
        session_key=f"play-{n}", user_id="emby-alice", user_name="alice", item_id=f"film-{n}", item_name=f"Test Movie {n}",
        item_type="Movie", started_at=NOW - (n + 1) * HOUR, last_seen_at=NOW - n * HOUR, ended_at=NOW - n * HOUR,
        completed_at=NOW - n * HOUR, is_active=False,
    ) for n in films)
    await db.commit()


async def _at_once(db, *steps) -> list:
    """Each in a session of its own."""
    async def run(step):
        async with AsyncSession(db.bind, expire_on_commit=False) as session:
            return await step(session)

    async with asyncio.timeout(30):
        return await asyncio.gather(*map(run, steps))


def _held_at(monkeypatch, db, module, name: str, reached: str) -> asyncio.Event:
    """``module.name`` stops once the trophy ``reached`` is written, until somebody waits for a row."""
    begun, real = asyncio.Event(), getattr(module, name)

    async def step(session, user_id, trophy, **more):
        answer = await real(session, user_id, trophy, **more)
        if trophy == reached and not begun.is_set():
            begun.set()
            await somebody_waits(db.bind)
        return answer

    monkeypatch.setattr(module, name, step)
    return begun


async def _leaves(db, user_id: int) -> None:
    """The grace period of this account is over."""
    await set_setting(db, "gdpr.enabled", "true")
    (await db.get(User, user_id)).pending_deletion_at = NOW - HOUR
    await db.commit()


@needs_postgres
@pytest.mark.parametrize("written", ["movie_buff_1", NEVER_JUDGED])
async def test_an_account_erased_while_its_progress_is_written(db_session, alice, monkeypatch, written):
    """Whether the row was there, or is new and names the account."""
    await _watch(db_session, 0, 1)
    await check_all_achievements(db_session, alice)
    await _watch(db_session, 2)
    await _leaves(db_session, alice)
    # Numbered against the order the rules are asked in: rows born later, as after an update.
    await db_session.execute(UserAchievement.__table__.update().values(id=-UserAchievement.id))
    await db_session.execute(UserAchievement.__table__.delete().where(UserAchievement.achievement_id == NEVER_JUDGED))
    await db_session.commit()
    begun = _held_at(monkeypatch, db_session, achievements, "update_progress", written)

    async def purge(session):
        await begun.wait()
        return await purge_pending_deletions(session)

    _, purged = await _at_once(db_session, lambda session: check_all_achievements(session, alice), purge)
    assert purged == 1


@needs_postgres
async def test_an_account_erased_while_its_first_trophy_is_won(db_session, alice, monkeypatch):
    """The row of the trophy is new, and names the account."""
    await _watch(db_session, 0)
    await _leaves(db_session, alice)
    begun = _held_at(monkeypatch, db_session, _progress, "_insert_user_achievement", "secret_first_play")

    async def purge(session):
        await begun.wait()
        return await purge_pending_deletions(session)

    # The account is gone: the check has nobody left to write for.
    _, purged = await _at_once(db_session, lambda session: safe_check_all_achievements(session, alice, "test"), purge)
    assert purged == 1


@needs_postgres
async def test_a_trophy_another_check_wrote_first_is_won_beside_a_deletion(db_session, alice):
    """This check found no row for it, and there is one by now, that the deletion holds: whoever wins
    does not keep the profile meanwhile."""
    db_session.add(UserAchievement(user_id=alice, achievement_id="movie_buff_1", progress=1))
    await db_session.commit()
    begun = asyncio.Event()

    async def purge(session) -> None:
        await gdpr_erased._lock_trophies(session, alice)
        begun.set()
        await somebody_waits(db_session.bind)
        await locked_profile(session, alice)

    async def check(session) -> dict | None:
        await begun.wait()
        return await _progress.update_progress(session, alice, "movie_buff_1", new_value=10_000, ua_map={})

    _, won = await _at_once(db_session, purge, check)
    assert won["achievement_id"] == "movie_buff_1"


@needs_postgres
async def test_a_first_trophy_won_while_the_photos_of_the_account_go(db_session, alice, monkeypatch):
    """The deletion holds the profile, and took the trophies there were: the new one is not among them."""
    await _watch(db_session, 0)
    await _leaves(db_session, alice)
    loop, begun, go, erase = asyncio.get_running_loop(), asyncio.Event(), threading.Event(), gdpr_erased.delete_all_avatars

    def photos(user_id):
        loop.call_soon_threadsafe(begun.set)
        go.wait(10)
        return erase(user_id)

    monkeypatch.setattr(gdpr_erased, "delete_all_avatars", photos)

    async def check(session) -> str:
        await begun.wait()
        try:
            await check_all_achievements(session, alice)
        except DBAPIError as error:  # The account is gone: there is nobody left to write for.
            return str(error.orig)
        return ""

    async def lets_the_photos_go(_session) -> None:
        await begun.wait()
        await somebody_waits(db_session.bind)
        go.set()

    purged, said, _ = await _at_once(db_session, purge_pending_deletions, check, lets_the_photos_go)
    assert (purged, "deadlock" in said) == (1, False)


@needs_postgres
async def test_a_check_holds_no_trophy_when_it_begins_to_tell(db_session, alice, monkeypatch):
    """The bell takes them in the order of their rows: holding one already, two checks and an admin who takes one
    back between them could each wait for the next."""
    await _watch(db_session, 0)
    await check_all_achievements(db_session, alice)
    await _watch(db_session, 1)
    free = []

    async def tell(*_):
        async with AsyncSession(db_session.bind) as somebody:
            theirs = select(UserAchievement.achievement_id).where(UserAchievement.user_id == alice)
            free.extend(await somebody.scalars(theirs.with_for_update(nowait=True)))

    monkeypatch.setattr(achievements, "notify_unlocks", tell)
    await check_all_achievements(db_session, alice)
    assert {"secret_first_play", "movie_buff_1", "time_traveler_1"} <= set(free)


async def _told(db) -> list[str]:
    rows = await db.scalars(select(MKNotification.payload).where(MKNotification.type == NOTIF_ACHIEVEMENT_UNLOCKED))
    return sorted(payload["name_key"] for payload in rows)


@pytest.mark.asyncio
@pytest.mark.parametrize("cut", ["before the progress", "before the bell"])
async def test_a_check_cut_on_its_way_loses_neither_trophy_nor_xp_nor_news(db_session, alice, monkeypatch, cut):
    await _watch(db_session, 0)
    real = achievements.update_progress

    async def only_what_is_won(db, user_id, trophy, *, new_value, threshold, ua_map):
        if new_value < threshold:
            raise RuntimeError("the server stops here")
        return await real(db, user_id, trophy, new_value=new_value, threshold=threshold, ua_map=ua_map)

    async def nothing_said(*_):
        raise RuntimeError("the server stops here")

    with monkeypatch.context() as stopped:
        if cut == "before the bell":
            stopped.setattr(achievements, "notify_unlocks", nothing_said)
        else:
            stopped.setattr(achievements, "update_progress", only_what_is_won)
        won = {unlock["achievement_id"] for unlock in await safe_check_all_achievements(db_session, alice, "test")}
    rows = select(UserAchievement.achievement_id)
    assert won and await _told(db_session) == []
    kept = set(await db_session.scalars(rows))

    later = {unlock["achievement_id"] for unlock in await check_all_achievements(db_session, alice)}
    assert won.isdisjoint(later)
    assert await _told(db_session) == sorted(NAMES[trophy] for trophy in won | later)
    # The progress as well is saved before the bell speaks.
    assert (kept == set(await db_session.scalars(rows))) is (cut == "before the bell")
    paid = await db_session.scalar(select(func.count()).select_from(XpLedger).where(XpLedger.action == ACHIEVEMENT_XP_ACTION))
    assert paid == len(won | later)
