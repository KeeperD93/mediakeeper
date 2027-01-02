"""Slug and plain-text helpers for the Help Center.

The HTML sanitiser used to live here too. It moved to
``_html_sanitize.py`` so the GDPR opt-in surface can share the exact
same Tiptap → bleach pipeline. ``sanitize_html`` is still re-exported
from this module so older imports keep working.
"""
from __future__ import annotations

import hashlib
import html
import re
import unicodedata
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.db_locks import LOCK_HELP_SLUG
from core.database import lock_until_commit
from models.portal.help import HelpArticle
from services.portal._html_sanitize import sanitize_html

__all__ = ["fingerprint", "resolve_unique_slug", "sanitize_html", "shape", "slugify"]


_SLUG_RE = re.compile(r"[^a-z0-9]+")


# What the editor writes by itself around the text it is given, in the lists, the tables and at the end.
_OF_THE_EDITOR = re.compile(
    r'</?(?:thead|tbody|colgroup|col)\b[^>]*>| (?:colspan|rowspan)="1"| style="(?:min-width:[^"]*)?"',
)
_PARAGRAPH_IN_A_CELL = re.compile(r"(<(?:li|td|th)\b[^>]*>)\s*<p>(.*?)</p>", re.DOTALL)
_EMPTY_END = re.compile(r"(?:\s*<p>(?:<br\s*/?>)?</p>)+\s*$")


def shape(body: str | None) -> str:
    """Tags, links and words of a body: neither its spacing, nor the spelling of its entities, nor
    what the editor adds when an article is saved without a word changed."""
    kept = _EMPTY_END.sub("", _PARAGRAPH_IN_A_CELL.sub(r"\1\2", _OF_THE_EDITOR.sub("", body or "")))
    return " ".join(html.unescape(kept).replace("<", " <").replace(">", "> ").split())


def fingerprint(title: str, body: str | None) -> str:
    """The same for two texts that say the same thing in the same shape."""
    return hashlib.sha256(f"{title}\n{shape(body)}".encode()).hexdigest()[:16]


def slugify(title: str, fallback: str = "article") -> str:
    if not title:
        return fallback
    norm = unicodedata.normalize("NFKD", title)
    ascii_only = norm.encode("ascii", "ignore").decode("ascii").lower()
    slug = _SLUG_RE.sub("-", ascii_only).strip("-")
    return slug or fallback


async def _slug_exists(db: AsyncSession, slug: str,
                       exclude_id: Optional[int] = None) -> bool:
    stmt = select(HelpArticle.id).where(HelpArticle.slug == slug)
    if exclude_id is not None:
        stmt = stmt.where(HelpArticle.id != exclude_id)
    return (await db.execute(stmt)).scalar_one_or_none() is not None


async def resolve_unique_slug(db: AsyncSession, base: str,
                              exclude_id: Optional[int] = None) -> str:
    """A slug no article has, and that none takes before the caller commits."""
    await lock_until_commit(db, LOCK_HELP_SLUG)
    candidate = slugify(base)
    if not await _slug_exists(db, candidate, exclude_id=exclude_id):
        return candidate
    for n in range(2, 10000):
        suffixed = f"{candidate}-{n}"
        if not await _slug_exists(db, suffixed, exclude_id=exclude_id):
            return suffixed
    raise RuntimeError("could not resolve unique help slug")
