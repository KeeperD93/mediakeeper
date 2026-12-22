"""Migration 094: the notifications starter article gains what a member may pick of the
hours, French and English, where the admin left it as it was.

Bootstraps a fresh SQLite DB from the current metadata, stamps it at 093, adds the article
with its starter text or a retouched one, then runs the 094 upgrade.
"""
import importlib.util
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command

from models.base import Base
from services.portal.help_content import HELP_SEED
from services.portal.help_sanitize import sanitize_html
from tests._migration_helpers import alembic_db_at

VERSIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"
LOCALES = Path(__file__).resolve().parents[2] / "frontend/src/locales"
REVISION = "094_help_when_you_are_told"
PREVIOUS = "093_a_member_picks_when_they_are_told"
OLD, NEW = 1, 2


def _load(filename: str):
    spec = importlib.util.spec_from_file_location(filename.removesuffix(".py"), VERSIONS / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


migration = _load("094_help_when_you_are_told.py")
TEXTS = {"fr": migration.FRENCH, "en": migration.ENGLISH}


def _text(lang: str, which: int) -> str:
    return sanitize_html(TEXTS[lang][which].strip())


@pytest.fixture
def alembic_db(workspace_tmp_path, monkeypatch):
    with alembic_db_at(PREVIOUS, Path(workspace_tmp_path), monkeypatch) as db:
        yield db


def _add(conn, *, trashed: bool = False, **retouched: str) -> None:
    """The starter article, or with what the admin made of it: ``fr``, ``en``, ``fr_title``,
    ``en_title``."""
    conn.execute(sa.insert(Base.metadata.tables["help_articles"]).values(
        id=1, slug="les-notifications", category="general", sort_order=10, is_draft=False,
        deleted_at=datetime(2026, 12, 1, tzinfo=UTC) if trashed else None,
    ))
    for lang in ("fr", "en"):
        conn.execute(sa.insert(Base.metadata.tables["help_article_translations"]).values(
            article_id=1, lang=lang, title=retouched.get(f"{lang}_title", TEXTS[lang][0]),
            body_html=retouched.get(lang, _text(lang, OLD)),
        ))


def _bodies(engine) -> dict[str, str]:
    table = Base.metadata.tables["help_article_translations"]
    with engine.connect() as conn:
        return dict(conn.execute(sa.select(table.c.lang, table.c.body_html)).all())


def test_adds_the_part_in_both_languages(alembic_db):
    cfg, engine = alembic_db
    with engine.begin() as conn:
        _add(conn)

    command.upgrade(cfg, REVISION)

    assert _bodies(engine) == {lang: _text(lang, NEW) for lang in ("fr", "en")}


@pytest.mark.parametrize("retouched", [
    {"fr": _text("fr", OLD).replace("</p>", " vraiment</p>", 1)}, {"fr_title": "Mon propre titre"},
])
def test_leaves_an_article_whose_french_the_admin_retouched_alone(alembic_db, retouched):
    cfg, engine = alembic_db
    with engine.begin() as conn:
        _add(conn, **retouched)

    command.upgrade(cfg, REVISION)

    # Its English follows its French: kept too.
    assert _bodies(engine) == {"fr": retouched.get("fr", _text("fr", OLD)), "en": _text("en", OLD)}


@pytest.mark.parametrize("retouched", [
    {"en": _text("en", OLD) + "<p>indeed</p>"}, {"en_title": "Mine"},
])
def test_keeps_an_english_text_the_admin_retouched(alembic_db, retouched):
    cfg, engine = alembic_db
    with engine.begin() as conn:
        _add(conn, **retouched)

    command.upgrade(cfg, REVISION)

    assert _bodies(engine) == {"fr": _text("fr", NEW), "en": retouched.get("en", _text("en", OLD))}


def test_leaves_a_trashed_article_alone_and_needs_none(alembic_db):
    cfg, engine = alembic_db
    with engine.begin() as conn:
        _add(conn, trashed=True)

    command.upgrade(cfg, REVISION)

    assert _bodies(engine) == {lang: _text(lang, OLD) for lang in ("fr", "en")}


def test_an_instance_without_the_article_upgrades_anyway(alembic_db):
    """A fresh install seeds the new text itself: the migration finds nothing."""
    cfg, engine = alembic_db

    command.upgrade(cfg, REVISION)

    assert _bodies(engine) == {}


def test_the_article_starts_from_the_text_written_last_and_ends_as_the_seeded_one():
    before = _load("091_help_what_notifies_you.py")
    seeded = next(entry for entry in HELP_SEED if entry["slug"] == "les-notifications")
    for lang, written in (("fr", before.NOTIFICATIONS_FR_NEW), ("en", before.NOTIFICATIONS_EN_NEW)):
        title, old, new = TEXTS[lang]
        assert old == written
        assert (title, new.strip()) == (seeded[lang]["title"], seeded[lang]["body_html"])
        assert new != old


@pytest.mark.parametrize("lang, quotes", [("fr", "« {} »"), ("en", "“{}”")])
def test_the_article_names_what_the_settings_screen_shows(lang, quotes):
    screen = json.loads((LOCALES / f"{lang}.json").read_text(encoding="utf-8"))
    for key in ("title", "quiet", "summary"):
        name = screen["portal"]["notificationTiming"][key]
        assert quotes.format(name) in TEXTS[lang][NEW].replace("\u00a0", " "), name
