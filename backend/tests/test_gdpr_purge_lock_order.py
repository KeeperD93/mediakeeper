"""A purge and a trophy reset take the same rows in the same order.

The reset locks trophy rows first, then the profiles it found through them.
A purge locking the profile first and reaching the trophies through the
account deletion would close the cycle, and PostgreSQL would kill one of the
two as a deadlock victim. Both sides lock trophies first.
"""
import re
from unittest.mock import patch

import pytest
from sqlalchemy import select
from sqlalchemy.dialects import postgresql

from models.portal.achievement import Achievement, UserAchievement
from models.portal.profile import UserProfile
from models.portal.xp_ledger import XpLedger
from models.user import User
from services.portal.admin_debug import admin_reset_achievement_for_all
from services.portal.gdpr import purge_pending_deletions
from tests._gdpr_erased_helpers import gdpr_on, member

pytestmark = pytest.mark.asyncio

TROPHY = "test-trophy"


async def _locked_tables(db, call) -> list[str]:
    """The tables ``call`` row-locks, in order, as PostgreSQL would be asked."""
    locked: list[str] = []
    real = db.execute

    async def spying(statement, *args, **kwargs):
        try:
            rendered = str(statement.compile(dialect=postgresql.dialect()))
        except Exception:  # noqa: BLE001 - a statement the probe cannot render is not a lock
            rendered = ""
        if rendered.rstrip().endswith("FOR UPDATE"):
            locked.append(re.search(r"\bFROM\s+(\w+)", rendered).group(1))
        return await real(statement, *args, **kwargs)

    with patch.object(db, "execute", new=spying):
        await call()
    return locked


async def _trophy_holder(db, name: str) -> User:
    """A member due for purge who holds the trophy and the XP it gave."""
    await gdpr_on(db)
    user = await member(db, name)
    db.add(Achievement(
        id=TROPHY, category="watching", name_key="k", description_key="d", icon="Film",
        condition_type="watch_movies",
    ))
    db.add(UserAchievement(user_id=user.id, achievement_id=TROPHY, unlocked=True))
    db.add(XpLedger(
        user_id=user.id, action="achievement_unlocked", reference=f"ach:{TROPHY}", xp=20,
    ))
    await db.commit()
    return user


async def test_the_purge_locks_the_trophies_before_the_profile(db_session):
    await _trophy_holder(db_session, "alice")

    locked = await _locked_tables(db_session, lambda: purge_pending_deletions(db_session))

    assert "user_achievements" in locked, "the purge no longer locks the trophy rows"
    assert locked.index("user_achievements") < locked.index("user_profiles")


async def test_the_reset_for_all_locks_them_in_that_same_order(db_session):
    user = await _trophy_holder(db_session, "bob")
    # Not due for purge any more: this test drives the admin reset alone.
    user.pending_deletion_at = None
    await db_session.commit()

    locked = await _locked_tables(
        db_session, lambda: admin_reset_achievement_for_all(db_session, TROPHY),
    )

    assert locked.index("user_achievements") < locked.index("user_profiles")


async def test_the_added_lock_leaves_the_erasure_itself_untouched(db_session):
    """The account and its profile still go: the lock only fixes their order."""
    user = await _trophy_holder(db_session, "carol")

    assert await purge_pending_deletions(db_session) == 1

    assert await db_session.get(User, user.id) is None
    assert await db_session.scalar(
        select(UserProfile.id).where(UserProfile.user_id == user.id)
    ) is None
