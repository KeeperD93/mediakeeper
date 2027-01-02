"""What a member does beside watching asks only the trophies no play can move: the others read the history of everybody."""
import ast
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import event, func, select

from constants.xp_actions import DAILY_VISIT_XP_ACTION
from models.playback_stats import PlaybackSession
from models.portal.achievement import Achievement, UserAchievement
from models.portal.chat import ChatMessage, ChatRoom
from models.portal.xp_ledger import XpLedger
from services.portal.achievements import (
    BESIDE_WATCHING,
    safe_check_all_achievements,
    seed_achievements,
)
from services.portal.trophy_rules import _load
from tests._portal_profile_helpers import make_portal_user

BACKEND = Path(__file__).resolve().parents[1]
# What can move any trophy: a play that ends, a history brought in, or a check asked for itself.
WHOLE = {"playback_close", "emby_import", "manual_check", "admin_recheck", "after_recalculation"}


def _checks() -> dict[str, str | None]:
    """Every check the server starts, by the source it gives, with what it asks."""
    found = {}
    for path in [*(BACKEND / "api").rglob("*.py"), *(BACKEND / "services").rglob("*.py")]:
        if path.name == "achievements.py" and path.parent.name == "portal" and path.parent.parent.name == "services":
            continue  # where it is written
        text = path.read_text(encoding="utf-8")
        if "safe_check_all_achievements" not in text:
            continue
        for call in [node for node in ast.walk(ast.parse(text)) if isinstance(node, ast.Call)]:
            named = [part for part in (call.func, *call.args) if "safe_check_all_achievements" in ast.unparse(part) and not isinstance(part, ast.Call)]
            if named:
                given = {one.arg: one.value for one in call.keywords}
                [source] = [one.value for one in (given.get("source"), *call.args) if isinstance(one, ast.Constant) and isinstance(one.value, str)]
                found[source] = ast.unparse(given["only"]) if "only" in given else None
    return found


def test_only_what_can_move_any_trophy_asks_them_all():
    checks = _checks()
    assert {source for source, only in checks.items() if only is None} == WHOLE
    assert {"chat_message", "request_created", "list_items_added", "poll_answered", "avatar_changed"} <= checks.keys() - WHOLE


@pytest.fixture
async def chatty(db_session) -> tuple[int, int]:
    """A member one message away from a trophy, with plays of their own, and the room."""
    await seed_achievements(db_session)
    alice, profile = await make_portal_user(db_session, username="alice")
    room = ChatRoom(type="lounge", name="lounge")
    db_session.add(room)
    await db_session.flush()
    wanted = await db_session.scalar(select(func.min(Achievement.threshold)).where(Achievement.condition_type == "chat_messages"))
    db_session.add_all(ChatMessage(room_id=room.id, user_id=alice.id, content="Hello") for _ in range(wanted - 1))
    now = datetime.now(UTC)
    db_session.add(PlaybackSession(
        session_key="play", user_id=profile.emby_user_id, user_name="alice", item_id="movie-1", item_name="Test Movie", item_type="Movie",
        started_at=now, completed_at=now, ended_at=now, watched_seconds=6000, is_active=False,
    ))
    await db_session.commit()
    return alice.id, room.id


async def _held(db, user_id: int) -> set[str]:
    return set(await db.scalars(
        select(Achievement.condition_type).join(UserAchievement, UserAchievement.achievement_id == Achievement.id)
        .where(UserAchievement.user_id == user_id, UserAchievement.unlocked.is_(True))
    ))


async def test_a_message_gives_its_trophy_and_reads_no_play(db_session, chatty):
    alice, room = chatty
    asked = []
    event.listen(db_session.bind.sync_engine, "before_cursor_execute", lambda *args: asked.append(args[2]))

    await safe_check_all_achievements(db_session, alice, "chat_message", only=BESIDE_WATCHING, silent=False)
    assert "chat_messages" not in await _held(db_session, alice)

    db_session.add(ChatMessage(room_id=room, user_id=alice, content="One more"))
    await db_session.commit()
    given = await safe_check_all_achievements(db_session, alice, "chat_message", only=BESIDE_WATCHING, silent=False)
    assert given and "chat_messages" in await _held(db_session, alice)
    assert [one for one in asked if "playback_" in one or "library_titles" in one] == []


async def test_who_watches_nothing_gets_the_trophies_of_the_month_that_ended(db_session, chatty):
    """Visits and requests count in the ranking too, and no play would ever come to give them."""
    alice, _ = chatty
    bob, _ = await make_portal_user(db_session, username="bob")
    last_month = datetime.now(UTC).replace(day=1, hour=12) - timedelta(days=10)
    db_session.add_all(
        XpLedger(user_id=who, action=DAILY_VISIT_XP_ACTION, reference=f"visit-{who}", xp=xp, created_at=last_month)
        for who, xp in ((alice, 20), (bob.id, 5))
    )
    await db_session.commit()
    await safe_check_all_achievements(db_session, alice, "chat_message", only=BESIDE_WATCHING, silent=False)
    assert {"leaderboard_first", "leaderboard_top3", "leaderboard_top5", "leaderboard_top10"} <= await _held(db_session, alice)


async def test_the_ranking_is_read_once_a_minute_for_everybody(db_session, chatty, monkeypatch):
    """Read again at each message, it held back a chat of forty members."""
    alice, _ = chatty
    read = AsyncMock(return_value={})
    monkeypatch.setattr(_load, "finished_month_rankings", read)
    for _ in range(5):
        await safe_check_all_achievements(db_session, alice, "chat_message", only=BESIDE_WATCHING, silent=False)
    assert read.await_count == 1
    # A recalculation reads what the database holds.
    await _load.load_player(db_session, alice, ["leaderboard_first"], dated=True)
    assert read.await_count == 2


async def test_a_play_that_ends_still_asks_them_all(db_session, chatty):
    alice, _ = chatty
    await safe_check_all_achievements(db_session, alice, "chat_message", only=BESIDE_WATCHING, silent=False)
    assert "secret_first_play" not in await _held(db_session, alice)
    await safe_check_all_achievements(db_session, alice, "playback_close", silent=False)
    assert "secret_first_play" in await _held(db_session, alice)
