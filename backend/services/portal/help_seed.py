"""Help Center starter articles: created once at boot, kept at their address, brought up
to date while untouched, and stripped of their starter translations once the admin
rewrites the French text."""
from __future__ import annotations

import json
import logging
from datetime import UTC, datetime

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.portal_content import (
    HELP_LANGS,
    HELP_SOURCE_LANG,
    HELP_STARTERS_GIVEN_SETTING,
)
from models.portal.help import HelpArticle, HelpArticleTranslation
from models.settings import Setting
from services.portal.help_content import HELP_SEED
from services.portal.help_known_texts import FORMER_TITLES, KNOWN_TEXTS
from services.portal.help_sanitize import (
    fingerprint,
    resolve_unique_slug,
    sanitize_html,
)
from services.settings import set_setting

logger = logging.getLogger("mediakeeper.portal.help")

STARTER_SLUGS = frozenset(entry["slug"] for entry in HELP_SEED)


def _is_starter(translation: HelpArticleTranslation, entry: dict) -> bool:
    """Whether it is the text we wrote, of today or of a former version, without a word of the admin."""
    known = KNOWN_TEXTS.get(entry["slug"], {}).get(str(translation.lang), ())
    return fingerprint(translation.title, translation.body_html) in known


def _bring_up_to_date(translation: HelpArticleTranslation, entry: dict) -> bool:
    """Give a former starter text the words of today. Returns whether something changed."""
    title, body = _starter_text(entry, translation.lang)
    if not _is_starter(translation, entry) or (
        fingerprint(translation.title, translation.body_html) == fingerprint(title, body)
    ):
        return False
    translation.title, translation.body_html = title, body
    return True


def _starter_text(entry: dict, lang: str) -> tuple[str, str]:
    return entry[lang]["title"][:300], sanitize_html(entry[lang]["body_html"])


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
                HelpArticleTranslation.title.in_(
                    [entry[HELP_SOURCE_LANG]["title"], *FORMER_TITLES.get(entry["slug"], ())],
                ),
            ),
        ))
    )
    return list(rows.scalars().unique())


def _untouched(article: HelpArticle, entry: dict) -> bool:
    return all(_is_starter(t, entry) for t in article.translations)


def _trash_spares(entry: dict, shown: list[HelpArticle]) -> list[HelpArticle]:
    """The copies of a starter article the readers keep. Older versions moved its slug
    at each save, then made it again at the next start. Of copies nobody wrote in, one
    is enough: the one the admin gave a place or an icon, else the first. A single other
    text, and all stay: it may be the admin's, outdated, or another article's."""
    if not all(_untouched(a, entry) for a in shown):
        return shown
    starter = (entry["category"], entry.get("icon"), entry.get("sort_order", 0))
    kept = [a for a in shown if (a.category, a.icon, a.sort_order) != starter]
    kept = kept or [min(shown, key=lambda a: a.id)]
    for article in shown:
        if article not in kept:
            article.deleted_at = datetime.now(UTC)
            logger.info("[HELP] Spare copy of a starter article moved to the trash: id=%s", article.id)
    return kept


async def _give_address_back(
    db: AsyncSession, entry: dict, copies: list[HelpArticle], *, first_pass: bool,
) -> bool:
    """The first-login wizard finds a starter article by its slug: one the readers can
    open holds it, rather than a draft, an article in the trash or nobody, and first
    one that is up to date. Returns whether something changed."""
    before = [a for a in copies if a.deleted_at is None and not a.is_draft]
    if not before:
        return False
    shown = _trash_spares(entry, before) if first_pass else before
    if any(a.slug == entry["slug"] for a in shown):
        return len(shown) < len(before)
    for article in copies:
        if article.slug == entry["slug"]:
            article.slug = await resolve_unique_slug(db, article.slug)
            await db.flush()
    heir = max(shown, key=lambda a: (_untouched(a, entry), max(t.updated_at for t in a.translations)))
    heir.slug = entry["slug"]
    await db.flush()
    return True


async def _given_starters(db: AsyncSession) -> set[str] | None:
    """Slugs of the starter articles already given, None before the first count. An
    unreadable list counts as empty: what is missing is given again, no copy is sorted
    out a second time."""
    row = (await db.execute(
        select(Setting.value).where(Setting.key == HELP_STARTERS_GIVEN_SETTING)
    )).first()
    if row is None:
        return None
    try:
        slugs = json.loads(row.value or "[]")
    except ValueError:
        slugs = None
    if not isinstance(slugs, list):
        logger.warning("[HELP] Unreadable list of the starter articles given, counted again")
        return set()
    return {slug for slug in slugs if isinstance(slug, str)}


async def ensure_seed(db: AsyncSession) -> int:
    """Create the starter articles this instance never had, and bring those there are up to
    date while their French text is untouched: a former text becomes that of today, a missing
    language is added. One the admin removed for good stays removed, and an article the admin
    edited, or put in the trash, stays as it is: so does an English text of theirs. Returns
    the number of articles created."""
    known = await _given_starters(db)
    given = known or set()
    created = 0
    changed = False
    for entry in HELP_SEED:
        copies = await _starter_copies(db, entry)
        if copies:
            changed |= await _give_address_back(db, entry, copies, first_pass=known is None)
        elif entry["slug"] in given:
            continue
        else:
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
            present = {t.lang: t for t in article.translations}
            for lang in HELP_LANGS:
                if lang in present:
                    changed |= _bring_up_to_date(present[lang], entry)
                    continue
                title, body = _starter_text(entry, lang)
                article.translations.append(HelpArticleTranslation(lang=lang, title=title, body_html=body))
                changed = True
    if not STARTER_SLUGS <= given:
        await set_setting(
            db, HELP_STARTERS_GIVEN_SETTING, json.dumps(sorted(given | STARTER_SLUGS)), commit=False,
        )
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
        entry = next((entry for entry in HELP_SEED if _is_starter(translation, entry)), None)
        if entry and not _is_starter(french, entry):
            article.translations.remove(translation)
