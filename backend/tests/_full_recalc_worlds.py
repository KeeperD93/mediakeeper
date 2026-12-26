"""Drawn worlds where every trophy was earned, then what may happen in one.

The trophies the rules of today give are won and paid before the update. In a world told in full, every play
has its start and its end, and every title is known: a single play without a start keeps its player from losing
anything, and nothing could then be seen to go.
"""
import json
import random
from collections import Counter
from datetime import date, datetime, timedelta

from sqlalchemy import delete, func, select, update

from constants.streak_pauses import ORIGIN_AUTO
from models.library_title import LibraryTitle
from models.playback_stats import (
    PlaybackCompletion,
    PlaybackPauseEvent,
    PlaybackSession,
)
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.event import MKEvent, MKEventInvitation
from models.portal.profile import UserProfile
from models.portal.xp_ledger import XpLedger
from services.portal.achievements import seed_achievements
from services.portal.full_recalc import plan_all
from services.portal.playback_owner import load_bearers
from services.portal.streak_pauses import STREAK_PAUSES_KEY
from services.settings import set_setting
from tests._full_recalc_events import EVENTS, LONG_AGO, a_rival_gone_private
from tests._full_recalc_helpers import (
    HOUR,
    MINUTE,
    UPDATED,
    WON,
    hold,
    there_since,
    updated,
)
from tests._trophy_history_helpers import TICKS, make_history
from tests._zone_correction_helpers import save_zone


async def _pay_everybody(db) -> None:
    """As the collector does: a line for each title watched to the end, to whoever watched it."""
    plays = (await db.scalars(select(PlaybackSession).where(PlaybackSession.completed_at.is_not(None), ~PlaybackSession.session_key.startswith("js_")))).all()
    db.add_all(done := [PlaybackCompletion(
        session_id=play.id, user_id=play.user_id, user_name=play.user_name, item_id=play.item_id, item_type=play.item_type, item_name=play.item_name,
        runtime_seconds=5400, watched_seconds=5400, exclusive_seconds=5400, completed_at=play.completed_at,
    ) for play in plays])
    await db.flush()
    owners = {bearer: account for account, bearers in (await load_bearers(db)).items() for bearer in bearers}
    paid = Counter()
    for title in done:
        if owner := owners.get((title.user_id, title.user_name)):
            action = "watch_movie" if title.item_type == "Movie" else "watch_episode"
            db.add(XpLedger(user_id=owner, action=action, reference=f"{title.item_id}:c{title.id}", xp=30, created_at=title.completed_at))
            paid[owner] += 30
    for user_id, xp in paid.items():
        await db.execute(update(UserProfile).where(UserProfile.user_id == user_id).values(xp=xp))


async def _tell_in_full(db, rng) -> None:
    """No play without a start, an end or a length, and no title nobody knows."""
    await db.execute(delete(PlaybackSession).where(PlaybackSession.started_at.is_(None)))
    await db.execute(update(PlaybackSession).where(PlaybackSession.ended_at.is_(None)).values(ended_at=PlaybackSession.last_seen_at))
    await db.execute(update(PlaybackSession).where(func.coalesce(PlaybackSession.duration_ticks, 0) == 0).values(duration_ticks=7200 * TICKS))
    known = {title.emby_item_id: title for title in await db.scalars(select(EmbyTmdbIndex))}
    plays = await db.execute(select(
        PlaybackSession.item_id, PlaybackSession.item_name, PlaybackSession.item_type, PlaybackSession.series_id, PlaybackSession.series_name,
    ).distinct())
    titles = {(play.item_id, play.item_name, "movie") if play.item_type == "Movie" else (play.series_id, play.series_name, "tv") for play in plays}
    for n, (item_id, name, kind) in enumerate(sorted(title for title in titles if title[0])):
        if item_id not in known:
            db.add(title := EmbyTmdbIndex(emby_item_id=item_id, tmdb_id=9000 + n, media_type=kind, collection_id=n // 6 if kind == "movie" and n % 3 else None))
            known[item_id] = title
        title = known[item_id]
        title.title, title.enriched_at, title.genre_ids = name, LONG_AGO, rng.sample((27, 10749, 10751, 12, 28, 18, 35), 2)
        title.christmas = kind == "movie" and rng.random() < 0.1
        title.production_year = title.production_year or rng.randint(1950, 2024)
        title.original_language = title.original_language or rng.choice(("fr", "en", "ja"))
        title.date_created = title.date_created or LONG_AGO + timedelta(days=rng.randrange(700))
    await db.flush()


async def _pause_now_and_then(db, rng) -> None:
    """The server was down a few days, every other week."""
    days = [date(2024, 1, 10) + timedelta(days=14 * n) for n in range(28)]
    await set_setting(db, STREAK_PAUSES_KEY, json.dumps([
        {"start": day.isoformat(), "end": (day + timedelta(days=rng.randrange(1, 5))).isoformat(), "origin": ORIGIN_AUTO, "created_at": LONG_AGO.isoformat()}
        for day in days
    ]), commit=False)


async def _evenings_with(db, host: int, guest: int, count: int) -> None:
    for n in range(count):
        at = LONG_AGO + timedelta(days=500 + n)
        db.add(evening := MKEvent(creator_user_id=host, title="Test Night", tmdb_ids=[], scheduled_at=at, status="scheduled", room_opened_at=at - 10 * MINUTE, kind="private"))
        await db.flush()
        db.add(MKEventInvitation(event_id=evening.id, user_id=guest, status="accepted", seat_index=1, responded_at=at - HOUR))


async def _borne_otherwise(db, bears: dict[str, str], **instead: str) -> None:
    """The plays and the pauses that bear this id, or this name, bear another."""
    for model in (PlaybackSession, PlaybackPauseEvent):
        await db.execute(update(model).filter_by(**bears).values(**instead))


async def _as_if_imported(db, rng, share: float) -> None:
    """Some of the plays, that no XP tells of."""
    ids = [one for one in await db.scalars(select(PlaybackSession.id).order_by(PlaybackSession.id)) if rng.random() < share]
    await db.execute(update(PlaybackSession).where(PlaybackSession.id.in_(ids)).values(
        session_key="js_" + PlaybackSession.session_key, measured=False, runtime_ticks=PlaybackSession.duration_ticks,
    ))


async def a_world(db, event: str, seed: int, rng: random.Random, plays: int, *, in_full: bool) -> dict[str, int]:
    await seed_achievements(db)
    who = await make_history(db, seed, plays=plays)
    if event != "an_account_no_more_shared":
        await db.execute(update(UserProfile).where(UserProfile.user_id == who["carol"]).values(emby_user_id="emby-carol"))
        await _borne_otherwise(db, {"user_name": "carol"}, user_id="emby-carol")
    if event.startswith("linked_"):  # or her name would still claim her plays
        await _borne_otherwise(db, {"user_id": "emby-alice"}, user_name="Alice D.")
    if in_full:
        await _tell_in_full(db, rng)
    if event == "a_season_more_of_each_series":
        await db.execute(update(LibraryTitle).values(arrived_at=UPDATED))
    if event == "a_rival_back":
        await a_rival_gone_private(db, rng, who)
    if seed % 2 or event.startswith("an_import"):
        await _as_if_imported(db, rng, 1 if event == "linked_to_another_account" else 0.4)  # all of them: nothing else tells of an import
    if seed % 3 or "zone" in event:
        await save_zone(db, "Europe/Paris", saved_at=LONG_AGO)
    if event == "pauses_taken_away":
        await _pause_now_and_then(db, rng)
    await _evenings_with(db, who["alice"], who["bob"], 5)
    await _pay_everybody(db)
    await there_since(db)
    return who


async def earn_everything(db) -> dict[tuple[int, str], datetime]:
    """Every trophy the rules give there, held and paid before the update."""
    earned = {(plan.user_id, one.achievement_id): min(one.at or WON, WON) for plan in (await plan_all(db)).players for one in plan.given}
    await updated(db, at=UPDATED, history=LONG_AGO)
    for (user_id, trophy_id), at in earned.items():
        await hold(db, user_id, trophy_id, at)
    return earned


async def taken_by_mistake(db, event: str, seed: int, plays: int = 300, *, in_full: bool = True) -> list[tuple[str, str, str]]:
    """``(member, trophy, reason)``."""
    rng = random.Random(seed)
    who = await a_world(db, event, seed, rng, plays, in_full=in_full)
    earned = await earn_everything(db)
    before = await plan_all(db)
    assert len(earned) > 50 and before.failed == () and not any(plan.taken for plan in before.players)

    await EVENTS[event](db, rng, who)
    await db.commit()

    plan = await plan_all(db)
    assert plan.failed == ()
    names = {user_id: name for name, user_id in who.items()}
    return [(names[one.user_id], gone.achievement_id, gone.reason.value) for one in plan.players for gone in one.taken]
