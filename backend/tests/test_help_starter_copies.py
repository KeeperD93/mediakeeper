"""Starter articles of the Help Center: one address for life, no second copy, and what
becomes of the copies an older version left behind."""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, select

from constants.portal_content import HELP_STARTERS_GIVEN_SETTING
from models.portal.help import HelpArticle, HelpArticleTranslation
from models.settings import Setting
from services.portal import help as help_service
from services.portal import help_seed
from services.portal.help_content import HELP_SEED
from services.settings import get_setting, set_setting

ENTRY = next(e for e in HELP_SEED if e["slug"] == "le-calendrier-et-les-evenements")
SLUG, TITLE, BODY = ENTRY["slug"], ENTRY["fr"]["title"], ENTRY["fr"]["body_html"]
OURS = "<p>Our own rules.</p>"
# The same words, with the paragraph the editor puts in each line of a list.
RESAVED = BODY.replace("<li>", "<li><p>").replace("</li>", "</p></li>")


async def _named(db, title: str = TITLE) -> list[HelpArticle]:
    """Every article with this French title, the oldest first."""
    db.expire_all()
    return list((await db.execute(
        select(HelpArticle).join(HelpArticle.translations)
        .where(HelpArticleTranslation.lang == "fr", HelpArticleTranslation.title == title)
        .order_by(HelpArticle.id)
    )).scalars().unique())


def _body(article: HelpArticle) -> str:
    return next(t.body_html for t in article.translations if t.lang == "fr")


async def _save(db, article: HelpArticle, title: str, body: str) -> None:
    await help_service.upsert_translation(db, article, lang="fr", title=title, body_html=body)
    await db.commit()


async def _left_by_an_older_version(db, *copies: tuple[str, str], **placed: dict) -> None:
    """The starter articles, those of ``ENTRY`` replaced by ``(slug, body)`` copies
    edited one day apart, and no memory of what was given. ``placed`` gives a copy, by
    its slug, another category, icon or order."""
    await help_seed.ensure_seed(db)
    await db.execute(delete(Setting).where(Setting.key == HELP_STARTERS_GIVEN_SETTING))
    for article in await _named(db):
        await db.delete(article)
    await db.flush()
    for day, (slug, body) in enumerate(copies):
        place = {key: ENTRY[key] for key in ("category", "icon", "sort_order")} | placed.get(slug, {})
        db.add(HelpArticle(slug=slug, is_draft=False, **place, translations=[
            HelpArticleTranslation(
                lang="fr", title=TITLE, body_html=body,
                updated_at=datetime(2026, 11, 1, tzinfo=UTC) + timedelta(days=day),
            ),
        ]))
        await db.flush()
    await db.commit()


@pytest.mark.asyncio
async def test_a_renamed_starter_article_keeps_its_address_and_gets_no_copy(db_session):
    await help_seed.ensure_seed(db_session)
    [article] = await _named(db_session)
    await _save(db_session, article, "Our evenings", OURS)

    assert article.slug == SLUG
    assert await help_seed.ensure_seed(db_session) == 0
    assert await _named(db_session) == []
    assert (await help_service.get_by_slug(db_session, SLUG))["title"] == "Our evenings"


@pytest.mark.asyncio
async def test_a_starter_article_removed_for_good_does_not_come_back(db_session):
    await help_seed.ensure_seed(db_session)
    [article] = await _named(db_session)
    await help_service.hard_delete(db_session, article)
    await db_session.commit()

    assert await help_seed.ensure_seed(db_session) == 0
    assert await _named(db_session) == []


@pytest.mark.asyncio
async def test_a_starter_article_of_a_later_version_is_still_given(db_session, monkeypatch):
    monkeypatch.setattr(help_seed, "HELP_SEED", [e for e in HELP_SEED if e is not ENTRY])
    monkeypatch.setattr(help_seed, "STARTER_SLUGS", help_seed.STARTER_SLUGS - {SLUG})
    await help_seed.ensure_seed(db_session)
    monkeypatch.undo()

    assert await help_seed.ensure_seed(db_session) == 1
    assert len(await _named(db_session)) == 1


@pytest.mark.asyncio
async def test_a_copy_the_editor_saved_unchanged_is_a_spare(db_session):
    await _left_by_an_older_version(db_session, ("moved-by-a-save", RESAVED), (SLUG, BODY))

    await help_seed.ensure_seed(db_session)

    assert len([copy for copy in await _named(db_session) if copy.deleted_at is None]) == 1


@pytest.mark.asyncio
async def test_beside_another_text_nothing_goes_and_the_up_to_date_one_keeps_the_address(db_session):
    await _left_by_an_older_version(db_session, ("moved-by-a-save", OURS), (SLUG, BODY))

    assert await help_seed.ensure_seed(db_session) == 0

    first, starter = await _named(db_session)
    assert (first.slug, first.deleted_at, _body(first)) == ("moved-by-a-save", None, OURS)
    assert (starter.slug, starter.deleted_at) == (SLUG, None)
    assert {t.lang for t in starter.translations} == {"fr", "en"}


@pytest.mark.asyncio
async def test_an_article_on_another_subject_under_the_address_costs_nobody_a_text(db_session):
    await _left_by_an_older_version(db_session, ("moved-by-a-save", BODY), (SLUG, OURS))
    _, other = await _named(db_session)
    other.translations[0].title = "Our evenings"
    await db_session.commit()

    await help_seed.ensure_seed(db_session)

    [starter] = await _named(db_session)
    assert starter.deleted_at is None
    [other] = await _named(db_session, "Our evenings")
    assert (other.slug, other.deleted_at, _body(other)) == (SLUG, None, OURS)


@pytest.mark.asyncio
async def test_a_spare_taken_out_of_the_trash_stays_out(db_session):
    await _left_by_an_older_version(db_session, ("moved-by-a-save", BODY), (SLUG, BODY))
    await help_seed.ensure_seed(db_session)
    _, spare = await _named(db_session)
    await help_service.restore(db_session, spare)
    await db_session.commit()

    await help_seed.ensure_seed(db_session)

    first, spare = await _named(db_session)
    assert spare.deleted_at is None
    assert first.slug == SLUG


@pytest.mark.asyncio
@pytest.mark.parametrize("value", ["", "null", "[", "{}", '"x"', "[]", "[1]"])
async def test_a_damaged_memory_neither_stops_the_start_nor_sorts_the_copies_again(db_session, value):
    await _left_by_an_older_version(db_session, ("moved-by-a-save", BODY), (SLUG, BODY))
    await help_seed.ensure_seed(db_session)
    _, spare = await _named(db_session)
    await help_service.restore(db_session, spare)
    await set_setting(db_session, HELP_STARTERS_GIVEN_SETTING, value)

    assert await help_seed.ensure_seed(db_session) == 0

    assert [a.deleted_at for a in await _named(db_session)] == [None, None]
    given = json.loads(await get_setting(db_session, HELP_STARTERS_GIVEN_SETTING))
    assert set(given) == help_seed.STARTER_SLUGS


@pytest.mark.asyncio
async def test_of_two_untouched_copies_the_first_one_stays(db_session):
    await _left_by_an_older_version(db_session, ("moved-by-a-save", BODY), (SLUG, BODY))
    await help_seed.ensure_seed(db_session)

    first, spare = await _named(db_session)
    assert (first.slug, first.deleted_at) == (SLUG, None)
    assert spare.deleted_at is not None
    assert {t.lang for t in first.translations} == {"fr", "en"}


@pytest.mark.asyncio
@pytest.mark.parametrize("place", [{"category": "general"}, {"icon": "Star"}, {"sort_order": 99}])
async def test_of_two_untouched_copies_the_one_the_admin_placed_stays(db_session, place):
    await _left_by_an_older_version(db_session, ("moved-by-a-save", BODY), (SLUG, BODY), **{SLUG: place})
    await help_seed.ensure_seed(db_session)

    first, placed = await _named(db_session)
    assert first.deleted_at is not None
    assert (placed.slug, placed.deleted_at) == (SLUG, None)


@pytest.mark.asyncio
async def test_two_copies_the_admin_placed_both_stay(db_session):
    await _left_by_an_older_version(
        db_session, ("moved-by-a-save", BODY), (SLUG, BODY),
        **{SLUG: {"icon": "Star"}, "moved-by-a-save": {"sort_order": 99}},
    )
    await help_seed.ensure_seed(db_session)
    assert [a.deleted_at for a in await _named(db_session)] == [None, None]


@pytest.mark.asyncio
async def test_without_a_holder_the_up_to_date_copy_gets_the_address(db_session):
    await _left_by_an_older_version(db_session, ("first-move", BODY), ("second-move", OURS))
    await help_seed.ensure_seed(db_session)

    starter, ours = await _named(db_session)
    assert (starter.slug, starter.deleted_at) == (SLUG, None)
    assert (ours.slug, ours.deleted_at, _body(ours)) == ("second-move", None, OURS)


@pytest.mark.asyncio
async def test_a_moved_article_alone_gets_its_address_back(db_session):
    await _left_by_an_older_version(db_session, ("moved-by-a-save", OURS))
    assert await help_seed.ensure_seed(db_session) == 0

    [article] = await _named(db_session)
    assert (article.slug, _body(article)) == (SLUG, OURS)


@pytest.mark.asyncio
@pytest.mark.parametrize("hidden", ["trash", "draft"])
async def test_an_address_held_by_a_hidden_article_goes_to_the_one_shown(db_session, hidden):
    await _left_by_an_older_version(db_session, ("moved-by-a-save", OURS), (SLUG, BODY))
    _, holder = await _named(db_session)
    if hidden == "trash":
        holder.deleted_at = datetime(2026, 11, 5, tzinfo=UTC)
    else:
        holder.is_draft = True
    await db_session.commit()

    await help_seed.ensure_seed(db_session)

    ours, holder = await _named(db_session)
    assert (ours.slug, _body(ours)) == (SLUG, OURS)
    assert (holder.deleted_at is not None, holder.is_draft) == (hidden == "trash", hidden == "draft")


@pytest.mark.asyncio
async def test_an_article_the_admin_hid_stays_hidden(db_session):
    await _left_by_an_older_version(db_session, ("moved-by-a-save", OURS), (SLUG, BODY))
    ours, _ = await _named(db_session)
    ours.is_draft = True
    await db_session.commit()

    await help_seed.ensure_seed(db_session)

    ours, starter = await _named(db_session)
    assert (ours.is_draft, ours.slug) == (True, "moved-by-a-save")
    assert (starter.slug, starter.deleted_at) == (SLUG, None)
