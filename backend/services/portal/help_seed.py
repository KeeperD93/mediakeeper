"""Help Center starter articles: created at boot, given the languages they lack
while untouched, and stripped of their starter translations once the admin
rewrites the French text."""
from __future__ import annotations

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.portal_content import HELP_LANGS, HELP_SOURCE_LANG
from models.portal.help import HelpArticle, HelpArticleTranslation
from services.portal.help_content import HELP_SEED
from services.portal.help_sanitize import sanitize_html, seeded_as_is

_SEED_BY_STARTER_TITLE = {
    (lang, entry[lang]["title"]): entry
    for entry in HELP_SEED
    for lang in HELP_LANGS
    if lang != HELP_SOURCE_LANG and entry.get(lang)
}


def _is_starter(translation: HelpArticleTranslation, entry: dict) -> bool:
    seed = entry.get(translation.lang)
    return bool(seed) and translation.title == seed["title"] and seeded_as_is(
        translation.body_html, seed["body_html"],
    )


def _french(article: HelpArticle) -> HelpArticleTranslation | None:
    return next((t for t in article.translations if t.lang == HELP_SOURCE_LANG), None)


async def _starter_copies(db: AsyncSession, entry: dict) -> list[HelpArticle]:
    """The articles holding a starter entry: under its slug, or under another one
    with its French title (an older editor save could move the slug)."""
    rows = await db.execute(
        select(HelpArticle).outerjoin(HelpArticle.translations).where(or_(
            HelpArticle.slug == entry["slug"],
            and_(
                HelpArticleTranslation.lang == HELP_SOURCE_LANG,
                HelpArticleTranslation.title == entry[HELP_SOURCE_LANG]["title"],
            ),
        ))
    )
    return list(rows.scalars().unique())


async def ensure_seed(db: AsyncSession) -> int:
    """Create the starter articles found under neither their slug nor their French
    title, and give each copy of a starter article the languages it lacks while
    its French text is untouched. Never rewrites a translation: an article the
    admin edited, or put in the trash, stays as it is. Returns the number of
    articles created."""
    created = 0
    changed = False
    for entry in HELP_SEED:
        copies = await _starter_copies(db, entry)
        if not copies:
            article = HelpArticle(
                slug=entry["slug"],
                category=entry["category"],
                icon=entry.get("icon"),
                sort_order=entry.get("sort_order", 0),
                is_draft=False,
            )
            db.add(article)
            created += 1
            copies = [article]
        for article in copies:
            french = _french(article)
            if article.id is not None and (
                article.deleted_at is not None or french is None or not _is_starter(french, entry)
            ):
                continue
            present = {t.lang for t in article.translations}
            for lang in HELP_LANGS:
                if lang in present:
                    continue
                article.translations.append(HelpArticleTranslation(
                    lang=lang,
                    title=entry[lang]["title"][:300],
                    body_html=sanitize_html(entry[lang]["body_html"]),
                ))
                changed = True
    if changed:
        await db.commit()
    return created


def drop_stale_starter_translations(article: HelpArticle) -> None:
    """The admin changed a starter article's French text: its other languages,
    still on their starter text, no longer say the same. They go, and readers
    fall back to the admin's French. The starter entry is read off the
    translation itself, never off the slug an older editor save could move."""
    french = _french(article)
    if french is None:
        return
    for translation in list(article.translations):
        if translation.lang == HELP_SOURCE_LANG:
            continue
        entry = _SEED_BY_STARTER_TITLE.get((translation.lang, translation.title))
        if entry and _is_starter(translation, entry) and not _is_starter(french, entry):
            article.translations.remove(translation)
