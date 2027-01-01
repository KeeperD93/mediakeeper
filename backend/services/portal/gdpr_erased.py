"""What a GDPR purge does just before an account goes.

Who left is remembered, so that Emby identity is never given an account again: one
``settings`` row per fingerprint, no migration, nothing to lock, and a ZIP restore can
only add to them. A fingerprint keeps a name out of sight, not out of reach: whoever
holds the playback rows can compute it.

Their name comes off the rows that outlive the account, the audit trail included, and
their photos are deleted.
"""
import asyncio
import hashlib

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.full_recalc import LAST_TRACES
from constants.gdpr import GDPR_ERASED_KEY_PREFIX
from models.portal.achievement import UserAchievement
from models.portal.audit import AdminAuditLog
from models.portal.feedback_report import FeedbackReport
from models.portal.profile import UserProfile
from models.portal.request import RequestBlacklist
from models.settings import Setting
from models.user import User
from services.portal.account_state import ACTIVE_ACCOUNT, opens_by_link
from services.portal.admin_users_constants import (
    ACTION_DEBUG_FULL_RECALC_PLAYER,
    ACTION_DEBUG_WATCH_XP_RECALC_PLAYER,
    ACTION_DEBUG_XP_GRANTED,
    ACTION_DEBUG_ZONE_CORRECTION_PLAYER,
    ACTION_USER_CREATED,
    ACTION_USER_EMBY_LINK_CHANGED,
    ACTION_USER_IMPORTED,
    ACTION_USER_NOTIFICATION_SENT,
    ACTION_USER_PLAYS_ERASED,
    ACTION_USER_TAGS_UPDATED,
    SOURCE_LOCAL,
)
from services.portal.avatars import delete_all_avatars
from services.settings import set_settings_map

# What a row about the person copied from them or from their account; the row itself stays.
_PERSONAL_AUDIT_KEYS: dict[str, frozenset[str]] = {
    ACTION_DEBUG_FULL_RECALC_PLAYER: frozenset({LAST_TRACES}),
    ACTION_DEBUG_WATCH_XP_RECALC_PLAYER: frozenset({"undo"}),
    ACTION_DEBUG_XP_GRANTED: frozenset({"note"}),
    ACTION_DEBUG_ZONE_CORRECTION_PLAYER: frozenset({"undo"}),
    ACTION_USER_CREATED: frozenset({"username"}),
    ACTION_USER_EMBY_LINK_CHANGED: frozenset({"emby_user_id", "emby_username"}),
    ACTION_USER_IMPORTED: frozenset({"emby_user_id", "username"}),
    ACTION_USER_NOTIFICATION_SENT: frozenset({"title"}),
    ACTION_USER_PLAYS_ERASED: frozenset({"plays", "measured_since", "left_with"}),
    ACTION_USER_TAGS_UPDATED: frozenset({"tags"}),
}
# What the trail of somebody else may hold of them: the Emby users that account was linked to, then left.
_SAID_OF_ANOTHER: dict[str, frozenset[str]] = {
    ACTION_USER_EMBY_LINK_CHANGED: frozenset({"emby_user_id", "emby_username"}),
    ACTION_USER_PLAYS_ERASED: frozenset({"left_with"}),
}


def _key(kind: str, value: str) -> str:
    return GDPR_ERASED_KEY_PREFIX + hashlib.sha256(f"{kind}:{value}".encode()).hexdigest()


def _identity_keys(emby_user_id: str | None, username: str | None) -> set[str]:
    keys = set()
    if emby_user_id:
        keys.add(_key("id", emby_user_id))
    name = (username or "").strip().lower()
    if name:
        keys.add(_key("name", name))
    return keys


async def load_erased_identities(db: AsyncSession) -> frozenset[str]:
    rows = await db.execute(select(Setting.key).where(Setting.key.startswith(GDPR_ERASED_KEY_PREFIX)))
    return frozenset(rows.scalars())


async def has_erased_somebody(db: AsyncSession) -> bool:
    """Whether an account ever left for good. A local one has no identity to remember: the trail alone still names it."""
    without_account = select(AdminAuditLog.id).where(
        AdminAuditLog.target_user_id.is_not(None), AdminAuditLog.target_user_id.not_in(select(User.id)),
    )
    return bool(await load_erased_identities(db)) or await db.scalar(without_account.limit(1)) is not None


def is_erased(erased: frozenset[str], emby_user_id: str | None, username: str | None) -> bool:
    """By Emby id or by name: a name given to someone else on Emby is blocked too, or that
    person would read the erased person's plays (``playback_owner.played_by``). Creating a
    local account does not check it."""
    return not erased.isdisjoint(_identity_keys(emby_user_id, username))


async def _id_nobody_else_uses(db: AsyncSession, user_id: int, emby_user_id: str | None) -> str | None:
    """Blocking an id another live profile still uses would drop that person's plays. The
    last profile to leave records it: this query flushes the deletions already made in the
    run. A deactivated, expired or deleted profile holds nothing back — it earns from no
    play, so it must not keep an erased person on record. Neither does an account the id
    does not open: nobody watches under it."""
    if not emby_user_id:
        return None
    others = await db.execute(
        select(UserProfile, User.username)
        .join(User, User.id == UserProfile.user_id)
        .where(UserProfile.emby_user_id == emby_user_id, UserProfile.user_id != user_id, ACTIVE_ACCOUNT)
    )
    return None if any(opens_by_link(other, name) for other, name in others) else emby_user_id


async def _remember_identity(db: AsyncSession, user: User) -> None:
    profile = (await db.execute(
        select(UserProfile.emby_user_id, UserProfile.source).where(UserProfile.user_id == user.id)
    )).first()
    # A local account has no Emby identity to remember, unless one was linked to it by name.
    if profile is None or (profile.source == SOURCE_LOCAL and not profile.emby_user_id):
        return
    emby_user_id = await _id_nobody_else_uses(db, user.id, profile.emby_user_id)
    keys = _identity_keys(emby_user_id, user.username)
    await set_settings_map(db, dict.fromkeys(keys, "1"), commit=False)


async def _remove_name_from_kept_rows(db: AsyncSession, user_id: int) -> None:
    """Moderation and the blacklist hold a copy of the name: the link to the account goes
    with the account, the copy would not. ``anonymous`` too, or a report validated later
    would be relayed under the admin's name (``feedback._report_author``)."""
    await db.execute(
        update(FeedbackReport)
        .where(FeedbackReport.reporter_user_id == user_id)
        .values(reporter_name=None, anonymous=True)
        .execution_options(synchronize_session="fetch")
    )
    blacklist = await db.execute(
        select(RequestBlacklist).with_for_update().execution_options(populate_existing=True)
    )
    for row in blacklist.scalars():
        kept = [entry for entry in row.requesters or [] if entry["user_id"] != user_id]
        if len(kept) != len(row.requesters or []):
            row.requesters = kept


async def _lock_trophies(db: AsyncSession, user_id: int) -> None:
    """Take the person's trophy rows before anything here locks their profile.

    ``admin_reset_achievement_for_all`` locks trophy rows first and the profiles it
    found through them second. A purge locking the profile first and reaching the
    trophies through the account deletion would close the cycle: on PostgreSQL one
    of the two is then killed as a deadlock victim. Trophies first on both sides, and in
    the order a check announces them one by one (``notify_unlocks``).
    """
    await db.execute(
        select(UserAchievement.user_id)
        .where(UserAchievement.user_id == user_id)
        .order_by(UserAchievement.id)
        .with_for_update()
    )


async def _remove_person_from_audit(db: AsyncSession, user: User) -> None:
    """The trail outlives the account, what it copied about the person does not, somebody
    else's trail included: their Emby user may have been linked to another account. The
    profile lock makes a correction writing their trace finish first, or find nobody."""
    emby_user_id = (await db.execute(
        select(UserProfile.emby_user_id).where(UserProfile.user_id == user.id).with_for_update()
    )).scalar_one_or_none()
    them = _identity_keys(emby_user_id, user.username)
    rows = await db.execute(
        select(AdminAuditLog).where(
            AdminAuditLog.action.in_(_PERSONAL_AUDIT_KEYS),
            or_(
                AdminAuditLog.target_user_id == user.id,
                AdminAuditLog.action.in_(_SAID_OF_ANOTHER),
            ),
        )
    )
    for row in rows.scalars():
        personal = _PERSONAL_AUDIT_KEYS[row.action]
        if row.target_user_id != user.id:
            named, personal = row.payload or {}, _SAID_OF_ANOTHER[row.action]
            emby_ids = named.get("emby_user_id"), *named.get("left_with", ())
            if all(them.isdisjoint(_identity_keys(one, named.get("emby_username"))) for one in emby_ids):
                continue
        if personal & (row.payload or {}).keys():
            # A new dict: a JSON value changed in place would not be written.
            row.payload = {key: value for key, value in row.payload.items() if key not in personal}
    await db.flush()


async def prepare_erasure(db: AsyncSession, user: User) -> None:
    """Call just before deleting ``user``. The database writes stay in the caller's
    transaction: they leave with the deletion, or not at all.

    A file cannot be rolled back, so the photos go last and before the commit: a purge
    that fails is retried, whereas a photo left by a crash after the commit could never
    be found again."""
    await _lock_trophies(db, user.id)
    await _remember_identity(db, user)
    await _remove_name_from_kept_rows(db, user.id)
    await _remove_person_from_audit(db, user)
    # Those won since the first time too: a check gives a new one with the profile held, which is now ours.
    await _lock_trophies(db, user.id)
    await asyncio.to_thread(delete_all_avatars, user.id)
