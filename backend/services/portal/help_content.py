"""Help Center seed — aggregator.

Imports the per-category lists and exposes ``HELP_SEED`` consumed by
``services.portal.help_seed.ensure_seed`` at app boot. Splitting by category
keeps each file under the 300-line file-size cap and makes the
content easier to scan / edit. Each entry carries its French text
(``"fr"``) and its English translation (``"en"``, from ``help_content_en``).
"""
from __future__ import annotations

from services.portal.help_content_en import HELP_EN
from services.portal.help_content_general import (
    HELP_GENERAL,
    HELP_ISSUES,
    HELP_MISC,
)
from services.portal.help_content_lists import HELP_LISTS
from services.portal.help_content_profile import HELP_PROFILE
from services.portal.help_content_requests import HELP_REQUESTS

HELP_SEED: list[dict] = [
    {**entry, "en": HELP_EN[entry["slug"]]}
    for entry in (
        *HELP_GENERAL,
        *HELP_REQUESTS,
        *HELP_PROFILE,
        *HELP_LISTS,
        *HELP_ISSUES,
        *HELP_MISC,
    )
]
