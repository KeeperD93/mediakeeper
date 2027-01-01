"""A starter article nobody retouched gets the words of today at the start, whatever version left it there."""
import json
from pathlib import Path

import pytest
from sqlalchemy import select

from models.portal.help import HelpArticle, HelpArticleTranslation
from services.portal import help as help_service
from services.portal import help_seed
from services.portal.help_content import HELP_SEED

# What two articles once said: as it was given, and as the editor of the portal saved it back
# without a word changed, its own tags included.
FORMER = json.loads((Path(__file__).parent / "data" / "help_former_texts.json").read_text(encoding="utf-8"))
LEVELS, TAGS = "les-paliers-et-grades", "les-differents-tags"
SEED = {entry["slug"]: entry for entry in HELP_SEED}


async def _left_by_an_older_version(db, slug: str, form: str = "given", *, address: str | None = None) -> HelpArticle:
    """The article as an older version left it, under ``address`` when a save moved it."""
    await help_seed.ensure_seed(db)
    article = (await db.execute(select(HelpArticle).where(HelpArticle.slug == slug))).scalar_one()
    article.slug = address or slug
    for translation in article.translations:
        former = FORMER[slug][translation.lang]
        translation.title, translation.body_html = former["title"], former[form]
    await db.commit()
    return article


async def _texts(db, article: HelpArticle) -> dict[str, tuple[str, str]]:
    rows = await db.execute(
        select(HelpArticleTranslation.lang, HelpArticleTranslation.title, HelpArticleTranslation.body_html)
        .where(HelpArticleTranslation.article_id == article.id)
    )
    return {row.lang: (row.title, row.body_html) for row in rows}


def _today(slug: str) -> dict[str, tuple[str, str]]:
    return {lang: help_seed._starter_text(SEED[slug], lang) for lang in ("fr", "en")}


@pytest.mark.asyncio
@pytest.mark.parametrize("form", ["given", "saved_by_the_editor"])
@pytest.mark.parametrize("slug", [LEVELS, TAGS])
async def test_a_former_text_becomes_that_of_today(db_session, slug, form):
    article = await _left_by_an_older_version(db_session, slug, form)

    assert await help_seed.ensure_seed(db_session) == 0
    assert await _texts(db_session, article) == _today(slug)


@pytest.mark.asyncio
async def test_one_whose_address_moved_is_found_by_its_former_title(db_session):
    article = await _left_by_an_older_version(db_session, TAGS, address="moved-by-a-save")

    assert await help_seed.ensure_seed(db_session) == 0
    assert await _texts(db_session, article) == _today(TAGS)
    assert article.slug == TAGS


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["a word", "a color", "a link", "the title"])
async def test_what_the_admin_changed_stays_in_both_languages(db_session, change):
    article = await _left_by_an_older_version(db_session, TAGS)
    french = next(t for t in article.translations if t.lang == "fr")
    if change == "the title":
        french.title = "Nos étiquettes"
    else:
        french.body_html = french.body_html.replace("tags colorés", {
            "a word": "tags en couleur",
            "a color": '<span style="color: #f87171">tags colorés</span>',
            "a link": '<a href="https://example.com">tags colorés</a>',
        }[change], 1)
    await db_session.commit()
    before = await _texts(db_session, article)

    await help_seed.ensure_seed(db_session)
    assert await _texts(db_session, article) == before


@pytest.mark.asyncio
async def test_the_english_of_the_admin_stays_under_an_untouched_french(db_session):
    article = await _left_by_an_older_version(db_session, TAGS)
    english = next(t for t in article.translations if t.lang == "en")
    english.body_html = "<p>Our own words.</p>"
    await db_session.commit()

    await help_seed.ensure_seed(db_session)
    texts = await _texts(db_session, article)
    assert texts["fr"] == _today(TAGS)["fr"]
    assert texts["en"][1] == "<p>Our own words.</p>"


@pytest.mark.asyncio
async def test_an_article_in_the_trash_stays_as_it_was(db_session):
    article = await _left_by_an_older_version(db_session, TAGS)
    await help_service.soft_delete(db_session, article)
    await db_session.commit()
    before = await _texts(db_session, article)

    await help_seed.ensure_seed(db_session)
    assert await _texts(db_session, article) == before


@pytest.mark.asyncio
async def test_a_start_that_has_nothing_to_change_writes_nothing(db_session):
    await help_seed.ensure_seed(db_session)
    stamps = select(HelpArticleTranslation.id, HelpArticleTranslation.updated_at).order_by(HelpArticleTranslation.id)
    before = (await db_session.execute(stamps)).all()

    await help_seed.ensure_seed(db_session)
    assert (await db_session.execute(stamps)).all() == before


@pytest.mark.asyncio
async def test_the_articles_of_a_later_version_reach_an_older_install(db_session, monkeypatch):
    lists = {entry["slug"] for entry in HELP_SEED if entry["category"] == "lists"}
    monkeypatch.setattr(help_seed, "HELP_SEED", [entry for entry in HELP_SEED if entry["slug"] not in lists])
    monkeypatch.setattr(help_seed, "STARTER_SLUGS", help_seed.STARTER_SLUGS - lists)
    await help_seed.ensure_seed(db_session)
    monkeypatch.undo()

    assert await help_seed.ensure_seed(db_session) == len(lists) == 2
