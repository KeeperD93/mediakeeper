"""What happened between the day a trophy was won and the recalculation takes nothing back by itself."""
from unittest.mock import AsyncMock

from sqlalchemy import select, update

from constants.full_recalc import KeptBecause
from models.playback_stats import PlaybackSession
from models.portal.profile import UserProfile
from models.user import User
from services.portal.admin_users_links import link_emby_accounts
from tests._full_recalc_helpers import hold
from tests._trophy_loss_helpers import watch
from tests.test_full_recalc_stories import (  # noqa: F401 -- a fixture
    WON,
    _of,
    plan_of,
    players,
)


async def test_a_member_linked_to_another_account_keeps_what_the_former_one_gave(db_session, players, monkeypatch):
    """Ten films of an import, that no XP tells of, under a name that is not the one of the account."""
    alice = players["alice"]
    await watch(db_session, await db_session.scalar(select(User).where(User.username == "alice")), *range(10), to_the_end=False)
    await db_session.execute(update(PlaybackSession).values(
        user_name="Alice D.", session_key="js_" + PlaybackSession.session_key, runtime_ticks=36_000_000_000, duration_ticks=36_000_000_000,
    ))
    await hold(db_session, alice, "movie_buff_1", WON)
    assert _of(await plan_of(db_session, alice), "movie_buff_1") is None

    monkeypatch.setattr("services.portal.admin_users_links.list_emby_users", AsyncMock(return_value=[{"Id": "emby-new", "Name": "Alice again"}]))
    profile_id = await db_session.scalar(select(UserProfile.id).where(UserProfile.user_id == alice))
    assert (await link_emby_accounts(db_session, [(profile_id, "emby-new")], admin_user_id=None))["linked"] == 1

    assert _of(await plan_of(db_session, alice), "movie_buff_1").reason is KeptBecause.PLAYS_ERASED
