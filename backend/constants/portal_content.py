"""Codes the Help Center and News admin routes return for a rejected input."""
from __future__ import annotations

from typing import Final

CONTENT_REQUIRED: Final[str] = "content_required"
CONTENT_TOO_LONG: Final[str] = "content_too_long"
CONTENT_UNREADABLE: Final[str] = "content_unreadable"
INVALID_CATEGORY: Final[str] = "invalid_category"
INVALID_IMAGE_URL: Final[str] = "invalid_image_url"
INVALID_LANG: Final[str] = "invalid_lang"
START_AT_MUST_PRECEDE_END_AT: Final[str] = "start_at_must_precede_end_at"

# What a news item says, its formatting left out, and what it may weigh with it.
NEWS_TEXT_MAX_CHARS: Final[int] = 10_000
NEWS_HTML_MAX_CHARS: Final[int] = 100_000

# Languages a Help article is written in; the editor writes the French one.
HELP_LANGS: Final[tuple[str, ...]] = ("fr", "en")
HELP_SOURCE_LANG: Final[str] = "fr"

# Setting: the starter articles this instance was given once, as a JSON list of slugs.
HELP_STARTERS_GIVEN_SETTING: Final[str] = "portal.help.starters_given"
