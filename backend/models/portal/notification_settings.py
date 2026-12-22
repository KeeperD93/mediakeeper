"""What a member chose to be told about — one row per account."""
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Time,
    false,
)

from constants.notification_timing import QUIET_FROM, QUIET_UNTIL, SUMMARY_AT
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
    # When the phones may be told, on the clock of the instance.
    quiet_enabled = Column(Boolean, nullable=False, default=False, server_default=false())
    quiet_from = Column(
        Time, nullable=False, default=QUIET_FROM, server_default=QUIET_FROM.isoformat()
    )
    quiet_until = Column(
        Time, nullable=False, default=QUIET_UNTIL, server_default=QUIET_UNTIL.isoformat()
    )
    summary_enabled = Column(Boolean, nullable=False, default=False, server_default=false())
    summary_at = Column(
        Time, nullable=False, default=SUMMARY_AT, server_default=SUMMARY_AT.isoformat()
    )
    # The first day a summary may go out, then when the last one was settled: sent, or
    # found to have nothing to say.
    summary_from = Column(Date, nullable=True)
    summary_settled_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
