from datetime import UTC, datetime

from sqlalchemy import JSON, Boolean, Column, DateTime, Integer, SmallInteger, String

from models.base import Base


class RemovedTitle(Base):
    """What the index knew of a title somebody watched, kept once it left the library.

    Apart from ``emby_tmdb_index`` on purpose: whoever asks the index whether a title is
    available must go on not finding it. Same names as there, for the same things.
    """
    __tablename__ = "removed_titles"

    id                = Column(Integer, primary_key=True)
    emby_item_id      = Column(String(64), nullable=False, unique=True, index=True)
    tmdb_id           = Column(Integer, nullable=False)
    media_type        = Column(String(20), nullable=False)
    title             = Column(String(500), nullable=True)
    production_year   = Column(SmallInteger, nullable=True)
    original_language = Column(String(2), nullable=True)
    collection_id     = Column(Integer, nullable=True)
    genre_ids         = Column(JSON(none_as_null=True), nullable=True)
    christmas         = Column(Boolean, nullable=True)
    runtime_minutes   = Column(Integer, nullable=True)
    enriched_at       = Column(DateTime(timezone=True), nullable=True)
    date_created      = Column(DateTime(timezone=True), nullable=True)
    removed_at        = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC))
