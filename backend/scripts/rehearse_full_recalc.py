"""Rehearses the full recalculation of trophies and XP on a made-up installation, simulated, applied then undone: how
long each takes, how much memory, how long the server would have been kept waiting meanwhile, how large the copy is
that it is undone from, and whether everybody then has back what they had.

    MK_TEST_POSTGRES_URL=postgresql://user:password@localhost:5432/postgres python -m scripts.rehearse_full_recalc

From ``backend/``. Name a server made for tests: the database named by ``--database`` is dropped, filled,
then dropped again. ``--members`` and ``--plays`` say how large. The backup made before applying needs ``pg_dump``, and
goes to a folder that is deleted at the end: ``--no-backup`` does without. ``--in-the-loop`` only plans, as the server
must not.
"""
import argparse
import asyncio
import os
import sys
import tempfile
import threading
import time
from collections.abc import Awaitable
from datetime import UTC, datetime
from pathlib import Path

# As everywhere, a few watch a lot: a quarter of all the plays.
HEAVY, THEIR_SHARE = 10, 4

FILL = (
    """INSERT INTO library_cache (lib_id, name, collection_type, complete_readings, quiet_readings, listed_at, updated_at)
       VALUES ('shows', 'Test Shows', 'tvshows', 168, 50, now(), now()), ('films', 'Test Films', 'movies', 168, 50, now(), now())""",
    """INSERT INTO library_titles (library_id, item_id, item_type, name, series_id, series_key, season_number, episode_number, runtime_ticks,
                                   tmdb_id, is_4k, arrived_at, missed_readings)
       SELECT 'shows', 'i' || n, 'Episode', 'Story ' || n, 's' || n / 50, 'testseries' || n / 50, n / 10 % 5 + 1, n % 10 + 1, 24000000000,
              n / 50 + 1, false, now() - interval '400 days', 0 FROM generate_series(0, 49999) n""",
    """INSERT INTO library_titles (library_id, item_id, item_type, name, runtime_ticks, tmdb_id, is_4k, arrived_at, missed_readings)
       SELECT 'films', 'f' || n, 'Movie', 'Test Movie ' || n, 24000000000, 900000 + n, false, now() - interval '400 days', 0
       FROM generate_series(1, 5000) n""",
    """INSERT INTO emby_tmdb_index (emby_item_id, tmdb_id, media_type, title, production_year, original_language, genre_ids, christmas,
                                    date_created, enriched_at, updated_at)
       SELECT 's' || n, n + 1, 'tv', 'Test Series ' || n, 1970 + n % 55, 'en', '[18]'::json, false, now() - interval '900 days', now(), now()
       FROM generate_series(0, 999) n
       UNION ALL
       SELECT 'f' || n, 900000 + n, 'movie', 'Test Movie ' || n, 1950 + n % 75, 'fr', '[27]'::json, false, now() - interval '900 days', now(), now()
       FROM generate_series(1, 5000) n""",
    """INSERT INTO users (id, username, hashed_password, is_active, must_change_password, created_at)
       SELECT n, 'member' || n, 'x', true, false, now() - interval '900 days' FROM generate_series(1, {members}) n""",
    """INSERT INTO user_profiles (user_id, display_name, role, emby_user_id, source, xp, level, account_active, is_public, created_at)
       SELECT n, 'member' || n, 'viewer', 'emby-' || n, 'emby', 5000, 9, true, true, now() - interval '900 days' FROM generate_series(1, {members}) n""",
    # One play in four is of a film, one in seven was given up, one in fifty is imported without a length.
    """INSERT INTO playback_sessions (session_key, user_id, user_name, item_id, item_name, item_type, series_name, series_id, season_number,
                                      episode_number, library_id, library_name, genres, resolution, audio_language, subtitle_language, file_name,
                                      duration_ticks, position_ticks, started_at, last_seen_at, ended_at, completed_at, is_active, measured,
                                      watched_seconds, exclusive_seconds, watched_by_hour)
       SELECT CASE WHEN n % 50 = 0 THEN 'js_' ELSE 'p' END || u || '-' || n, 'emby-' || u, 'member' || u,
              CASE WHEN film THEN 'f' || title % 5000 + 1 ELSE 'i' || title END, CASE WHEN film THEN 'Test Movie ' || title % 5000 + 1 ELSE 'Story ' || title END,
              CASE WHEN film THEN 'Movie' ELSE 'Episode' END, CASE WHEN NOT film THEN 'Test Series ' || title / 50 END, CASE WHEN NOT film THEN 's' || title / 50 END,
              CASE WHEN NOT film THEN title / 10 % 5 + 1 END, CASE WHEN NOT film THEN title % 10 + 1 END,
              CASE WHEN film THEN 'films' ELSE 'shows' END, CASE WHEN film THEN 'Test Films' ELSE 'Test Shows' END,
              'Drama,Horror', '1080p', 'fre', 'eng', 'a.mkv', CASE WHEN n % 50 = 0 THEN 0 ELSE 24000000000 END, 24000000000,
              at, at + interval '40 minutes', at + interval '40 minutes', CASE WHEN n % 7 <> 0 AND n % 50 <> 0 THEN at + interval '40 minutes' END,
              false, n % 50 <> 0, 2400, 2400, json_build_object(to_char(at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24'), 2400)
       FROM (SELECT u, n, n % 4 = 0 AS film, (u * 53 + n) % 50000 AS title,
                    now() - interval '880 days' + (n * (870.0 / c)) * interval '1 day' + (u % 24) * interval '1 hour' AS at
             FROM (SELECT u, CASE WHEN u <= {heavy} THEN {theirs} ELSE {others} END AS c FROM generate_series(1, {members}) u) member,
                  generate_series(0, c - 1) n) play""",
    """INSERT INTO playback_completions (session_id, user_id, user_name, item_id, item_type, item_name, series_name, series_id, season_number,
                                         episode_number, library_name, library_id, runtime_seconds, watched_seconds, exclusive_seconds, completed_at, source)
       SELECT id, user_id, user_name, item_id, item_type, item_name, series_name, series_id, season_number, episode_number, library_name, library_id,
              2400, 2400, 2400, completed_at, 'live' FROM playback_sessions WHERE completed_at IS NOT NULL""",
    # Paid by the former rule, for what was only begun as well; one gain in five hundred lost its play.
    """INSERT INTO xp_ledger (user_id, action, reference, xp, created_at)
       SELECT substr(user_id, 6)::int, CASE WHEN item_type = 'Movie' THEN 'watch_movie' ELSE 'watch_episode' END,
              CASE WHEN id % 500 = 0 THEN 'gone' ELSE '' END || item_id || ':' || to_char(ended_at AT TIME ZONE 'UTC', 'YYYY-MM-DD'), 10, ended_at
       FROM playback_sessions ON CONFLICT DO NOTHING""",
    # A trophy in three, won in the past two years.
    """INSERT INTO user_achievements (user_id, achievement_id, progress, unlocked, unlocked_at, notified)
       SELECT u, id, threshold, true, now() - (u * 7 + rank * 13) % 800 * interval '1 day', true
       FROM (SELECT id, threshold, row_number() OVER (ORDER BY id) AS rank FROM achievements) trophy, generate_series(1, {members}) u
       WHERE (u + rank) % 3 = 0""",
    """INSERT INTO xp_ledger (user_id, action, reference, xp, created_at)
       SELECT held.user_id, 'achievement_unlocked', 'ach:' || held.achievement_id, trophy.xp_reward, held.unlocked_at
       FROM user_achievements held JOIN achievements trophy ON trophy.id = held.achievement_id""",
    # Closed, and on its clock: nothing is applied otherwise.
    """INSERT INTO settings (key, value) VALUES ('portal.recalc_awaited_since', now()::text), ('portal.xp_history_start', (now() - interval '900 days')::text),
                                                ('maintenance.enabled', 'true'), ('system.timezone', 'Europe/Paris')""",
)
# All that a recalculation writes of the members, and that undoing it gives back.
WHAT_THEY_HAVE = """
    SELECT md5(string_agg(line, '|' ORDER BY line)) FROM (
        SELECT ROW(user_id, achievement_id, progress, unlocked, unlocked_at, notified, window_due)::text AS line FROM user_achievements
        UNION ALL SELECT ROW(user_id, action, reference, xp, created_at)::text FROM xp_ledger
        UNION ALL SELECT ROW(user_id, xp, level, selected_title, avatar_effect, selected_badges::text)::text FROM user_profiles
    ) everything
"""


def _server() -> str:
    server = os.getenv("MK_TEST_POSTGRES_URL")
    if not server:
        sys.exit("MK_TEST_POSTGRES_URL names no PostgreSQL server.")
    return server


async def _fill(members: int, plays: int) -> None:
    from sqlalchemy import text

    import main  # noqa: F401 -- every table
    from core.database import AsyncSessionLocal, engine
    from models.base import Base
    from services.portal.achievements_seed import seed_achievements

    heavy = min(HEAVY, members)
    theirs = max(1, plays // THEIR_SHARE // heavy)
    others = max(1, (plays - heavy * theirs) // max(1, members - heavy))
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with AsyncSessionLocal() as db:
        await seed_achievements(db)
        for statement in FILL:
            await db.execute(text(statement.format(members=members, heavy=heavy, theirs=theirs, others=others).replace(":", "\\:")))
        await db.commit()
    async with engine.connect() as connection:
        await (await connection.execution_options(isolation_level="AUTOCOMMIT")).execute(text("VACUUM ANALYZE"))


async def _timed[T](what: Awaitable[T]) -> tuple[T, float, float, float]:
    """What it answers, how long it took, the longest the loop was held, and the share of the time it was."""
    import psutil

    process, lags, over = psutil.Process(), [], threading.Event()
    most = [process.memory_info().rss]

    def weigh() -> None:
        while not over.wait(0.2):
            most[0] = max(most[0], process.memory_info().rss)

    async def beat() -> None:
        while True:
            begun = time.perf_counter()
            await asyncio.sleep(0.01)
            lags.append(time.perf_counter() - begun - 0.01)

    scale, heart = threading.Thread(target=weigh), asyncio.create_task(beat())
    scale.start()
    begun = time.perf_counter()
    try:
        answer = await what
    finally:
        spent = time.perf_counter() - begun
        heart.cancel()
        over.set()
        scale.join()
    print(f"memory: {most[0] / 1e6:.0f} MB at most")
    return answer, spent, max(lags, default=spent), sum(lag for lag in lags if lag > 0.05) / spent


async def _rehearsed[T](name: str, what: Awaitable[T]) -> T:
    answer, spent, longest, held = await _timed(what)
    print(f"{name}: {spent:.1f} s, server held {longest:.2f} s at the longest, {held:.0%} of the time")
    return answer


async def _ask(question: str):
    from sqlalchemy import text

    from core.database import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        return await db.scalar(text(question))


async def _in_the_loop() -> None:
    from core.database import AsyncSessionLocal
    from services.portal.full_recalc import plan_all

    async with AsyncSessionLocal() as db:
        await _rehearsed("plan", plan_all(db))


async def _there_and_back() -> None:
    from core.database import AsyncSessionLocal
    from services.portal.full_recalc import (
        Asked,
        apply_full_recalc,
        simulate_full_recalc,
        undo_full_recalc,
    )

    as_of, nobody, before = datetime.now(UTC), Asked(None), await _ask(WHAT_THEY_HAVE)
    async with AsyncSessionLocal() as db:
        found = await _rehearsed("simulate", simulate_full_recalc(db, as_of=as_of))
        print(f"found: {({name: count for name, count in found.items() if isinstance(count, int)})}, {len(found['broken'])} broken")
        applied = await _rehearsed("apply", apply_full_recalc(db, as_of=as_of, plan=found["plan"], asked=nobody))
        print(f"applied: {applied}")
        size = await _ask("SELECT pg_total_relation_size('full_recalc_undo')")
        print(f"copy of what they had: {size / 1e6:.1f} MB")
        undone = await _rehearsed("undo", undo_full_recalc(db, as_of=as_of, asked=nobody))
        print(f"undone: {undone}")
    print(f"everybody has back what they had: {await _ask(WHAT_THEY_HAVE) == before}")


def _without_backup() -> None:
    from services.backup.create import BackupResult
    from services.portal.full_recalc import _apply

    async def none(*_, **__) -> BackupResult:
        return BackupResult(Path("none"))

    _apply.create_backup = none


async def _rehearse(name: str, members: int, plays: int, in_the_loop: bool, with_backup: bool) -> None:
    import asyncpg

    server = await asyncpg.connect(_server())
    try:
        await server.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        await server.execute(f"CREATE DATABASE \"{name}\" TEMPLATE template0 ENCODING 'UTF8' LOCALE 'C'")
        begun = time.perf_counter()
        await _fill(members, plays)
        print(f"{members} members, {plays} plays, filled in {time.perf_counter() - begun:.0f} s")

        from core.database import engine, engine_apart

        if not with_backup:
            _without_backup()
        await (_in_the_loop() if in_the_loop else _there_and_back())
        await engine.dispose()
        await engine_apart.dispose()
    finally:
        await server.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        await server.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Rehearse the full recalculation on a made-up installation.")
    parser.add_argument("--members", type=int, default=500)
    parser.add_argument("--plays", type=int, default=200_000)
    parser.add_argument("--database", default="mk_rehearsal")
    parser.add_argument("--in-the-loop", action="store_true")
    parser.add_argument("--no-backup", action="store_true")
    asked = parser.parse_args()
    # Before the application is read: it opens the database of its environment.
    os.environ["DATABASE_URL"] = f"{_server().rsplit('/', 1)[0]}/{asked.database}"
    os.environ.setdefault("JWT_SECRET_KEY", "a-rehearsal-signs-nothing-0123456789abcdef")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    with tempfile.TemporaryDirectory(prefix="mk-rehearsal-", ignore_cleanup_errors=True) as folder:
        os.environ["BACKUP_PATH"] = folder
        asyncio.run(_rehearse(asked.database, asked.members, asked.plays, asked.in_the_loop, not asked.no_backup))


if __name__ == "__main__":
    main()
