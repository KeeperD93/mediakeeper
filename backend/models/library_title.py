from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Integer,
    String,
    UniqueConstraint,
)

from models.base import Base


class LibraryTitle(Base):
    """A film or an episode a library holds, or held less than seven days ago.

    Only what the media server and the title index say of it. Whether two of them are one work
    is for whoever judges to tell.
    """
    __tablename__ = "library_titles"
    __table_args__ = (UniqueConstraint("library_id", "item_id", name="uq_library_titles_library_item"),)

    id                  = Column(Integer, primary_key=True)
    library_id          = Column(String(100), nullable=False)
    # Empty once the media server, installed again, has given that id to another title.
    item_id             = Column(String(100), nullable=True)
    item_type           = Column(String(20), nullable=False)
    name                = Column(String(500), nullable=False)

    # The series of an episode: its id, and its name as ``title_evidence.plain`` reads it.
    series_id           = Column(String(100), nullable=True, index=True)
    series_key          = Column(String(500), nullable=True, index=True)
    season_number       = Column(Integer, nullable=True)
    episode_number      = Column(Integer, nullable=True)
    # A file can hold several episodes in a row: the last of them.
    last_episode_number = Column(Integer, nullable=True)

    runtime_ticks       = Column(BigInteger, nullable=True)
    # Whether one of its files is in 4K, as the plays tell it. Empty until the title is read once more, or
    # when the media server does not tell the tracks of its files.
    is_4k               = Column(Boolean, nullable=True)
    # Of the film, or of the series. Kept from the title index, which forgets a title within hours.
    # A series keeps it under a new name as well: renamed, or taken for another until then, only
    # the index can tell, hours later.
    tmdb_id             = Column(Integer, nullable=True, index=True)

    # When it came out, for an episode only.
    released_at         = Column(DateTime(timezone=True), nullable=True)
    # When it was first seen here: nothing tells since when a library holds what its first reading
    # finds. A file replaced keeps the day of an episode, not of a film: a better copy is another
    # file to find subtitles for. A film renamed or under another id keeps its own.
    arrived_at          = Column(DateTime(timezone=True), nullable=False)
    # Complete readings of the library in a row that did not show it: 0 while it is there.
    missed_readings     = Column(Integer, nullable=False, default=0)
