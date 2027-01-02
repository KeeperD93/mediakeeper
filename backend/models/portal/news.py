from sqlalchemy import (
    Column, Integer, String, Text, Boolean, DateTime, ForeignKey,
    UniqueConstraint, true,
)
from datetime import datetime, timezone
from models.base import Base


class News(Base):
    __tablename__ = "news"

    id              = Column(Integer, primary_key=True, index=True)
    # ``author_id`` becomes nullable + ``ON DELETE SET NULL`` from
    # migration 041 onwards. News articles are admin-authored
    # announcements visible to every user — their value is fully
    # detached from the author identity, so a purge anonymises but
    # never erases the post.
    author_id       = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"),
                             nullable=True)
    title           = Column(String(300), nullable=False)
    content         = Column(Text, nullable=False)
    image_url       = Column(String(500), nullable=True)
    type            = Column(String(30), server_default="announcement",
                             nullable=False, index=True)
    pinned          = Column(Boolean, server_default="false", nullable=False)
    notify_discord  = Column(Boolean, server_default="false", nullable=False)
    # Cut, the reactions already there are kept, and shown to the administrators only.
    reactions_enabled = Column(Boolean, default=True, server_default=true(), nullable=False)
    # False for what was out before its views and openings were counted: none counted does not mean none.
    counted_from_start = Column(Boolean, default=True, server_default=true(), nullable=False)
    # Optional scheduling window. ``start_at`` NULL = live immediately,
    # ``end_at`` NULL = never expires. The user-facing list endpoint
    # filters rows that fall outside the window; admins see everything.
    start_at        = Column(DateTime(timezone=True), nullable=True)
    end_at          = Column(DateTime(timezone=True), nullable=True)
    # When the members were told it is out; empty until they are.
    announced_at    = Column(DateTime(timezone=True), nullable=True)
    created_at      = Column(DateTime(timezone=True),
                             default=lambda: datetime.now(timezone.utc))
    updated_at      = Column(DateTime(timezone=True),
                             default=lambda: datetime.now(timezone.utc),
                             onupdate=lambda: datetime.now(timezone.utc))


class NewsRead(Base):
    __tablename__ = "news_reads"
    __table_args__ = (
        UniqueConstraint("news_id", "user_id", name="uq_news_read"),
    )

    id        = Column(Integer, primary_key=True, index=True)
    news_id   = Column(Integer, ForeignKey("news.id", ondelete="CASCADE"),
                       nullable=False, index=True)
    user_id   = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"),
                       nullable=False)
    read_at   = Column(DateTime(timezone=True),
                       default=lambda: datetime.now(timezone.utc))
    dismissed = Column(Boolean, server_default="false", nullable=False)


class NewsActivity(Base):
    """What a member did with a news item, one row each: seen, opened, reacted to.

    Apart from ``NewsRead``, whose row takes the « New » mark off: a news seen and not read stays new.
    Only ``services.portal.news_audience`` reads the names, for the administrators."""

    __tablename__ = "news_activity"
    __table_args__ = (
        UniqueConstraint("news_id", "user_id", name="uq_news_activity_member"),
    )

    id              = Column(Integer, primary_key=True)
    news_id         = Column(Integer, ForeignKey("news.id", ondelete="CASCADE"), nullable=False)
    user_id         = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    seen_at         = Column(DateTime(timezone=True), nullable=False)
    opens           = Column(Integer, nullable=False, default=0)
    first_opened_at = Column(DateTime(timezone=True), nullable=True)
    last_opened_at  = Column(DateTime(timezone=True), nullable=True)
    # One of ``constants.news_activity.NEWS_REACTIONS``, empty once taken back.
    reaction        = Column(String(10), nullable=True)
    reacted_at      = Column(DateTime(timezone=True), nullable=True)
