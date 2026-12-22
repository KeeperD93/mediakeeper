"""The names and devices each account has signed in with."""
from datetime import UTC, datetime

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, UniqueConstraint

from models.base import Base


class AccountSignIn(Base):
    """One name and one device an account signed in with, once and for all.

    The sign-in log cannot answer for either: it holds the name typed, not an
    account, and the administrator empties it. A device is a browser and a system,
    never an address. CASCADE: strictly personal, it leaves with the account, so
    whoever is given its name later starts from nothing.
    """

    __tablename__ = "account_sign_ins"
    __table_args__ = (
        UniqueConstraint("user_id", "name", "device", name="uq_account_sign_ins"),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    # As typed, lower-cased: the media server may know the account by another name.
    name = Column(String(100), nullable=False, index=True)
    # Empty for a browser nothing names. None on the one row that stands for every
    # device forgotten when the administration reset the password.
    device = Column(String(120), nullable=True)
    first_seen_at = Column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False,
    )
