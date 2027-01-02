from sqlalchemy import JSON, Boolean, Column, Integer, SmallInteger, String, DateTime
from datetime import datetime, timezone
from models.base import Base, OutsideText


class EmbyTmdbIndex(Base):
    __tablename__ = "emby_tmdb_index"

    id                 = Column(Integer, primary_key=True)
    emby_item_id       = Column(String(64), nullable=False, unique=True, index=True)
    tmdb_id            = Column(Integer, nullable=False, index=True)
    media_type         = Column(String(20), nullable=False)
    title              = Column(OutsideText(500), nullable=True)
    # Cached from Emby (already in /Items payload) — drives decades_watched
    # and secret_classic checks without a per-query TMDB roundtrip.
    production_year    = Column(SmallInteger, nullable=True)
    # ISO 639-1 from TMDB. Filled lazily by the sync; compared against the
    # PlaybackSession audio track (ISO 639-2) via iso_lang_map helpers.
    original_language  = Column(String(2), nullable=True)
    # The TMDB collection a film is part of, such as a trilogy; none for a series.
    collection_id      = Column(Integer, nullable=True)
    # The numbers TMDB gives its genres, the same in every language; none until it was asked for them.
    genre_ids          = Column(JSON(none_as_null=True), nullable=True)
    # Whether TMDB gives a film its Christmas keyword; none for a series.
    christmas          = Column(Boolean, nullable=True)
    # How long a film lasts, as TMDB says it: 0 when it does not, none for a series.
    runtime_minutes    = Column(Integer, nullable=True)
    # When TMDB answered about this title, whatever it had to say: a film of no
    # collection is not one still to ask about.
    enriched_at        = Column(DateTime(timezone=True), nullable=True)
    # Cached from Emby ``/Items?Fields=DateCreated`` — drives secret_pilot
    # (freshness window) and secret_late (>= 1 year).
    date_created       = Column(DateTime(timezone=True), nullable=True)
    updated_at         = Column(DateTime(timezone=True),
                                default=lambda: datetime.now(timezone.utc),
                                onupdate=lambda: datetime.now(timezone.utc))
