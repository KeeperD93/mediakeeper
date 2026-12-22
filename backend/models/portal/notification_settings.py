"""What a member chose to be told about — one row per account."""
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    ForeignKey,
    Integer,
)

from models.base import Base


class UserNotificationSettings(Base):
    """A member's notification choices, kept as deviations from the defaults.

    CASCADE on ``user_id``: strictly personal data, it leaves with the account.
    ``situations`` holds only the lines the member moved, keyed by notification
    type — a box left as it was born stores nothing, so a default changed later
    follows for everyone who never touched it. The row itself is born on the
    first change; its absence means every default.
    """

    __tablename__ = "user_notification_settings"

    id = Column(Integer, primary_key=True)
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    situations = Column(JSON, nullable=True)
    created_at = Column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
