"""Migration 079: the notifications starter article rewritten, French and English,
where the admin left it as is.

Bootstraps a fresh SQLite DB from the current metadata, stamps it at 078, seeds
the article with its starter text, retouched ones and a trashed one, then runs
the 079 upgrade. Also checks the rewrite is the current starter text.
"""
from __future__ import annotations

import importlib.util
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config

from models.base import Base
from services.portal.help_content import HELP_SEED
from services.portal.help_sanitize import sanitize_html

BACKEND_ROOT = Path(__file__).resolve().parents[1]
VERSIONS = BACKEND_ROOT / "alembic" / "versions"
REVISION = "079_help_notifications_rewrite"
PREVIOUS = "078_a_device_holds_its_push_box"
SLUG = "les-notifications"


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, VERSIONS / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


migration = _load("migration_079", "079_help_notifications_rewrite.py")

STARTER = {
    "fr": sanitize_html(migration.FR_OLD.strip()),
    "en": sanitize_html(migration.EN_OLD.strip()),
}
REWRITTEN = {
    "fr": sanitize_html(migration.FR_NEW.strip()),
    "en": sanitize_html(migration.EN_NEW.strip()),
}


@pytest.fixture
def alembic_db(workspace_tmp_path, monkeypatch):
    backend_str = str(BACKEND_ROOT)
    added = backend_str not in sys.path
    if added:
        sys.path.insert(0, backend_str)
    db_path = Path(workspace_tmp_path) / "alembic_079.sqlite"
    sync_url = f"sqlite:///{db_path.as_posix()}"
    engine = sa.create_engine(sync_url, future=True)
    Base.metadata.create_all(engine)
    monkeypatch.setenv("DATABASE_URL", sync_url)
    cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    command.stamp(cfg, PREVIOUS)
    try:
        yield cfg, engine
    finally:
        engine.dispose()
        if added:
            sys.path.remove(backend_str)


def _add_article(
    conn, article_id: int, slug: str, fr: str, en: str | None = None, *,
    trashed: bool = False, fr_title: str | None = None, en_title: str | None = None,
) -> None:
    articles = Base.metadata.tables["help_articles"]
    translations = Base.metadata.tables["help_article_translations"]
    conn.execute(sa.insert(articles).values(
        id=article_id, slug=slug, category="general", sort_order=10, is_draft=False,
        deleted_at=datetime(2026, 12, 1, tzinfo=UTC) if trashed else None,
    ))
    conn.execute(sa.insert(translations).values(
        article_id=article_id, lang="fr", title=fr_title or migration.FR_TITLE, body_html=fr,
    ))
    if en is not None:
        conn.execute(sa.insert(translations).values(
            article_id=article_id, lang="en", title=en_title or migration.EN_TITLE, body_html=en,
        ))


def _bodies(engine) -> dict[tuple[int, str], str]:
    translations = Base.metadata.tables["help_article_translations"]
    with engine.connect() as conn:
        rows = conn.execute(sa.select(
            translations.c.article_id, translations.c.lang, translations.c.body_html,
        )).all()
    return {(article_id, lang): body for article_id, lang, body in rows}


def test_rewrites_the_article_in_both_languages(alembic_db):
    cfg, engine = alembic_db
    with engine.begin() as conn:
        _add_article(conn, 1, SLUG, STARTER["fr"], STARTER["en"])

    command.upgrade(cfg, REVISION)

    bodies = _bodies(engine)
    assert bodies[(1, "fr")] == REWRITTEN["fr"]
    assert bodies[(1, "en")] == REWRITTEN["en"]


def test_the_rewrite_drops_the_screen_that_never_existed(alembic_db):
    """The point of the whole migration: no more « Préférences → Notifications »."""
    cfg, engine = alembic_db
    with engine.begin() as conn:
        _add_article(conn, 1, SLUG, STARTER["fr"], STARTER["en"])

    command.upgrade(cfg, REVISION)

    bodies = _bodies(engine)
    assert "Préférences → Notifications" not in bodies[(1, "fr")]
    assert "Preferences → Notifications" not in bodies[(1, "en")]
    assert "Paramètres → Notifications" in bodies[(1, "fr")]


def test_rewrites_the_french_of_an_article_without_english(alembic_db):
    cfg, engine = alembic_db
    with engine.begin() as conn:
        _add_article(conn, 1, SLUG, STARTER["fr"])

    command.upgrade(cfg, REVISION)

    assert _bodies(engine) == {(1, "fr"): REWRITTEN["fr"]}


@pytest.mark.parametrize("retouch", ["picture", "word", "title"])
def test_leaves_an_article_whose_french_the_admin_retouched_alone(alembic_db, retouch):
    cfg, engine = alembic_db
    fr = STARTER["fr"]
    fr_title = None
    if retouch == "picture":  # same words, one more picture
        fr += '<p><img src="https://example.com/a.png" alt=""></p>'
    elif retouch == "word":  # one word more, nothing else
        fr = fr.replace("</p>", " vraiment</p>", 1)
    else:
        fr_title = "Les notifications, mode d'emploi"
    with engine.begin() as conn:
        _add_article(conn, 1, SLUG, fr, STARTER["en"], fr_title=fr_title)

    command.upgrade(cfg, REVISION)

    bodies = _bodies(engine)
    assert bodies[(1, "fr")] == fr
    assert bodies[(1, "en")] == STARTER["en"]  # follows its French: kept


@pytest.mark.parametrize("retouch", ["word", "title"])
def test_keeps_an_english_text_the_admin_retouched(alembic_db, retouch):
    cfg, engine = alembic_db
    en = STARTER["en"]
    en_title = None
    if retouch == "word":
        en = en.replace("</p>", " indeed</p>", 1)
    else:
        en_title = "About notifications"
    with engine.begin() as conn:
        _add_article(conn, 1, SLUG, STARTER["fr"], en, en_title=en_title)

    command.upgrade(cfg, REVISION)

    bodies = _bodies(engine)
    assert bodies[(1, "fr")] == REWRITTEN["fr"]
    assert bodies[(1, "en")] == en


def test_leaves_a_trashed_article_alone(alembic_db):
    cfg, engine = alembic_db
    with engine.begin() as conn:
        _add_article(conn, 1, SLUG, STARTER["fr"], STARTER["en"], trashed=True)

    command.upgrade(cfg, REVISION)

    assert _bodies(engine) == {(1, "fr"): STARTER["fr"], (1, "en"): STARTER["en"]}


def test_rewrites_an_untouched_article_whose_slug_moved(alembic_db):
    # An older editor save moved the slug without touching a word.
    cfg, engine = alembic_db
    with engine.begin() as conn:
        _add_article(conn, 1, "notifications", STARTER["fr"], STARTER["en"])

    command.upgrade(cfg, REVISION)

    bodies = _bodies(engine)
    assert bodies[(1, "fr")] == REWRITTEN["fr"]
    assert bodies[(1, "en")] == REWRITTEN["en"]


def test_leaves_other_articles_alone(alembic_db):
    cfg, engine = alembic_db
    with engine.begin() as conn:
        _add_article(conn, 1, "regarder-du-contenu-surprise", STARTER["fr"],
                     fr_title="Regarder du contenu surprise (bouton Surprise)")

    command.upgrade(cfg, REVISION)

    assert _bodies(engine) == {(1, "fr"): STARTER["fr"]}


def test_an_instance_without_the_article_upgrades_anyway(alembic_db):
    """A fresh install seeds the new text itself: the migration finds nothing."""
    cfg, engine = alembic_db

    command.upgrade(cfg, REVISION)

    assert _bodies(engine) == {}


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_the_rewrite_is_the_current_starter_text(lang):
    seeded = next(entry for entry in HELP_SEED if entry["slug"] == SLUG)
    rewrite = migration.FR_NEW if lang == "fr" else migration.EN_NEW
    title = migration.FR_TITLE if lang == "fr" else migration.EN_TITLE
    assert rewrite.strip() == seeded[lang]["body_html"]
    assert title == seeded[lang]["title"]
