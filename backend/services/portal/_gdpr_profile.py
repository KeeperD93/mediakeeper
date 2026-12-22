"""The profile part of the GDPR export, split from ``_gdpr_collect`` to keep both short."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from models.portal.profile import UserProfile


def iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def profile_to_dict(profile: UserProfile) -> dict[str, Any]:
    """Serialise a profile for the export.

    ``admin_notes`` and ``tags`` are stripped on purpose: they are admin
    curation artefacts, not user-generated content, and the user has no
    expectation to see them in their own GDPR export. ``deleted_at`` and
    ``deleted_by_user_id`` are left out too: a deleted account cannot sign
    in to ask for an export, so they would always be empty.
    """
    return {
        "id": profile.id,
        "user_id": profile.user_id,
        "display_name": profile.display_name,
        "display_name_must_set": profile.display_name_must_set,
        "display_name_changed_at": iso(profile.display_name_changed_at),
        "onboarding_completed_at": iso(profile.onboarding_completed_at),
        "avatar_url": profile.avatar_url,
        "avatar_custom_path": profile.avatar_custom_path,
        "bio": profile.bio,
        "favorite_genres": profile.favorite_genres,
        "level": profile.level,
        "xp": profile.xp,
        "selected_badges": profile.selected_badges,
        "selected_title": profile.selected_title,
        "avatar_effect": profile.avatar_effect,
        "is_public": profile.is_public,
        "role": profile.role,
        "language": profile.language,
        "chat_enabled": profile.chat_enabled,
        "chat_muted_until": iso(profile.chat_muted_until),
        "chat_last_read_message_id": profile.chat_last_read_message_id,
        "hide_adult": profile.hide_adult,
        "account_active": profile.account_active,
        "forced_public": profile.forced_public,
        "source": profile.source,
        "emby_user_id": profile.emby_user_id,
        "emby_is_disabled": profile.emby_is_disabled,
        "first_name": profile.first_name,
        "last_name": profile.last_name,
        "email": profile.email,
        "access_start_date": iso(profile.access_start_date),
        "access_end_date": iso(profile.access_end_date),
        "last_seen_at": iso(profile.last_seen_at),
        "last_login_at": iso(profile.last_login_at),
        "last_login_ip": profile.last_login_ip,
        "last_login_user_agent": profile.last_login_user_agent,
        "can_chat": profile.can_chat,
        "can_portal": profile.can_portal,
        "can_problems": profile.can_problems,
        "can_lists": profile.can_lists,
        "can_report_feedback": profile.can_report_feedback,
        "tokens_invalidated_at": iso(profile.tokens_invalidated_at),
        "created_at": iso(profile.created_at),
        "updated_at": iso(profile.updated_at),
    }
