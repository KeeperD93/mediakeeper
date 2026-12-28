from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)

from constants.adult_marks import MARK_PENDING
from models.base import Base


class AdultMark(Base):
    """A title reported as adult by hand: one row per title, however many report it
    (``AdultMarkReport``).

    Only a ``confirmed`` row hides anything. Rejected rows are kept, or the title
    could be reported again. No name is copied: it would outlive the account.
    """

    __tablename__ = "adult_marks"
    __table_args__ = (
        UniqueConstraint("tmdb_id", "media_type", name="uq_adult_marks_media"),
    )

    id = Column(Integer, primary_key=True)
    tmdb_id = Column(Integer, nullable=False)
    media_type = Column(String(20), nullable=False)
    title = Column(String(500), nullable=False)
    year = Column(Integer, nullable=True)
    poster_url = Column(String(500), nullable=True)
    status = Column(String(20), server_default=MARK_PENDING, nullable=False, index=True)
    # SET NULL: the decision stays in force once the admin is gone.
    reviewer_user_id = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at = Column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
    reviewed_at = Column(DateTime(timezone=True), nullable=True)


class AdultMarkReport(Base):
    """One member's report of a title, once per title. It leaves with their account; the
    title and what was decided about it stay."""

    __tablename__ = "adult_mark_reports"
    __table_args__ = (
        UniqueConstraint("mark_id", "user_id", name="uq_adult_mark_reports_member"),
    )

    id = Column(Integer, primary_key=True)
    mark_id = Column(
        Integer, ForeignKey("adult_marks.id", ondelete="CASCADE"), nullable=False
    )
    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_at = Column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )


class AdultSignal(Base):
    """What TMDB said of a title some list holds, or held: the lists hide the adult ones without
    asking it each time (``adult_in_lists``). One row per title, about nobody.
    """

    __tablename__ = "adult_signals"
    __table_args__ = (
        UniqueConstraint("tmdb_id", "media_type", name="uq_adult_signals_media"),
    )

    id = Column(Integer, primary_key=True)
    tmdb_id = Column(Integer, nullable=False)
    media_type = Column(String(20), nullable=False)
    is_adult = Column(Boolean, nullable=False)
    # No genre at all: hides the title too, while the administrator keeps that rule on.
    genreless = Column(Boolean, nullable=False)
    asked_at = Column(DateTime(timezone=True), nullable=False)
    # Its words were judged in this language: another one of the portal asks about it again.
    asked_in = Column(String(20), nullable=False)
