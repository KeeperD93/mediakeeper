"""One member, one evening or one announcement that fails does not keep the next ones waiting for ever."""
import logging
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from models.portal.event import EventStatus, MKEvent
from models.portal.poll import PollAnswer
from models.portal.profile import UserProfile
from models.user import User
from services.portal import gdpr, mk_events_opening
from services.portal.gdpr import purge_pending_deletions
from services.portal.mk_events import announce_open_rooms
from services.portal.polls import _settle, settle_polls
from services.scheduler import _handlers
from tests._gdpr_erased_helpers import gdpr_on, member
from tests._polls_helpers import add_poll


def _refuses(monkeypatch, module, name: str, is_refused) -> None:
    """The step works, but for the one it refuses."""
    real = getattr(module, name)

    async def step(db, *args, **kwargs):
        if is_refused(*args):
            raise ValueError("refused")
        return await real(db, *args, **kwargs)

    monkeypatch.setattr(module, name, step)


async def test_a_member_who_cannot_be_paid_holds_no_other_back(db_session, monkeypatch):
    members = [await member(db_session, f"alice-{n}", guid=None, overdue=False) for n in range(4)]
    ids = [user.id for user in members]
    poll = await add_poll(db_session, ends_in=timedelta(seconds=-1))
    db_session.add_all(PollAnswer(poll_id=poll, user_id=user_id, xp_due=True) for user_id in ids)
    await db_session.commit()
    _refuses(monkeypatch, _settle, "locked_profile", lambda user_id: user_id == ids[1])

    with pytest.raises(ValueError, match="refused"):
        await settle_polls(db_session)

    assert list(await db_session.scalars(select(PollAnswer.user_id))) == [ids[1]]


async def test_an_account_that_cannot_be_erased_holds_no_other_back(db_session, monkeypatch, caplog):
    await gdpr_on(db_session)
    for name in ("alice", "bob", "carol"):
        await member(db_session, name, guid=f"EMBY-{name}")
    _refuses(monkeypatch, gdpr, "prepare_erasure", lambda user: user.username == "alice")

    with caplog.at_level(logging.INFO), pytest.raises(ValueError, match="refused"):
        await purge_pending_deletions(db_session)

    assert list(await db_session.scalars(select(User.username))) == ["alice"]
    assert list(await db_session.scalars(select(UserProfile.display_name))) == ["alice"]


async def test_an_erasure_taken_back_during_the_pass_is_not_carried_out(db_session, monkeypatch):
    await gdpr_on(db_session)
    alice = await member(db_session, "alice", guid="EMBY-alice")
    bob = await member(db_session, "bob", guid="EMBY-bob")
    bob_id, real = bob.id, gdpr.prepare_erasure

    async def bob_changes_his_mind(db, user):
        if user.id == alice.id:
            (await db.get(User, bob_id)).pending_deletion_at = None
        await real(db, user)

    monkeypatch.setattr(gdpr, "prepare_erasure", bob_changes_his_mind)
    assert await purge_pending_deletions(db_session) == 1
    assert list(await db_session.scalars(select(User.username))) == ["bob"]


async def test_an_evening_that_cannot_be_told_holds_no_other_back(db_session, monkeypatch):
    soon = datetime.now(UTC) + timedelta(minutes=5)
    evenings = [MKEvent(title=f"Test Movie {n}", tmdb_ids=[], scheduled_at=soon, status=EventStatus.SCHEDULED.value) for n in range(3)]
    db_session.add_all(evenings)
    await db_session.commit()
    ids = [evening.id for evening in evenings]
    _refuses(monkeypatch, mk_events_opening, "_guests_outside", lambda event_id, _now: event_id == ids[0])

    with pytest.raises(ValueError, match="refused"):
        await announce_open_rooms(db_session)

    still_to_tell = select(MKEvent.id).where(MKEvent.announced_for.is_(None))
    assert list(await db_session.scalars(still_to_tell)) == [ids[0]]


@pytest.mark.parametrize("handler, steps", [
    ("_handler_portal_announcements", [
        "services.portal.server_notifications.announce_live_news",
        "services.portal.server_notifications.announce_new_version",
        "services.portal.account_notifications.warn_of_ending_access",
        "services.portal.follows.announce_releases",
        "services.portal.polls.announce_polls",
    ]),
    ("_handler_progress_notifications", [
        "services.portal.progress_notifications.announce_started_boosts",
        "services.portal.progress_notifications.announce_month_recap",
        "services.portal.year_in_review.announce_year_in_review",
        "services.portal.progress_notifications.announce_top3_entries",
        "services.portal.progress_notifications.warn_streaks_about_to_break",
    ]),
    ("_handler_library_notifications", [
        "services.portal.library_notifications.announce_library_arrivals",
        "services.portal.follows.announce_new_episodes",
    ]),
])
async def test_an_announcement_that_fails_holds_no_other_back(db_session, monkeypatch, handler, steps):
    """Each of them in turn; the task still ends in error, so that it is told of and tried again."""
    for failing in steps:
        said = {step: AsyncMock(return_value=0) for step in steps}
        said[failing].side_effect = ValueError("refused")
        for step, mock in said.items():
            monkeypatch.setattr(step, mock)

        with pytest.raises(ValueError, match="refused"):
            await getattr(_handlers, handler)(db_session)

        for mock in said.values():
            mock.assert_awaited_once()
