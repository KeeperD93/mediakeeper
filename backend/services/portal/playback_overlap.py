"""Cross-player concurrency primitives over ``playback_sessions``.

These helpers underpin the ``secret_lonely`` and ``secret_sync`` trophies,
both of which need to know whether *another* player was watching at the
same wall-clock window. The collector polls every few seconds and persists one
row per session, so this module reads from the same table the rest of
the achievements pipeline already trusts — no new data dependency.

Two notes on the design:

* A player is named by the WHERE clause :func:`playback_owner.played_by` builds,
  never by a list of Emby ids: two live profiles can share one id, and only the
  clause knows the name that splits their rows. "Somebody else" is that clause
  negated, so both sides of every check agree on where one player stops and the
  next begins. Both columns the clause reads are ``NOT NULL``, so the negation
  stays a plain boolean.

* ``excl_filters`` (the global exclusion list maintained by the admin
  panel) is intentionally **not** applied to the cross-player side of
  these checks. The exclusions exist to scrub the *observed* player's
  activity from their own stats; whether their viewing happened to
  coincide with somebody else's is a fact of history regardless of
  whether the other party is on the exclusion list.

Date arithmetic is done in Python rather than via SQL ``+ INTERVAL`` so
the helpers behave identically on SQLite (tests) and PostgreSQL (prod).
A session whose ``ended_at`` is ``NULL`` (still active or never closed
by the collector) is treated as if it ran for ``OPEN_SESSION_FALLBACK``
past its ``started_at`` — the same 4h cap the collector itself uses to
reap orphaned rows.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.datetimes import to_utc
from models.playback_stats import PlaybackSession
from services.portal.playback_owner import player_key, shared_emby_ids

OPEN_SESSION_FALLBACK = timedelta(hours=4)


def _effective_end(started_at: datetime, ended_at: datetime | None) -> datetime:
    """Closed sessions use ``ended_at``; open ones get a bounded fallback."""
    return ended_at if ended_at is not None else started_at + OPEN_SESSION_FALLBACK


async def has_distinct_player_universe(db: AsyncSession) -> bool:
    """``True`` iff at least 2 distinct players have a recorded session.

    Anti-trivial guard for ``secret_lonely`` and ``secret_sync``: on a
    single-player instance both conditions would fire on every NYE
    session / every replay, which is not the intent of either trophy.
    Mirrors the arbitration applied to ``secret_king``.

    Two live profiles sharing one Emby id are two players, so the names of a
    shared id are counted apart; a player the media server renamed keeps one
    key, their id being theirs alone. The pairs are few — one per name an Emby
    account ever played under — so counting them in Python costs nothing.
    """
    shared = await shared_emby_ids(db)
    pairs = (await db.execute(
        select(PlaybackSession.user_id, func.lower(PlaybackSession.user_name)).distinct()
    )).all()
    return len({player_key(user_id, name, shared) for user_id, name in pairs}) >= 2


async def find_concurrent_other_player_session(
    db: AsyncSession,
    played,
    started_at: datetime,
    ended_at: datetime | None,
) -> bool:
    """Is there a session of a *different* player overlapping the window?

    Window: ``[started_at, _effective_end(started_at, ended_at)]``.
    A candidate row overlaps iff
    ``other.started_at < window_end`` AND
    ``_effective_end(other.started_at, other.ended_at) > window_start``.

    The pre-filter on ``other.started_at < window_end`` is pushed down to
    SQL to keep the candidate set small; the closing comparison uses the
    Python-side ``_effective_end`` so the NULL ``ended_at`` fallback
    behaves the same on SQLite and PostgreSQL.
    """
    window_start = to_utc(started_at)
    if window_start is None:
        return False
    window_end = _effective_end(window_start, to_utc(ended_at))

    candidates = (await db.execute(
        select(PlaybackSession.started_at, PlaybackSession.ended_at)
        .where(
            ~played,
            PlaybackSession.started_at < window_end,
        )
    )).all()

    for row_started, row_ended in candidates:
        other_start = to_utc(row_started)
        if other_start is None:
            continue
        other_end = _effective_end(other_start, to_utc(row_ended))
        if other_end > window_start:
            return True
    return False


async def has_same_item_other_player_overlap(
    db: AsyncSession,
    played,
) -> bool:
    """``True`` iff one of the player's sessions overlaps another player on the same item.

    Used by ``secret_sync``. ``played`` is the clause naming the observed
    player's rows, across however many devices they watched on. We fetch
    their sessions and the candidate set of "other player" sessions on the
    same ``item_id`` and zip them in Python — bounded per player, no SQL
    dialect-specific date arithmetic needed.
    """
    own_sessions = (await db.execute(
        select(
            PlaybackSession.item_id,
            PlaybackSession.started_at,
            PlaybackSession.ended_at,
        ).where(played)
    )).all()
    if not own_sessions:
        return False

    own_item_ids = {row.item_id for row in own_sessions if row.item_id}
    if not own_item_ids:
        return False

    other_sessions = (await db.execute(
        select(
            PlaybackSession.item_id,
            PlaybackSession.started_at,
            PlaybackSession.ended_at,
        ).where(
            PlaybackSession.item_id.in_(own_item_ids),
            ~played,
        )
    )).all()
    if not other_sessions:
        return False

    others_by_item: dict[str, list[tuple[datetime, datetime]]] = {}
    for row in other_sessions:
        ostart = to_utc(row.started_at)
        if ostart is None:
            continue
        oend = _effective_end(ostart, to_utc(row.ended_at))
        others_by_item.setdefault(row.item_id, []).append((ostart, oend))

    for row in own_sessions:
        astart = to_utc(row.started_at)
        if astart is None:
            continue
        aend = _effective_end(astart, to_utc(row.ended_at))
        for ostart, oend in others_by_item.get(row.item_id, ()):
            if astart < oend and aend > ostart:
                return True
    return False
