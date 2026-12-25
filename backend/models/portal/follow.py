from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    false,
)

from models.base import Base


class SeriesFollow(Base):
    """A member follows a series: they are told when episodes of it land in the library."""

    __tablename__ = "series_follows"
    # The constraint leads with the member: their own list needs no other index.
    __table_args__ = (UniqueConstraint("user_id", "tmdb_id", name="uq_series_follow"),)

    id          = Column(Integer, primary_key=True)
    user_id     = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    tmdb_id     = Column(Integer, nullable=False, index=True)
    # As TMDB gave them the day the series was followed, in the language of the member.
    title       = Column(String(500), nullable=False)
    poster_url  = Column(String(500), nullable=True)
    # Given as adult then: a member who hides these titles since neither sees nor hears of it.
    is_adult    = Column(Boolean, nullable=False, default=False, server_default=false())
    created_at  = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC))


class FollowedSeries(Base):
    """The episodes of a series its followers have nothing left to hear about.

    Kept by series and not by member, so that hundreds of followers cost one comparison. An
    episode stays in once it left the library: the same one coming back is no news.
    """

    __tablename__ = "followed_series"

    tmdb_id         = Column(Integer, primary_key=True, autoincrement=False)
    # ``{"season": [episode, …]}``. Empty column: the library holds the series, but its episodes
    # were not listed yet, and the first ones to be were there before anybody followed it.
    known_episodes  = Column(JSON(none_as_null=True), nullable=True)
