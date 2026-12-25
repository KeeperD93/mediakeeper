"""Plays watched to the end and paid, then the dates a trophy rule still gives."""
from datetime import UTC, datetime, timedelta

from models.playback_stats import (
    PlaybackCompletion,
    PlaybackPauseEvent,
    PlaybackSession,
)
from models.portal.xp_ledger import XpLedger
from services.portal.trophy_rules import RULES, load_player

NOON = datetime(2026, 3, 10, 12, tzinfo=UTC)
DAY = timedelta(days=1)
HOUR = timedelta(hours=1)
# What the XP of a watched title says of it, today and under the former rule.
REFERENCES = ("{item}:c{id}", "{item}:{day}", "{item}")


async def dates_of(db, user, key: str) -> list:
    player = await load_player(db, user.id, [key], dated=True)
    return list(RULES[key].read(player).steps)


async def watch(
    db, user, *days: int, item: str = "film-{user}-{n}", emby_id: str | None = None, reference: str = REFERENCES[0],
    to_the_end: bool = True,
) -> None:
    """One film a day, watched ``to_the_end`` and paid; a pause of three minutes in each."""
    for n in days:
        at, item_id = NOON + DAY * n, item.format(user=user.username, n=n)
        who = {"user_id": emby_id or f"emby-{user.username}", "user_name": user.username}
        what = {"item_id": item_id, "item_name": "Test Movie", "item_type": "Movie"}
        play = PlaybackSession(
            session_key=f"{user.username}-{item_id}-{n}", started_at=at, last_seen_at=at + HOUR, ended_at=at + HOUR,
            completed_at=at + HOUR if to_the_end else None, watched_seconds=3600, measured=True, is_active=False, **what, **who,
        )
        db.add(play)
        await db.flush()
        if not to_the_end:
            continue
        done = PlaybackCompletion(
            session_id=play.id, runtime_seconds=3600, watched_seconds=3600, completed_at=at + HOUR, **what, **who,
        )
        db.add_all([done, PlaybackPauseEvent(
            session_key=play.session_key, pause_started_at=at, resumed_at=at + timedelta(minutes=3),
            duration_seconds=180, **what, **who,
        )])
        await db.flush()
        db.add(XpLedger(
            user_id=user.id, action="watch_movie", reference=reference.format(item=item_id, id=done.id, day=at.date()),
            xp=40, created_at=at + HOUR,
        ))
    await db.commit()
