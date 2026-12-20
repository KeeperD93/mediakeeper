"""Which rows of the playback tables belong to a player, and which belong to somebody else."""
from sqlalchemy import Select, and_, false, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.profile import UserProfile
from models.user import User
from services.portal.account_state import ACTIVE_ACCOUNT

# What tells two players apart on a row: the Emby id, plus the name on a shared id,
# the same step ``played_by`` takes.
PlayerKey = tuple[str, str]


def _shared_ids() -> Select:
    """The Emby ids more than one live profile holds."""
    return (
        select(UserProfile.emby_user_id)
        .join(User, User.id == UserProfile.user_id)
        .where(UserProfile.emby_user_id.is_not(None), ACTIVE_ACCOUNT)
        .group_by(UserProfile.emby_user_id)
        .having(func.count() > 1)
    )


async def shared_emby_ids(db: AsyncSession) -> set[str]:
    """:func:`_shared_ids` read as values, for the players a row has to be ranked against."""
    return set((await db.execute(_shared_ids())).scalars().all())


def player_key(user_id: str, lowered_name: str, shared: set[str]) -> PlayerKey:
    """The player a row belongs to, as far as the stored columns can tell them apart.

    ``lowered_name`` must come from ``func.lower(model.user_name)``: the database's own
    comparison, so this agrees with :func:`played_by` on the accented letters ``lower()``
    leaves alone under the C locale of production.
    """
    return (user_id, lowered_name) if user_id in shared else (user_id, "")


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
        clauses.append(
            and_(model.user_id == emby_user_id, or_(model.user_id.not_in(_shared_ids()), named))
        )
    if login:
        # Any profile holding the id, live or not: a namesake never claims a linked id.
        linked = select(UserProfile.emby_user_id).where(UserProfile.emby_user_id.is_not(None))
        clauses.append(and_(named, model.user_id.not_in(linked)))
    return or_(*clauses) if clauses else None
