from sqlalchemy import Column, DateTime, String

from models.base import Base


class ClosedSession(Base):
    """A sign-in closed for good: none of its cookies opens anything any more, copies included.

    Names nobody and no device: the random number of the sign-in, and when the last of its
    cookies is past its end, which lets the row go.
    """
    __tablename__ = "closed_sessions"

    sid        = Column(String(32), primary_key=True)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
