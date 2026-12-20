"""Which rows of the playback tables belong to a player."""
from sqlalchemy import and_, false, func, or_, select

from models.portal.profile import UserProfile
from models.user import User
from services.portal.account_state import ACTIVE_ACCOUNT


def played_by(model, emby_user_id: str | None, login: str | None):
    """WHERE clause for a player's rows of ``model`` (sessions, pause events), ``None`` for nobody.

    Never by pseudo, which anyone can choose. The Emby id decides, unless several *live*
    profiles share it: then only the name tells them apart. A deactivated, expired or
    deleted profile no longer splits an id — it earns nothing, so it leaves every row of
    that id to whoever still holds it. Sign-in does not follow that last step on purpose
    (``emby_auth._imported_account``): reading rows is not opening a session, and letting
    a dead profile's name through would open the live holder's account to someone the
    media server still authenticates. The login, compared without case (A to Z only,
    under the C locale of production), also claims the rows of an Emby account linked to
    no profile, as after Emby is reinstalled.
    """
    named = func.lower(model.user_name) == func.lower(login) if login else false()
    clauses = []
    if emby_user_id:
        shared = (
            select(UserProfile.emby_user_id)
            .join(User, User.id == UserProfile.user_id)
            .where(UserProfile.emby_user_id.is_not(None), ACTIVE_ACCOUNT)
            .group_by(UserProfile.emby_user_id)
            .having(func.count() > 1)
        )
        clauses.append(and_(model.user_id == emby_user_id, or_(model.user_id.not_in(shared), named)))
    if login:
        # Any profile holding the id, live or not: a namesake never claims a linked id.
        linked = select(UserProfile.emby_user_id).where(UserProfile.emby_user_id.is_not(None))
        clauses.append(and_(named, model.user_id.not_in(linked)))
    return or_(*clauses) if clauses else None
