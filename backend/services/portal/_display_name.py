"""Anonymous display-name resolution for user-facing portal surfaces.

Privacy boundary: user-facing endpoints must NEVER expose the raw Emby
username when an account has not picked its own portal pseudo. Silent
accounts render as a stable, friendly ``Renard-Bleu-42`` / ``Blue-Fox-42``
pseudo derived from ``user_id`` (see :mod:`_pseudo_words`), localized to
the viewer — so the same account renders identically across the chat, the
leaderboard, the activity feed and any other user-to-user surface without
revealing the underlying identifier. Admin endpoints keep the raw Emby
``username`` in a dedicated field for operators who need it.

Per-viewer localization only covers the *generated* pseudo. Once a user
confirms or types a display name it is stored verbatim and shown as-is to
every viewer — so a pseudo confirmed from the first-login modal keeps the
language it was generated in (an EN viewer may then see the FR form). No
raw login is ever exposed either way.

Staff accounts follow the same rule and carry a ``badge`` beside the pseudo
(:func:`staff_badge`). Their sign-in name is never shown, even when stored as
their pseudo: older provisioning copied it there without the owner choosing it.
"""
from __future__ import annotations

from constants.staff_badge import STAFF_BADGE_ADMIN
from services.portal._pseudo_words import generate_pseudo
from services.portal.admin_users_constants import ROLE_ADMIN

_BADGE_BY_ROLE: dict[str, str] = {ROLE_ADMIN: STAFF_BADGE_ADMIN}


def resolve_display_name(
    username: str | None,
    user_id: int,
    lang: str = "fr",
) -> str:
    """Resolve the public name for a user.

    Order: an explicitly-set pseudo, then the generated anonymous pseudo for
    accounts that never picked one. An explicitly-set name is returned
    verbatim (no per-viewer localization); only the generated fallback
    follows ``lang``.
    """
    if username is not None and username.strip():
        return username.strip()
    return generate_pseudo(user_id, lang)


def staff_badge(role: str | None) -> str | None:
    """Badge shown beside the pseudo of a staff account, ``None`` for a member."""
    return _BADGE_BY_ROLE.get(role) if role else None


def public_display_name(
    display_name: str | None,
    must_set: bool | None,
    user_id: int,
    lang: str = "fr",
    *,
    role: str | None = None,
    login: str | None = None,
) -> str:
    """Name other viewers see for a stored profile name.

    ``login`` is the account's sign-in name: a staff pseudo equal to it is
    treated as never picked and replaced by the generated pseudo.
    """
    chosen = None if must_set else display_name
    if (
        chosen
        and login
        and staff_badge(role)
        and chosen.strip().casefold() == login.strip().casefold()
    ):
        chosen = None
    return resolve_display_name(chosen, user_id, lang)
