"""The account a sign-in name points to."""
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.user import User


def the_one_spelled(alike: list[User], name: str) -> User | None:
    """Of accounts whose names differ by their case alone, the only one, or the one spelled the
    same. Never a guess: whoever is let in reads the account."""
    if len(alike) > 1:
        alike = [user for user in alike if user.username == name]
    return alike[0] if alike else None


async def account_named(db: AsyncSession, name: str) -> User | None:
    """The account of this name in any case, as Emby itself signs in (``the_one_spelled``). The
    exact name counts by itself: not every database lower-cases an accented capital."""
    alike = await db.scalars(
        select(User).where(or_(User.username == name, func.lower(User.username) == name.lower()))
    )
    return the_one_spelled(list(alike), name)
