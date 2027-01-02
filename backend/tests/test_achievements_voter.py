"""Model Citizen: the trophies of the members who answer polls."""
import pytest

from api.portal import polls as polls_routes
from models.portal.xp_ledger import XpLedger
from services.portal.achievements import check_all_achievements, seed_achievements
from services.portal.polls import settle_polls
from tests._polls_helpers import NAMED, add_poll, answered, ended
from tests._portal_profile_helpers import make_portal_user

pytestmark = pytest.mark.asyncio


async def _won(db_session, user_id: int) -> set[str]:
    return {won["achievement_id"] for won in await check_all_achievements(db_session, user_id) if won["achievement_id"].startswith("voter_")}


@pytest.mark.parametrize(("paid", "won"), [
    (0, set()), (1, {"voter_1"}), (9, {"voter_1"}), (10, {"voter_1", "voter_2"}), (25, {"voter_1", "voter_2", "voter_3"}),
])
async def test_the_trophies_count_the_answers_that_paid(client, db_session, paid, won):
    alice, _ = await make_portal_user(db_session, username="alice")
    await seed_achievements(db_session)
    db_session.add_all([XpLedger(user_id=alice.id, action="poll_answered", reference=f"{n:032x}", xp=100) for n in range(paid)])
    db_session.add(XpLedger(user_id=alice.id, action="daily_login", reference="2026-01-01", xp=10))
    await db_session.commit()
    assert await _won(db_session, alice.id) == won


async def test_an_anonymous_poll_counts_once_it_is_over_and_one_for_the_team_never(client, db_session):
    alice, _ = await make_portal_user(db_session, username="alice", role="moderator")
    await seed_achievements(db_session)
    kept, team = await add_poll(db_session), await add_poll(db_session, question="Another?", audience="staff", **NAMED)
    await answered(client, "alice", kept, [0])
    await answered(client, "alice", team, [0], key=None)
    assert await _won(db_session, alice.id) == set()
    await ended(db_session, team)
    assert await _won(db_session, alice.id) == set()
    await ended(db_session, kept)
    assert await _won(db_session, alice.id) == {"voter_1"}


@pytest.mark.parametrize(("settings", "looked_at"), [(NAMED, 1), ({}, 0), ({"anonymous": False}, 0)])
async def test_nothing_is_looked_for_when_the_names_are_kept(client, db_session, monkeypatch, settings, looked_at):
    """The activity feed shows a trophy with its time: next to the numbers, it would name who answered."""
    alice, _ = await make_portal_user(db_session, username="alice")
    asked = []

    async def look(user_id: int, source: str, **_) -> None:
        asked.append((user_id, source))

    monkeypatch.setattr(polls_routes, "safe_check_all_achievements_in_new_session", look)
    poll_id = await add_poll(db_session, **settings)
    for picks in ([0], [1]):  # the second changes the first, and pays nothing
        assert (await answered(client, "alice", poll_id, picks, **({"key": None} if settings else {})))[0] == 200
    await ended(db_session, poll_id)
    assert await settle_polls(db_session) == 0
    assert asked == [(alice.id, "poll_answered")] * looked_at
