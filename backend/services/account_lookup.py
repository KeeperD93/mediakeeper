"""The account a sign-in name points to, and the names already taken.

Compared as ``fold_account_name`` does, never by the database: in the locale of production,
its ``lower()`` leaves an accented capital as it is, and of two twins only shows one."""
from sqlalchemy import ColumnElement, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.account_names import fold_account_name
from models.user import User


def the_one_spelled(alike: list[User], name: str) -> User | None:
    """Of accounts whose names differ by their case alone, the only one, or the one spelled the
    same. Never a guess: whoever is let in reads the account."""
    if len(alike) > 1:
        alike = [user for user in alike if user.username == name]
    return alike[0] if alike else None


async def account_named(db: AsyncSession, name: str) -> User | None:
    """The account of this name in any case, as Emby itself signs in (``the_one_spelled``), as
    it is now: a sign-in asks before and after the media server has answered."""
    folded = fold_account_name(name)
    accounts = await db.execute(select(User.id, User.username))
    alike = [user_id for user_id, username in accounts if fold_account_name(username) == folded]
    # Asked for nobody too: the answer to an unknown name takes as long.
    found = select(User).where(User.id.in_(alike)).execution_options(populate_existing=True)
    return the_one_spelled(list(await db.scalars(found)), name)


async def spellings_of(
    db: AsyncSession, name: str, column: ColumnElement[str], *where: ColumnElement[bool],
) -> list[str]:
    """How the rows of the sign-in log or its blocks that meet ``where`` write this name. Folded
    today, it kept its accents, or its capitals too, in what older versions stored."""
    folded = fold_account_name(name)
    written = await db.scalars(select(column).where(column.is_not(None), *where).distinct())
    return [spelling for spelling in written if fold_account_name(spelling) == folded]


async def names_taken(db: AsyncSession) -> set[str]:
    """Every account name, folded."""
    return {fold_account_name(name) for name in await db.scalars(select(User.username))}
