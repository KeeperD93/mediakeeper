"""Migration 107: what the full recalculation starts from is noted once. On SQLite, then on PostgreSQL."""
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command

from constants.full_recalc import RECALC_AWAITED_KEY, XP_HISTORY_START_KEY
from models.playback_stats import PlaybackSession
from models.portal.xp_ledger import XpLedger
from models.settings import Setting
from models.user import User
from services.portal.watch_xp_recalc import build_context
from tests._migration_helpers import alembic_db_at, postgres_db_at
from tests._postgres_database import needs_postgres

REVISION = "107_the_past_waits_to_be_recalculated"
PREVIOUS = "106_a_finished_series_stays_finished"
T = datetime(2026, 5, 1, 12, tzinfo=UTC)
HOUR = timedelta(hours=1)


@pytest.fixture(params=["sqlite", pytest.param("postgresql", marks=needs_postgres)])
def alembic_db(request, workspace_tmp_path, monkeypatch):
    """The Alembic config, and what runs a function on a connection."""
    if request.param == "postgresql":
        yield postgres_db_at(PREVIOUS)
        return
    with alembic_db_at(PREVIOUS, Path(workspace_tmp_path), monkeypatch) as (cfg, engine):
        def run(step):
            with engine.begin() as conn:
                return step(conn)
        yield cfg, run


def _add(run, *rows: tuple[type, dict]) -> None:
    run(lambda conn: [conn.execute(sa.insert(model).values(**values)) for model, values in rows])


def _alice() -> tuple[type, dict]:
    return User, {"id": 1, "username": "alice", "hashed_password": "x", "is_active": True, "must_change_password": False}


def _play() -> tuple[type, dict]:
    return PlaybackSession, {
        "session_key": "a", "user_id": "emby-alice", "user_name": "alice", "item_id": "MOVIE-1", "item_type": "Movie",
        "item_name": "Test Movie", "started_at": T,
    }


def _xp(action: str, reference: str, at: datetime) -> tuple[type, dict]:
    return XpLedger, {"user_id": 1, "action": action, "reference": reference, "xp": 10, "created_at": at}


def _marks(run) -> dict[str, str]:
    keys = (RECALC_AWAITED_KEY, XP_HISTORY_START_KEY)
    return dict(run(lambda conn: conn.execute(sa.select(Setting.key, Setting.value).where(Setting.key.in_(keys))).all()))


def test_a_new_installation_waits_for_nothing(alembic_db):
    cfg, run = alembic_db
    command.upgrade(cfg, REVISION)
    assert _marks(run) == {}


def test_an_installation_with_a_past_waits_since_its_update(alembic_db):
    cfg, run = alembic_db
    _add(run, _alice(), _play(), _xp("daily_login", "2026-05-01", T))
    before = datetime.now(UTC)
    command.upgrade(cfg, REVISION)
    marks = _marks(run)
    assert before <= datetime.fromisoformat(marks[RECALC_AWAITED_KEY]) <= datetime.now(UTC)
    assert datetime.fromisoformat(marks[XP_HISTORY_START_KEY]) == T - HOUR


@pytest.mark.parametrize(("rows", "start"), [
    # Paid when the playback closed, after its title: an hour of margin.
    ([_xp("watch_movie", "MOVIE-1:2026-05-01", T), _xp("watch_movie", "MOVIE-2:c7", T)], T - HOUR),
    # Dated by its title: none.
    ([_xp("watch_episode", "EP-1:c7", T), _xp("daily_login", "2026-05-02", T + 24 * HOUR)], T),
    # A trophy bears the day it was earned, that can be older than the ledger.
    ([_xp("achievement_unlocked", "ach:movie_buff_1", T - 99 * HOUR), _xp("watch_movie", "MOVIE-1:c7", T)], T),
    ([_xp("achievement_unlocked", "ach:movie_buff_1", T)], None),
])
def test_the_history_starts_at_its_first_row_that_is_no_trophy(alembic_db, rows, start):
    cfg, run = alembic_db
    _add(run, _alice(), *rows)
    command.upgrade(cfg, REVISION)
    noted = _marks(run).get(XP_HISTORY_START_KEY)
    assert (noted and datetime.fromisoformat(noted)) == start


def test_a_mark_is_never_replaced(alembic_db):
    """Not even by who goes back to the version before, plays on, and updates again."""
    cfg, run = alembic_db
    _add(run, _alice(), _play(), _xp("daily_login", "2026-05-01", T))
    command.upgrade(cfg, REVISION)
    marks = _marks(run)

    command.downgrade(cfg, PREVIOUS)
    assert _marks(run) == marks
    _add(run, _xp("request_created", "movie:1", T - 99 * HOUR))
    command.upgrade(cfg, REVISION)
    assert _marks(run) == marks


@pytest.mark.asyncio
async def test_the_recalculation_finds_the_start_the_migration_would_note(db_session):
    """A new installation has none noted: two copies of one rule, that have to agree."""
    db_session.add(User(**_alice()[1]))
    await db_session.flush()
    for model, values in (
        _xp("achievement_unlocked", "ach:movie_buff_1", T - 99 * HOUR), _xp("watch_movie", "MOVIE-1:c7", T - HOUR / 2),
        _xp("daily_login", "2026-05-01", T),
    ):
        db_session.add(model(**values))
    await db_session.commit()
    assert (await build_context(db_session)).ledger_start == T - HOUR
