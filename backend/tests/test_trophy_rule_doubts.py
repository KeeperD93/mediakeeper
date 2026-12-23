"""What was lost since a trophy was earned: the date worked out from the rest would be a wrong one."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import update

from constants.requests import REQUEST_APPROVED, REQUEST_REJECTED
from models.portal.event import MKEvent, MKEventInvitation
from models.portal.profile import UserProfile
from models.portal.request import MediaRequest
from models.portal.xp_ledger import XpLedger
from services.portal.gdpr_erased import prepare_erasure
from services.portal.mk_events_crud import cancel_event
from services.portal.mk_events_members import respond
from services.portal.trophy_rules import RULES
from services.portal.trophy_rules._player import OtherPlay, Others, Title
from tests._portal_profile_helpers import make_portal_user
from tests._trophy_loss_helpers import DAY, HOUR, NOON, dates_of
from tests._trophy_rule_helpers import a_play, player_of


@pytest.mark.asyncio
@pytest.mark.parametrize("gone", ["private", "switched off", "erased"])
async def test_the_months_after_a_rival_left_the_ranking_have_no_date(db_session, gone):
    """He was ahead from March: without him, those months look won."""
    alice, _ = await make_portal_user(db_session, username="alice")
    bob, _ = await make_portal_user(db_session, username="bob")
    carol, _ = await make_portal_user(db_session, username="carol")
    db_session.add_all([
        XpLedger(user_id=user.id, action="watch_movie", reference=f"test-{month}", xp=xp, created_at=datetime(2025, month, 15, tzinfo=UTC))
        for month in range(1, 5) for user, xp in ((alice, 500), (carol, 100), *(((bob, 900),) if month > 2 else ()))
    ])
    await db_session.commit()
    won = [datetime(2025, 2, 1, tzinfo=UTC), datetime(2025, 3, 1, tzinfo=UTC)]
    assert await dates_of(db_session, alice, "leaderboard_first") == won

    if gone == "erased":
        await prepare_erasure(db_session, bob)
        await db_session.delete(bob)
    else:
        field = {"is_public": False} if gone == "private" else {"account_active": False}
        await db_session.execute(update(UserProfile).where(UserProfile.user_id == bob.id).values(**field))
    await db_session.commit()

    assert await dates_of(db_session, alice, "leaderboard_first") == [
        *(won if gone != "erased" else [None, None]), None, None,
    ]


async def _evening(db, host, guest, at: datetime) -> MKEvent:
    evening = MKEvent(
        creator_user_id=host.id, title="Test evening", tmdb_ids=[], scheduled_at=at, room_opened_at=at - timedelta(minutes=10),
    )
    db.add(evening)
    await db.flush()
    db.add(MKEventInvitation(event_id=evening.id, user_id=guest.id, status="accepted", seat_index=1))
    await db.commit()
    return evening


@pytest.mark.asyncio
@pytest.mark.parametrize("afterwards", ["the guest declines", "the host cancels", "the guest erases their account"])
async def test_an_evening_that_lost_its_guest_leaves_no_date_after_it(db_session, afterwards):
    """It took place all the same, and the trophy came with it."""
    alice, _ = await make_portal_user(db_session, username="alice")
    bob, _ = await make_portal_user(db_session, username="bob")
    carol, _ = await make_portal_user(db_session, username="carol")
    await _evening(db_session, alice, carol, NOON)
    second = await _evening(db_session, alice, bob, NOON + DAY)
    await _evening(db_session, alice, carol, NOON + DAY * 2)
    opened = [NOON + DAY * n - timedelta(minutes=10) for n in range(3)]
    assert await dates_of(db_session, alice, "events_created") == opened

    if afterwards == "the guest declines":
        assert "error" not in await respond(db_session, second.id, bob.id, "decline")
    elif afterwards == "the host cancels":
        assert "error" not in await cancel_event(db_session, second.id, alice.id)
    else:
        await db_session.delete(bob)
        await db_session.commit()

    assert await dates_of(db_session, alice, "events_created") == [opened[0], None]


@pytest.mark.asyncio
@pytest.mark.parametrize("before", [
    {"auto_approved": True}, {"approved_by": True}, {"available_at": NOON}, {"retry_count": 1},
])
async def test_a_request_refused_once_accepted_leaves_no_date_after_it(db_session, before):
    alice, _ = await make_portal_user(db_session, username="alice")
    boss, _ = await make_portal_user(db_session, username="boss", role="admin")
    if "approved_by" in before:
        before = {"approved_by": boss.id}

    def request(n: int, status: str, **fields) -> MediaRequest:
        return MediaRequest(
            user_id=alice.id, tmdb_id=n, media_type="movie", title="Test Movie", status=status, created_at=NOON + DAY * n, **fields,
        )

    # One refused at once never counted.
    db_session.add_all([request(0, REQUEST_REJECTED), *(request(n, REQUEST_APPROVED, auto_approved=True) for n in (1, 3))])
    await db_session.commit()
    assert await dates_of(db_session, alice, "requests_approved") == [NOON + DAY, NOON + DAY * 3]

    db_session.add(request(2, REQUEST_REJECTED, **before))
    await db_session.commit()
    assert await dates_of(db_session, alice, "requests_approved") == [NOON + DAY, None]


@pytest.mark.parametrize("key", ["secret_sync", "secret_pilot", "secret_lonely"])
def test_a_play_of_somebody_else_without_a_start_leaves_no_date(key):
    """He may have been there first, or at the same time."""
    eve = datetime(2025, 12, 31, 20, tzinfo=UTC)
    alice = [a_play(eve, ended_at=eve + HOUR)]
    fresh = {"item-1": Title(None, None, eve - DAY, None, removed=False)}
    bob = OtherPlay("emby-bob", "bob", "item-1", eve + HOUR / 2, eve + HOUR)
    later = bob._replace(started_at=eve + DAY * 9, ended_at=eve + DAY * 9 + HOUR)
    other = bob if key == "secret_sync" else later

    def read(*plays: OtherPlay) -> tuple:
        return tuple(RULES[key].read(player_of(alice, others=Others(plays), titles=fresh)).steps)

    assert read(other) == (eve + HOUR / 2 if key == "secret_sync" else eve,)
    assert read(other, bob._replace(started_at=None)) == (None,)
