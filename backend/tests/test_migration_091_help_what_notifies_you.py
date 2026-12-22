"""Migration 091: the notifications and events starter articles rewritten, French and
English, where the admin left them as they were.

Bootstraps a fresh SQLite DB from the current metadata, stamps it at 090, adds the
articles with their starter text or a retouched one, then runs the 091 upgrade. Also
checks each rewrite starts from the text of the migration before, and that the events one
is the current starter text. 094 adds to the notifications one: its tests check it starts
from this text.
"""
import importlib.util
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
REVISION = "091_help_what_notifies_you"
PREVIOUS = "090_a_title_can_be_marked_adult_by_hand"


def _load(filename: str):
    spec = importlib.util.spec_from_file_location(filename.removesuffix(".py"), VERSIONS / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


migration = _load("091_help_what_notifies_you.py")
# slug -> language -> (title, old, new)
TEXTS = {
    slug: dict(zip(("fr", "en"), texts, strict=True))
    for slug, texts in zip(
        ("les-notifications", "le-calendrier-et-les-evenements"), migration.ARTICLES, strict=True,
    )
}
SLUGS = sorted(TEXTS)
OLD, NEW = 1, 2


def _text(slug: str, lang: str, which: int) -> str:
    return sanitize_html(TEXTS[slug][lang][which].strip())


@pytest.fixture
def alembic_db(workspace_tmp_path, monkeypatch):
    with alembic_db_at(PREVIOUS, Path(workspace_tmp_path), monkeypatch) as db:
        yield db


def _add(conn, article_id: int, slug: str, *, trashed: bool = False, **retouched: str) -> None:
    """The starter article, or with what the admin made of it: ``fr``, ``en``, ``fr_title``,
    ``en_title``."""
    conn.execute(sa.insert(Base.metadata.tables["help_articles"]).values(
        id=article_id, slug=slug, category="general", sort_order=10, is_draft=False,
        deleted_at=datetime(2026, 12, 1, tzinfo=UTC) if trashed else None,
    ))
    for lang in ("fr", "en"):
        conn.execute(sa.insert(Base.metadata.tables["help_article_translations"]).values(
            article_id=article_id, lang=lang,
            title=retouched.get(f"{lang}_title", TEXTS[slug][lang][0]),
            body_html=retouched.get(lang, _text(slug, lang, OLD)),
        ))


def _bodies(engine) -> dict[tuple[int, str], str]:
    table = Base.metadata.tables["help_article_translations"]
    with engine.connect() as conn:
        rows = conn.execute(sa.select(table.c.article_id, table.c.lang, table.c.body_html)).all()
    return {(article_id, lang): body for article_id, lang, body in rows}


def test_rewrites_both_articles_in_both_languages(alembic_db):
    cfg, engine = alembic_db
    with engine.begin() as conn:
        for article_id, slug in enumerate(SLUGS):
            _add(conn, article_id, slug)

    command.upgrade(cfg, REVISION)

    assert _bodies(engine) == {
        (article_id, lang): _text(slug, lang, NEW)
        for article_id, slug in enumerate(SLUGS) for lang in ("fr", "en")
    }


def test_the_articles_say_what_has_become_true(alembic_db):
    notifications, events = (TEXTS[slug] for slug in ("les-notifications", "le-calendrier-et-les-evenements"))
    assert "seules les" in notifications["fr"][OLD] and "seules les" not in notifications["fr"][NEW]
    assert "« Ce qui vous prévient »" in notifications["fr"][NEW]
    assert "“What notifies you”" in notifications["en"][NEW]
    for lang, reminder in (("fr", "15 minutes avant le début</strong>"), ("en", "15 minutes before the start</strong>")):
        assert reminder not in events[lang][OLD]
        assert reminder in events[lang][NEW]


@pytest.mark.parametrize("slug", SLUGS)
@pytest.mark.parametrize("retouch", ["word", "picture", "title"])
def test_leaves_an_article_whose_french_the_admin_retouched_alone(alembic_db, slug, retouch):
    cfg, engine = alembic_db
    starter = _text(slug, "fr", OLD)
    mine = {
        "word": {"fr": starter.replace("</p>", " vraiment</p>", 1)},
        "picture": {"fr": starter + '<p><img src="https://example.com/a.png" alt=""></p>'},
        "title": {"fr_title": "Mon propre titre"},
    }[retouch]
    with engine.begin() as conn:
        _add(conn, 1, slug, **mine)

    command.upgrade(cfg, REVISION)

    # Its English follows its French: kept too.
    assert _bodies(engine) == {(1, "fr"): mine.get("fr", starter), (1, "en"): _text(slug, "en", OLD)}


@pytest.mark.parametrize("slug", SLUGS)
@pytest.mark.parametrize("retouch", ["word", "title"])
def test_keeps_an_english_text_the_admin_retouched(alembic_db, slug, retouch):
    cfg, engine = alembic_db
    starter = _text(slug, "en", OLD)
    mine = {"word": {"en": starter + "<p>indeed</p>"}, "title": {"en_title": "Mine"}}[retouch]
    with engine.begin() as conn:
        _add(conn, 1, slug, **mine)

    command.upgrade(cfg, REVISION)

    assert _bodies(engine) == {(1, "fr"): _text(slug, "fr", NEW), (1, "en"): mine.get("en", starter)}


@pytest.mark.parametrize("slug", SLUGS)
def test_leaves_a_trashed_article_alone(alembic_db, slug):
    cfg, engine = alembic_db
    with engine.begin() as conn:
        _add(conn, 1, slug, trashed=True)

    command.upgrade(cfg, REVISION)

    assert _bodies(engine) == {(1, lang): _text(slug, lang, OLD) for lang in ("fr", "en")}


def test_an_instance_without_the_articles_upgrades_anyway(alembic_db):
    """A fresh install seeds the new texts itself: the migration finds nothing."""
    cfg, engine = alembic_db

    command.upgrade(cfg, REVISION)

    assert _bodies(engine) == {}


def test_each_article_starts_from_the_text_written_last():
    notifications = _load("079_help_notifications_rewrite.py")
    events = _load("071_help_seed_rewrite.py").REWRITES["le-calendrier-et-les-evenements"][1]
    assert TEXTS["les-notifications"]["fr"][OLD] == notifications.FR_NEW
    assert TEXTS["les-notifications"]["en"][OLD] == notifications.EN_NEW
    assert TEXTS["le-calendrier-et-les-evenements"]["fr"][OLD].strip() == events.strip()


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_the_events_rewrite_is_the_current_starter_text(lang):
    slug = "le-calendrier-et-les-evenements"
    seeded = next(entry for entry in HELP_SEED if entry["slug"] == slug)
    title, _old, new = TEXTS[slug][lang]
    assert title == seeded[lang]["title"]
    assert new.strip() == seeded[lang]["body_html"]
