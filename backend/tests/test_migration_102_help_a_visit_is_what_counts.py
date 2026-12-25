"""Migration 102: the XP, leaderboard and quota starter articles say « visit », and 10 XP,
French and English, where the admin left them as they were.

Bootstraps a fresh SQLite DB from the current metadata, stamps it at 101, adds the three
articles with their starter text or a retouched one, then runs the 102 upgrade.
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
from services.portal.help_seed import ensure_seed
from services.portal.xp import DAILY_REQUEST_XP_CAP, XP_TABLE
from services.portal.xp._watch import WATCH_XP_PER_HOUR
from tests._migration_helpers import alembic_db_at, postgres_db_at
from tests._postgres_database import needs_postgres

VERSIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"
REVISION = "102_help_a_visit_is_what_counts"
PREVIOUS = "101_what_each_library_holds"
XP, RANKING, QUOTA = "comment-gagner-de-l-xp", "le-classement-mensuel", "les-quotas-de-demandes"
SLUGS = (XP, RANKING, QUOTA)
LANGS = ("fr", "en")

ARTICLES = Base.metadata.tables["help_articles"]
TRANSLATIONS = Base.metadata.tables["help_article_translations"]


def _load(filename: str):
    spec = importlib.util.spec_from_file_location(filename.removesuffix(".py"), VERSIONS / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


migration = _load(f"{REVISION}.py")


def _old(slug: str, lang: str) -> str:
    return sanitize_html(migration.ARTICLES[slug][lang][1].strip())


def _new(slug: str, lang: str) -> str:
    _, body, before, after = migration.ARTICLES[slug][lang]
    return sanitize_html(body.replace(before, after).strip())


@pytest.fixture
def alembic_db(workspace_tmp_path, monkeypatch):
    with alembic_db_at(PREVIOUS, Path(workspace_tmp_path), monkeypatch) as db:
        yield db


def _add(conn, *, trashed: bool = False, moved: bool = False, **retouched: str) -> None:
    """The three starter articles, or with what the admin made of the XP one: ``fr``, ``en``,
    ``fr_title``, ``en_title``."""
    for number, slug in enumerate(SLUGS, start=1):
        conn.execute(sa.insert(ARTICLES).values(
            id=number, slug=f"{slug}-2" if moved else slug, category="profile", sort_order=10, is_draft=False,
            deleted_at=datetime(2026, 12, 1, tzinfo=UTC) if trashed else None,
        ))
        mine = retouched if slug == XP else {}
        for lang in LANGS:
            conn.execute(sa.insert(TRANSLATIONS).values(
                article_id=number, lang=lang, body_html=mine.get(lang, _old(slug, lang)),
                title=mine.get(f"{lang}_title", migration.ARTICLES[slug][lang][0]),
            ))


def _bodies(conn) -> dict[tuple[str, str], str]:
    rows = conn.execute(sa.select(TRANSLATIONS.c.article_id, TRANSLATIONS.c.lang, TRANSLATIONS.c.body_html))
    return {(SLUGS[number - 1], lang): body for number, lang, body in rows}


def _all(text) -> dict[tuple[str, str], str]:
    return {(slug, lang): text(slug, lang) for slug in SLUGS for lang in LANGS}


@pytest.mark.parametrize("moved", [False, True])
def test_the_three_articles_are_rewritten_in_both_languages(alembic_db, moved):
    cfg, engine = alembic_db
    with engine.begin() as conn:
        _add(conn, moved=moved)

    command.upgrade(cfg, REVISION)

    with engine.connect() as conn:
        assert _bodies(conn) == _all(_new)


@needs_postgres
def test_the_three_articles_are_rewritten_on_postgresql_and_stay_so_on_the_way_back():
    cfg, run = postgres_db_at(PREVIOUS)
    run(_add)

    command.upgrade(cfg, REVISION)
    assert run(_bodies) == _all(_new)

    command.downgrade(cfg, PREVIOUS)
    assert run(_bodies) == _all(_new)


@pytest.mark.parametrize("retouched", [
    {"fr": _old(XP, "fr").replace("</p>", " vraiment</p>", 1)}, {"fr_title": "Mon propre titre"},
])
def test_an_article_whose_french_the_admin_retouched_is_left_alone(alembic_db, retouched):
    cfg, engine = alembic_db
    with engine.begin() as conn:
        _add(conn, **retouched)

    command.upgrade(cfg, REVISION)

    # Its English follows its French: kept too. The two others are not concerned.
    kept = {(XP, "fr"): retouched.get("fr", _old(XP, "fr")), (XP, "en"): _old(XP, "en")}
    with engine.connect() as conn:
        assert _bodies(conn) == _all(_new) | kept


@pytest.mark.parametrize("retouched", [{"en": _old(XP, "en") + "<p>indeed</p>"}, {"en_title": "Mine"}])
def test_an_english_text_the_admin_retouched_is_kept(alembic_db, retouched):
    cfg, engine = alembic_db
    with engine.begin() as conn:
        _add(conn, **retouched)

    command.upgrade(cfg, REVISION)

    with engine.connect() as conn:
        assert _bodies(conn) == _all(_new) | {(XP, "en"): retouched.get("en", _old(XP, "en"))}


def test_articles_in_the_trash_are_left_alone(alembic_db):
    cfg, engine = alembic_db
    with engine.begin() as conn:
        _add(conn, trashed=True)

    command.upgrade(cfg, REVISION)

    with engine.connect() as conn:
        assert _bodies(conn) == _all(_old)


def test_an_instance_without_the_articles_upgrades_anyway(alembic_db):
    """A fresh install seeds the new texts itself: the migration finds nothing."""
    cfg, engine = alembic_db

    command.upgrade(cfg, REVISION)

    with engine.connect() as conn:
        assert _bodies(conn) == {}


def test_the_articles_start_from_the_texts_written_last_and_end_as_the_seeded_ones():
    rewrite_071 = _load("071_help_seed_rewrite.py").REWRITES
    xp_074 = _load("074_help_xp_levels_rewrite.py").REWRITES[XP]
    written = {
        (XP, "fr"): xp_074["fr"][1], (XP, "en"): xp_074["en"][1],
        # Their English text came with 071's French one, straight from the seed.
        (RANKING, "fr"): rewrite_071[RANKING][1], (QUOTA, "fr"): rewrite_071[QUOTA][1],
    }
    for (slug, lang), text in written.items():
        assert migration.ARTICLES[slug][lang][1].strip() == text.strip(), (slug, lang)
    for slug in SLUGS:
        seeded = next(entry for entry in HELP_SEED if entry["slug"] == slug)
        for lang in LANGS:
            title, body, before, after = migration.ARTICLES[slug][lang]
            assert body.count(before) == 1, (slug, lang)
            assert (title, body.replace(before, after).strip()) == (seeded[lang]["title"], seeded[lang]["body_html"])


@pytest.mark.parametrize("lang", LANGS)
def test_the_help_gives_the_amounts_the_server_pays(lang):
    """An article that spells its own figures drifts the day one of them changes."""
    body = next(entry for entry in HELP_SEED if entry["slug"] == XP)[lang]["body_html"]
    for amount in (WATCH_XP_PER_HOUR, XP_TABLE["daily_login"], XP_TABLE["request_created"]):
        assert f"<strong>+{amount} XP" in body, amount
    assert f"{DAILY_REQUEST_XP_CAP} XP" in body


@pytest.mark.asyncio
async def test_a_fresh_install_seeds_what_the_migration_writes(db_session):
    await ensure_seed(db_session)

    rows = await db_session.execute(
        sa.select(ARTICLES.c.slug, TRANSLATIONS.c.lang, TRANSLATIONS.c.body_html)
        .join(TRANSLATIONS, TRANSLATIONS.c.article_id == ARTICLES.c.id).where(ARTICLES.c.slug.in_(SLUGS))
    )
    assert {(slug, lang): body for slug, lang, body in rows} == _all(_new)
