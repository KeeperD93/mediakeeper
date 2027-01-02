"""Migration 112: what the members do with the news, and the privacy text that says so.

The database is built from the current models, which already hold everything: the round trip
downgrade → upgrade is what proves the migration adds it back. On SQLite, then on PostgreSQL.
"""
import importlib.util
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command

from models.portal.news import NewsActivity
from services.portal._html_sanitize import sanitize_html
from tests._migration_helpers import BACKEND_ROOT, alembic_db_at, postgres_db_at
from tests._postgres_database import needs_postgres

REVISION = "112_members_react_to_the_news"
PREVIOUS = "111_gestures_on_files"
READ = datetime(2026, 12, 1, 12, tzinfo=UTC)
ADDED = {"reactions_enabled", "counted_from_start"}
SAYS = {
    "fr": ("le nombre d'ouvertures, et vos réactions", "modération du chat, notifications, lecture des actualités. Elles"),
    "en": ("how many times, and your reactions", "chat moderation, notifications, readership of the news. It is"),
}


def _first_privacy_texts() -> dict[str, str]:
    """As migration 040 writes them."""
    path = BACKEND_ROOT / "alembic/versions/040_gdpr_pending_deletion.py"
    spec = importlib.util.spec_from_file_location("migration_040", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    return {key: value for key, value in migration._GDPR_SETTINGS if "privacy_text" in key}


@pytest.fixture(params=["sqlite", pytest.param("postgresql", marks=needs_postgres)])
def alembic_db(request, workspace_tmp_path, monkeypatch):
    """The Alembic config, and what runs a function on a connection."""
    if request.param == "postgresql":
        yield postgres_db_at(PREVIOUS)
        return
    with alembic_db_at(PREVIOUS, Path(workspace_tmp_path), monkeypatch) as (cfg, engine):
        def run(step):
            with engine.begin() as conn:
                if conn.dialect.name == "sqlite":
                    conn.exec_driver_sql("PRAGMA foreign_keys = ON")
                return step(conn)
        yield cfg, run


def _described(conn) -> tuple:
    inspector = sa.inspect(conn)
    return (
        {one["name"]: (str(one["type"]), one["nullable"]) for one in inspector.get_columns("news_activity")},
        [(one["name"], one["column_names"]) for one in inspector.get_unique_constraints("news_activity")],
        sorted((one["name"], tuple(one["column_names"])) for one in inspector.get_indexes("news_activity")),
        sorted((key["constrained_columns"][0], key["referred_table"], key["options"].get("ondelete"))
               for key in inspector.get_foreign_keys("news_activity")),
        inspector.get_pk_constraint("news_activity")["constrained_columns"],
        {one["name"]: (str(one["type"]), one["nullable"]) for one in inspector.get_columns("news") if one["name"] in ADDED},
    )


def test_the_table_and_the_column_go_and_come_back_as_the_models_describe_them(alembic_db):
    cfg, run = alembic_db
    described = run(_described)
    command.upgrade(cfg, REVISION)  # built from the models: nothing to add
    assert run(_described) == described

    command.downgrade(cfg, PREVIOUS)
    assert run(lambda conn: sa.inspect(conn).has_table("news_activity")) is False
    assert not ADDED & run(lambda conn: {one["name"] for one in sa.inspect(conn).get_columns("news")})

    command.upgrade(cfg, REVISION)
    assert run(_described) == described


def test_a_news_already_read_was_seen_that_day_and_takes_reactions(alembic_db):
    cfg, run = alembic_db
    command.upgrade(cfg, REVISION)
    command.downgrade(cfg, PREVIOUS)
    for number, name in ((1, "alice"), (2, "bob")):
        run(lambda conn, number=number, name=name: conn.execute(sa.text(
            "INSERT INTO users (id, username, hashed_password, is_active, must_change_password)"
            f" VALUES ({number}, '{name}', 'x', true, false)"
        )))
    run(lambda conn: conn.execute(sa.text(
        "INSERT INTO news (id, title, content, type, pinned, notify_discord) VALUES (1, 'Test', 'Body', 'other', false, false)"
    )))
    read = sa.table("news_reads", *(sa.column(one) for one in ("news_id", "user_id", "dismissed")),
                    sa.column("read_at", sa.DateTime(timezone=True)))
    run(lambda conn: conn.execute(sa.insert(read), [
        {"news_id": 1, "user_id": 1, "dismissed": True, "read_at": READ},
        {"news_id": 1, "user_id": 2, "dismissed": False, "read_at": None},
    ]))

    command.upgrade(cfg, REVISION)
    alice, bob = run(lambda conn: conn.execute(
        sa.select(NewsActivity.__table__).order_by(NewsActivity.user_id)
    ).all())
    assert (alice.seen_at.replace(tzinfo=UTC), alice.opens, alice.reaction) == (READ, 0, None)
    assert bob.seen_at is not None
    assert run(lambda conn: conn.scalar(sa.text("SELECT count(*) FROM news WHERE reactions_enabled"))) == 1

    run(lambda conn: conn.execute(sa.text("DELETE FROM users WHERE id = 1")))
    run(lambda conn: conn.execute(sa.text("DELETE FROM news")))
    assert run(lambda conn: conn.scalar(sa.select(sa.func.count()).select_from(NewsActivity))) == 0


def test_only_what_was_out_before_the_update_is_not_counted_from_its_start(alembic_db):
    cfg, run = alembic_db
    command.upgrade(cfg, REVISION)
    command.downgrade(cfg, PREVIOUS)
    now = datetime.now(UTC)
    news = sa.table("news", *(sa.column(one) for one in ("title", "content", "type", "pinned", "notify_discord")),
                    sa.column("start_at", sa.DateTime(timezone=True)), sa.column("end_at", sa.DateTime(timezone=True)))
    rest = {"content": "Body", "type": "other", "pinned": False, "notify_discord": False}
    run(lambda conn: conn.execute(sa.insert(news), [
        {"title": "Out at once", "start_at": None, "end_at": None, **rest},
        {"title": "Over", "start_at": now - timedelta(days=2), "end_at": now - timedelta(days=1), **rest},
        {"title": "To come", "start_at": now + timedelta(days=1), "end_at": None, **rest},
        {"title": "Read, then put off", "start_at": now + timedelta(days=1), "end_at": None, **rest},
    ]))
    run(lambda conn: conn.execute(sa.text(
        "INSERT INTO users (id, username, hashed_password, is_active, must_change_password) VALUES (1, 'alice', 'x', true, false)"
    )))
    run(lambda conn: conn.execute(sa.text(
        "INSERT INTO news_reads (news_id, user_id, dismissed) SELECT id, 1, false FROM news WHERE title LIKE 'Read%'"
    )))

    command.upgrade(cfg, REVISION)
    counted = run(lambda conn: conn.execute(sa.text("SELECT title FROM news WHERE counted_from_start")).scalars().all())
    assert counted == ["To come"]


@pytest.mark.parametrize("rewritten", [False, True])
def test_the_first_privacy_text_says_it_and_a_rewritten_one_is_left_alone(alembic_db, rewritten):
    cfg, run = alembic_db
    settings = sa.table("settings", sa.column("key"), sa.column("value"))
    first = {key: text + ("<p>Ours.</p>" if rewritten else "") for key, text in _first_privacy_texts().items()}
    assert set(first) == {"gdpr.privacy_text_fr", "gdpr.privacy_text_en"}
    run(lambda conn: conn.execute(sa.insert(settings), [{"key": key, "value": text} for key, text in first.items()]))

    def held() -> dict[str, str]:
        return dict(run(lambda conn: conn.execute(sa.select(settings.c.key, settings.c.value)).all()))

    command.upgrade(cfg, REVISION)
    for key, text in held().items():
        assert (text == first[key]) is rewritten
        assert all((words in text) is not rewritten for words in SAYS[key[-2:]])
        # The form of the settings filters what it is given: saved as it is, the text keeps all of it.
        assert text.count("<li>") == sanitize_html(text).count("<li>") == first[key].count("<li>") + (0 if rewritten else 2)

    command.downgrade(cfg, PREVIOUS)
    assert held() == first
