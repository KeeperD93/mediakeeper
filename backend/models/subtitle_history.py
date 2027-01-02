from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, func
from models.base import Base, OutsideNumber, OutsideText


class SubtitleDownload(Base):
    """History des sous-titres telecharges."""
    __tablename__ = "subtitle_downloads"

    id              = Column(Integer, primary_key=True)
    emby_item_id    = Column(String(64),   nullable=False, index=True)
    media_name      = Column(OutsideText(500),  nullable=False)
    media_type      = Column(OutsideText(20),   nullable=True)   # Movie | Episode
    series_name     = Column(OutsideText(300),  nullable=True)
    season          = Column(OutsideNumber,      nullable=True)
    episode         = Column(OutsideNumber,      nullable=True)
    os_file_id      = Column(Integer,      nullable=False)
    os_subtitle_id  = Column(OutsideText(50),   nullable=True)
    file_name       = Column(OutsideText(500),  nullable=True)
    language        = Column(OutsideText(10),   nullable=False, index=True)
    destination     = Column(OutsideText(1000), nullable=False)
    file_size       = Column(Integer,      nullable=True)
    quality_score   = Column(Float,        nullable=True)
    hash_match      = Column(Boolean,      default=False)
    hearing_impaired = Column(Boolean,     default=False)
    foreign_parts_only = Column(Boolean,   default=False)
    from_trusted    = Column(Boolean,      default=False)
    ai_translated   = Column(Boolean,      default=False)
    source          = Column(String(50),   default="opensubtitles")
    downloaded_at   = Column(DateTime(timezone=True), server_default=func.now())
