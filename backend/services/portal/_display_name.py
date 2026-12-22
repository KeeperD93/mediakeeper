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
language it was generated in (an EN viewer may then see the FR form).

Staff accounts follow the same rule and carry a ``badge`` beside their name
(:func:`staff_badge`). A name they never picked is theirs in storage only:
provisioning once copied the sign-in name there, so the profile carries the
"still owes a name" flag and every surface renders the generated pseudo. A
name they did pick is shown verbatim, their sign-in name included if that is
what they chose.
"""
from __future__ import annotations

from constants.staff_badge import STAFF_BADGE_ADMIN
from services.portal._pseudo_words import PSEUDO_LANGUAGES, generate_pseudo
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
) -> str:
    """Name other viewers see for a stored profile name.

    One rule for members and staff alike: a profile that still owes a name
    shows the generated pseudo, whatever sits in storage.
    """
    return resolve_display_name(None if must_set else display_name, user_id, lang)


def names_by_language(
    display_name: str | None, must_set: bool | None, user_id: int,
) -> dict[str, str] | None:
    """The generated pseudo in every language it is read in, for what reaches several
    viewers at once; ``None`` for a chosen name, the same for all of them."""
    if not must_set and (display_name or "").strip():
        return None
    return {lang: generate_pseudo(user_id, lang) for lang in PSEUDO_LANGUAGES}
