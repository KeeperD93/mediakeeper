from datetime import UTC, datetime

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


class FinishedSeries(Base):
    """A series a member watched whole, or a season of it within a day, kept for their trophies: the
    libraries may let go of it. It counts as long as every play of ``plays`` does.
    """
    __tablename__ = "finished_series"
    __table_args__ = (
        UniqueConstraint("user_id", "series_key", "season_number", name="uq_finished_series_member"),
    )

    id            = Column(Integer, primary_key=True)
    user_id       = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    # ``tmdb:<id>``, or its name as ``title_evidence.plain`` reads it when it has none.
    series_key    = Column(String(500), nullable=False)
    # 0 for all of the series: nothing asks for the specials.
    season_number = Column(Integer, nullable=False)
    series_name   = Column(String(500), nullable=False)
    # ``PlaybackSession.session_key`` of the play that proves each episode.
    plays         = Column(JSON, nullable=False)
    kept_at       = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC))
