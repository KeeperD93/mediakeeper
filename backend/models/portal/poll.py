from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from constants.polls import DESCRIPTION_MAX_CHARS, POLL_AUDIENCES, QUESTION_MAX_CHARS
from models.base import Base


class Poll(Base):
    """A question the administrators ask. Open until ``ends_at``: closing one moves that date."""

    __tablename__ = "polls"
    __table_args__ = (
        CheckConstraint("NOT (anonymous AND names_visible)", name="ck_poll_anonymous_hides_names"),
        CheckConstraint(f"audience IN {POLL_AUDIENCES}", name="ck_poll_audience"),
    )

    id                  = Column(Integer, primary_key=True)
    author_id           = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    question            = Column(String(QUESTION_MAX_CHARS), nullable=False)
    description         = Column(String(DESCRIPTION_MAX_CHARS), nullable=True)
    # The answers to choose from. None at all: the members write theirs.
    options             = Column(JSON, nullable=False)
    # An answer to write, after the last of ``options``, or the only one there is.
    free_text           = Column(Boolean, nullable=False)
    multiple            = Column(Boolean, nullable=False)
    anonymous           = Column(Boolean, nullable=False)
    results_visible     = Column(Boolean, nullable=False)
    names_visible       = Column(Boolean, nullable=False)
    audience            = Column(String(12), nullable=False)
    revision            = Column(Integer, nullable=False, default=1)
    # Anonymous polls: every answer, in one value. A row each would give their authors away, by its
    # number or by the transaction that wrote it. Only ``services.portal.polls._ballots`` reads it.
    ballots: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False, default=list, deferred=True, deferred_raiseload=True,
    )
    # For how long the members see the result once it is over; empty: they never do.
    result_days         = Column(Integer, nullable=True)
    ends_at             = Column(DateTime(timezone=True), nullable=False, index=True)
    created_at          = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC))
    announced_at        = Column(DateTime(timezone=True), nullable=True)
    # The day of the last reminder, on the clock of the instance.
    reminded_on         = Column(Date, nullable=True)
    # The end was seen to: nothing of it left on the bells, but its result if there is one to show.
    end_announced_at    = Column(DateTime(timezone=True), nullable=True)


class PollAnswer(Base):
    """A member answered a poll. Never dated: with the numbers on show, the moment would tell the answer."""

    __tablename__ = "poll_answers"
    __table_args__ = (
        UniqueConstraint("poll_id", "user_id", name="uq_poll_answer_member"),
        CheckConstraint("value IS NULL OR proof IS NULL", name="ck_poll_answer_never_both"),
    )

    id      = Column(Integer, primary_key=True)
    poll_id = Column(Integer, ForeignKey("polls.id", ondelete="CASCADE"), nullable=False)
    # Their voice outlives their account, without their name.
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    # The answer itself, or nothing once an administrator removed it. ``none_as_null``: the JSON word
    # ``null`` would count as one. Never filled for an anonymous poll, which keeps ``proof`` instead:
    # it recognises the device that answered, and says nothing of the answer.
    value   = Column(JSON(none_as_null=True), nullable=True)
    proof   = Column(String(64), nullable=True)
    # Their XP waits for the end of the poll (``services.portal.polls._settle``).
    xp_due  = Column(Boolean, nullable=False, default=False)
