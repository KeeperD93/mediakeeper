"""Global request status per title, for the portal "already requested" marks."""
from collections.abc import Collection

from sqlalchemy import select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from constants.requests import (
    REQUEST_APPROVED,
    REQUEST_AVAILABLE,
    REQUEST_PENDING,
    REQUEST_REJECTED,
)
from models.portal.profile import UserProfile
from models.portal.request import MediaRequest
from services.portal._display_name import public_display_name
from services.portal._leaderboard_helpers import UNNAMED
from services.portal.title_key import title_key


async def get_batch_status(
    db: AsyncSession,
    titles: Collection[tuple[str, int]],
    *,
    anonymize: bool = False,
    name_everyone: bool = False,
    viewer_id: int | None = None,
    lang: str = "fr",
) -> dict:
    """
    Return the most relevant request status per title, a media type and a TMDB id, under its ``title_key``.

    Priority order (highest first):
        approved > pending > available > rejected

    ``rejected`` IS returned so MediaCard can surface the "Rejected"
    sash and swap the CTA to "Re-request" — but any fresher active
    status for the same item wins via the priority table.

    ``requested_by`` is the requester's public name, as the chat shows it:
    their pseudo, the generated one while they never picked theirs, the
    admin label for an admin. The sign-in name never leaves the server
    here, admins included: the admin request queue keeps it to moderate.
    The generated pseudo and the admin label follow ``lang``.

    When ``anonymize`` is True, ``requested_by``, ``requested_by_deleted``
    and ``reject_reason`` are stripped so the caller can't tell who filed
    or moderated each request — only status and date stay visible. Used
    for non-admins when the Portal-wide ``anonymize_requests`` flag is
    on; admins always see the full payload to moderate.

    A private profile and a closed or deleted account are not named either, unless ``name_everyone``:
    ``requested_by`` is then empty, for all but the admins.

    ``reject_reason`` was written for the requester: it goes to them (``viewer_id``) and to the
    admins.

    Archived requests are left out, like in the Requests lists.
    """
    if not titles:
        return {}

    # Pick the "best" (highest priority) status per title.
    PRIO = {REQUEST_APPROVED: 3, REQUEST_PENDING: 2, REQUEST_AVAILABLE: 1, REQUEST_REJECTED: 0}
    rows = await db.execute(
        select(
            MediaRequest,
            UserProfile.display_name,
            UserProfile.display_name_must_set,
            UNNAMED,
        )
        .join(UserProfile, UserProfile.user_id == MediaRequest.user_id, isouter=True)
        .where(
            tuple_(MediaRequest.media_type, MediaRequest.tmdb_id).in_(titles),
            MediaRequest.status.in_(list(PRIO)),
            MediaRequest.archived_at.is_(None),
        )
        .order_by(MediaRequest.created_at.desc())
    )

    out: dict[str, dict] = {}
    for req, display, must_set, unnamed in rows.all():
        key = title_key(req.media_type, req.tmdb_id)
        existing = out.get(key)
        new_prio = PRIO.get(req.status, 0)
        if existing and PRIO.get(existing["status"], 0) >= new_prio:
            continue
        entry: dict = {
            "status": req.status,
            "requested_at": req.created_at.isoformat() if req.created_at else None,
            "request_id": req.id,
            "retry_count": req.retry_count or 0,
        }
        if not anonymize:
            theirs = name_everyone or (req.user_id is not None and req.user_id == viewer_id)
            entry["reject_reason"] = (
                req.reject_reason if theirs and req.status == REQUEST_REJECTED else None
            )
            # ``user_id IS NULL`` after GDPR-purge (FK ``SET NULL`` since
            # migration 041). Flag it so the frontend renders an i18n
            # placeholder instead of ``user#None``.
            if req.user_id is None:
                entry["requested_by"] = None
                entry["requested_by_deleted"] = True
            else:
                entry["requested_by"] = None if unnamed and not name_everyone else public_display_name(
                    display, must_set, req.user_id, lang,
                )
                entry["requested_by_deleted"] = False
        out[key] = entry
    return out
