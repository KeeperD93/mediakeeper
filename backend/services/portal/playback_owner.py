"""Which rows of the playback tables belong to a player, and which belong to somebody else."""
from collections.abc import Collection
from enum import Enum

from sqlalchemy import Select, and_, false, func, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from models.portal.profile import UserProfile
from models.user import User
from services.portal.account_state import ACTIVE_ACCOUNT

# What tells two players apart on a row: the Emby id, plus the name wherever the id
# alone cannot answer, the same two steps ``played_by`` takes.
PlayerKey = tuple[str, str]


class Holding(Enum):
    """Who answers for an Emby id: the three cases :func:`played_by` tells apart."""

    # No profile holds the id, as after the media server was reinstalled: each login
    # claims the rows bearing its own name.
    NOBODY = "nobody"
    # One holder takes every row of the id, whatever name is on it.
    ONE = "one"
    # Two live profiles or more: only the name on a row says whose it is, and a name
    # none of them carries leaves the row to nobody.
    SEVERAL = "several"


def _shared_ids(live: bool = True) -> Select:
    """The Emby ids more than one live profile holds, or one profile of any kind when not ``live``."""
    return (
        select(UserProfile.emby_user_id)
        .join(User, User.id == UserProfile.user_id)
        .where(UserProfile.emby_user_id.is_not(None), ACTIVE_ACCOUNT if live else true())
        .group_by(UserProfile.emby_user_id)
        .having(func.count() > 1)
    )


def _linked_ids() -> Select:
    """Every Emby id a profile holds, live or not."""
    return select(UserProfile.emby_user_id).where(UserProfile.emby_user_id.is_not(None))


async def _id_sets(db: AsyncSession, live: bool = True) -> tuple[set[str], set[str]]:
    """Every Emby id a profile holds, then those :func:`_shared_ids` calls shared."""
    linked = set((await db.execute(_linked_ids())).scalars().all())
    return linked, set((await db.execute(_shared_ids(live))).scalars().all())


async def holding_of(db: AsyncSession, emby_user_id: str) -> Holding:
    """Which of :class:`Holding`'s three cases this Emby id falls in.

    Read from the same two subqueries :func:`played_by` uses, so resolving one id and
    reading its rows can never draw the line in different places.
    """
    linked, shared = await _id_sets(db)
    if emby_user_id not in linked:
        return Holding.NOBODY
    return Holding.SEVERAL if emby_user_id in shared else Holding.ONE


async def single_holder_ids(db: AsyncSession, live: bool = True) -> set[str]:
    """The Emby ids whose every row goes to one player, so the name on it settles nothing.

    The mirror of :func:`played_by`, which lets a name split the rows of an id in exactly
    two cases: an id two live profiles share, and an id no profile holds at all — where
    each login claims the rows bearing its own name, as after the media server was
    reinstalled. Anywhere else a single holder takes every row of the id, and two names on
    it are one player renamed. Read from the same two subqueries the clause itself uses, so
    the two can never draw the line in different places. ``live`` is the clause's own.
    """
    linked, shared = await _id_sets(db, live)
    return linked - shared


def player_key(user_id: str, lowered_name: str, single_holder: Collection[str]) -> PlayerKey:
    """The player a row belongs to, as far as the stored columns can tell them apart.

    ``single_holder`` comes from :func:`single_holder_ids`. ``lowered_name`` must come from
    ``func.lower(model.user_name)``: the database's own comparison, so this agrees with
    :func:`played_by` on the accented letters ``lower()`` leaves alone under the C locale
    of production.
    """
    return (user_id, "") if user_id in single_holder else (user_id, lowered_name)


def played_by(
    model, emby_user_id: str | InstrumentedAttribute | None, login: str | InstrumentedAttribute | None,
    live: bool = True,
):
    """WHERE clause for a player's rows of ``model`` (sessions, pause events), ``None`` for nobody.

    Takes one player's values, or the columns ``UserProfile.emby_user_id`` and
    ``User.username`` to join every account to its own rows in one query.

    Never by pseudo, which anyone can choose. The Emby id decides, unless several *live*
    profiles share it: then only the name tells them apart. A deactivated, expired or
    deleted profile no longer splits an id — it earns nothing, so it leaves every row of
    that id to whoever still holds it. Sign-in does not follow that last step on purpose
    (``emby_auth._imported_account``): reading rows is not opening a session, and letting
    a dead profile's name through would open the live holder's account to someone the
    media server still authenticates. The login, compared without case (A to Z only,
    under the C locale of production), also claims the rows of an Emby account linked to
    no profile, as after Emby is reinstalled.

    ``live`` says whether the account read is live itself. One that is not never takes the
    rows of whoever holds its id today: any other profile on it leaves it its own name.
    """
    named = func.lower(model.user_name) == func.lower(login) if login else false()
    clauses = []
    if emby_user_id:
        clauses.append(
            and_(model.user_id == emby_user_id, or_(model.user_id.not_in(_shared_ids(live)), named))
        )
    if login:
        # Any profile holding the id, live or not: a namesake never claims a linked id.
        clauses.append(and_(named, model.user_id.not_in(_linked_ids())))
    return or_(*clauses) if clauses else None
