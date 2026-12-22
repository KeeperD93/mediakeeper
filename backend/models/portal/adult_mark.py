from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, UniqueConstraint

from constants.adult_marks import MARK_PENDING
from models.base import Base


class AdultMark(Base):
    """A title reported as adult by hand: one row per title, whoever reports it.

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
    # SET NULL: the verdict stays in force once the reporter or the admin is gone.
    reporter_user_id = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    reviewer_user_id = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at = Column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
