"""The window a message opens for its reader and its situation."""
from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)

from models.base import Base


class PushWindow(Base):
    """Until when the next messages of one situation wait, to reach a member as one.

    CASCADE on ``user_id``: strictly personal data, it leaves with the account. The row
    stays once closed, and serves the next window.
    """

    __tablename__ = "push_windows"
    __table_args__ = (UniqueConstraint("user_id", "kind", name="uq_push_windows_user_kind"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    kind = Column(String(50), nullable=False)
    closes_at = Column(DateTime(timezone=True), nullable=False)
    # The lines of the bell that wait for the end, by number; empty when none does.
    waiting = Column(JSON(none_as_null=True), nullable=True)
