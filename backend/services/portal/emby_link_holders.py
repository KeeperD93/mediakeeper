"""Who holds each media-server user, and how one changes hands."""
from collections import Counter
from dataclasses import dataclass
from typing import Any

from sqlalchemy import ColumnElement, delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.account_names import fold_account_name
from models.portal.account_sign_in import AccountSignIn
from models.portal.profile import UserProfile
from models.portal.push_subscription import PushSubscription
from models.user import User
from services.emby.users import email_from_emby_user, emby_avatar_url, is_emby_avatar
from services.portal.account_state import (
    administers,
    in_service,
    never_let_in,
    opens_by_link,
)
from services.portal.emby_links import lock_emby_links

from .admin_users_audit import record_audit
from .admin_users_constants import (
    ACCOUNT_ACTIVE,
    ACCOUNT_DEACTIVATED,
    ACCOUNT_DELETED,
    ACCOUNT_EXPIRED,
    ACCOUNT_NEVER_ACTIVATED,
    ACTION_USER_EMBY_LINK_CHANGED,
    SOURCE_EMBY,
)
from .admin_users_serialize import is_expired, now_utc


@dataclass(frozen=True, slots=True)
class Account:
    profile: UserProfile
    user: User

    @property
    def state(self) -> str:
        """The word the screens put on it."""
        if self.profile.deleted_at:
            return ACCOUNT_DELETED
        if never_let_in(self.profile, self.user):
            return ACCOUNT_NEVER_ACTIVATED
        if is_expired(self.profile):
            return ACCOUNT_EXPIRED
        return ACCOUNT_ACTIVE if in_service(self.profile, self.user) else ACCOUNT_DEACTIVATED

    @property
    def keeps_its_link(self) -> bool:
        """Somebody comes in through it. Any other gives it up, the account the collector made
        for a play included, or it would keep the real member out."""
        return in_service(self.profile, self.user) and opens_by_link(self.profile, self.user.username)

    def described(self) -> dict[str, Any]:
        """What the screens say of it. ``enters_by_link``: losing it signs somebody out."""
        return {
            "profile_id": self.profile.id,
            "username": self.user.username,
            "state": self.state,
            "administrator": administers(self.profile, self.user.username),
            "enters_by_link": self.keeps_its_link,
        }


async def lock_links_of(db: AsyncSession, *which: ColumnElement[bool]) -> None:
    """Hold the links, and these profiles or all of them, until the commit: before the links of
    several change at once.

    In the order of the accounts, like everything that writes several profiles: met in another
    one, two writers would each wait for the other, and PostgreSQL would cancel one."""
    profiles = select(UserProfile.id).where(*which).order_by(UserProfile.user_id)
    # A recalculation may hold them for long: waited for before the lock every sign-in waits
    # for, by a shared lock, which lets whoever signs in meanwhile write their own.
    await db.execute(profiles.with_for_update(read=True, key_share=True))
    await db.commit()
    await lock_emby_links(db)
    await db.execute(profiles.with_for_update())


async def load_accounts(db: AsyncSession) -> list[Account]:
    rows = await db.execute(
        select(UserProfile, User).join(User, User.id == UserProfile.user_id).order_by(User.username)
    )
    return [Account(profile, user) for profile, user in rows]


def others_on(accounts: list[Account], emby_user_id: str, account: Account | None) -> list[Account]:
    """Who else is linked to this media-server user."""
    return [
        other for other in accounts
        if other.profile.emby_user_id == emby_user_id and (account is None or other.user.id != account.user.id)
    ]


def is_disabled(emby_user: dict[str, Any]) -> bool:
    return bool((emby_user.get("Policy") or {}).get("IsDisabled"))


def mirror(profile: UserProfile, emby_user: dict[str, Any]) -> Counter:
    """Bring the account in line with the media-server user who opens it: where it comes from,
    whether they are blocked there, their email when it has none, and their picture where an
    older version left that of a former link. Counts what changed."""
    changed = Counter()
    if profile.source != SOURCE_EMBY:
        profile.source = SOURCE_EMBY
        changed["relabelled"] += 1
    if profile.emby_is_disabled != is_disabled(emby_user):
        profile.emby_is_disabled = is_disabled(emby_user)
        changed["disabled_synced"] += 1
    if not profile.email and (email := email_from_emby_user(emby_user)):
        profile.email = email
        changed["emails_synced"] += 1
    picture = emby_avatar_url(emby_user["Id"])
    if is_emby_avatar(profile.avatar_url) and profile.avatar_url != picture:
        profile.avatar_url = picture
        changed["pictures"] += 1
    return changed


async def _close_access(db: AsyncSession, account: Account) -> None:
    """Whoever came in through the former link is signed out, their devices stop getting the
    notifications of the account, and it forgets where they last signed in from."""
    await db.execute(delete(PushSubscription).where(PushSubscription.user_id == account.user.id))
    account.profile.last_login_ip = account.profile.last_login_user_agent = None
    # Switched off or not: a sign-in that crossed the switch-off left a session dated after it.
    # Never on an account never let in: the date would have the sign-in page confirm its password.
    if not never_let_in(account.profile, account.user):
        account.profile.tokens_invalidated_at = account.user.tokens_invalidated_at = now_utc()


async def _unlink(
    db: AsyncSession, account: Account, former: dict[str, Any] | None, follows: dict[str, Any] | None = None,
) -> None:
    """The link leaves the account with what it had brought of its media-server user: their
    picture, their email, whether they are blocked there, the names and devices they signed in
    with. Under those names, the account would go on hearing of the tries refused to them.

    ``former``: that user, unknown once gone from the media server. ``follows``: who comes next."""
    profile = account.profile
    if is_emby_avatar(profile.avatar_url):
        profile.avatar_url = None
    if former and profile.email == email_from_emby_user(former):
        profile.email = None
    answers_to = {fold_account_name(name) for name in (account.user.username, follows["Name"] if follows else "")}
    signed_in = await db.execute(
        select(AccountSignIn.id, AccountSignIn.name).where(AccountSignIn.user_id == account.user.id)
    )
    theirs = [row_id for row_id, name in signed_in if fold_account_name(name) not in answers_to]
    await db.execute(delete(AccountSignIn).where(AccountSignIn.id.in_(theirs)))
    profile.emby_user_id = profile.emby_is_disabled = None


async def free_emby_user(
    db: AsyncSession, accounts: list[Account], emby_user: dict[str, Any], account: Account | None,
    trace: dict[str, Any],
) -> None:
    """Take this media-server user back from every other account, before they go to this one:
    left on one switched off, the link would still refuse them at sign-in."""
    for other in others_on(accounts, emby_user["Id"], account):
        if opens_by_link(other.profile, other.user.username):
            await _close_access(db, other)
        await _unlink(db, other, emby_user)
        await record_audit(
            db, target_user_id=other.user.id, action=ACTION_USER_EMBY_LINK_CHANGED, commit=False, **trace,
        )


async def give_link(
    db: AsyncSession, account: Account, emby_user: dict[str, Any], trace: dict[str, Any],
    former: dict[str, Any] | None = None,
) -> Counter:
    """Link the account to this media-server user. It may change hands: ``former`` is who
    loses it, if the media server still knows them."""
    profile, emby_user_id = account.profile, emby_user["Id"]
    replaced = bool(profile.emby_user_id and profile.emby_user_id != emby_user_id)
    if replaced:
        await _close_access(db, account)
        await _unlink(db, account, former, emby_user)
    profile.avatar_url = profile.avatar_url or emby_avatar_url(emby_user_id)
    profile.emby_user_id = emby_user_id
    changed = mirror(profile, emby_user)
    await record_audit(
        db, target_user_id=account.user.id, action=ACTION_USER_EMBY_LINK_CHANGED,
        payload={"emby_user_id": emby_user_id, "emby_username": emby_user["Name"], "replaced": replaced},
        commit=False, **trace,
    )
    return changed
