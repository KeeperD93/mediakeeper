from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)

from models.base import Base, OutsideNumber, OutsideText


class LibraryCache(Base):
    """
    Cache of Emby libraries — refreshed periodically (every hour).
    Avoids re-scanning Emby on every visit to the stats page.
    """
    __tablename__ = "library_cache"

    id            = Column(Integer, primary_key=True)
    lib_id        = Column(String(100), unique=True, nullable=False, index=True)
    name          = Column(String(300), nullable=False)
    collection_type = Column(String(50), nullable=True)
    total_items   = Column(Integer, default=0)
    count_movies  = Column(Integer, default=0)
    count_series  = Column(Integer, default=0)
    count_seasons = Column(Integer, default=0)
    count_episodes= Column(Integer, default=0)
    size_bytes    = Column(BigInteger, default=0)
    runtime_ticks = Column(BigInteger, default=0)
    # When a figure last came. Empty until then: the zeros above say nothing.
    updated_at    = Column(DateTime(timezone=True), nullable=True)
    # When all its titles were last read, and how many times they were, two readings too close
    # counting as one: it is judged from ``SETTLED_READINGS`` on. An empty count is a library already
    # known when its titles began to be listed: its first reading says what to make of it.
    listed_at     = Column(DateTime(timezone=True), nullable=True)
    complete_readings = Column(Integer, nullable=True, default=0)
    # How many of these readings in a row brought no title: 0 while the library grows. The day a
    # title came does not say so, an episode known in another library keeps its own.
    quiet_readings = Column(Integer, nullable=False, default=0, server_default="0")


class PlaybackSession(Base):
    """
    Emby playback history — collected periodically.
    Each row = one playback session (start -> stop).
    """
    __tablename__ = "playback_sessions"

    id            = Column(Integer, primary_key=True)
    session_key   = Column(String(200), unique=True, nullable=False, index=True)  # unique key per session

    user_id       = Column(String(100), nullable=False)
    user_name     = Column(OutsideText(200), nullable=False)
    item_id       = Column(String(100), nullable=False, index=True)
    item_name     = Column(OutsideText(500), nullable=False)
    item_type     = Column(OutsideText(50), nullable=False)  # Movie, Episode, Audio...
    series_name   = Column(OutsideText(500), nullable=True)
    # The series by its id, beside its name: a rename moves the name, and two series
    # can share one. Empty on anything but an episode, and on the plays recorded
    # before it was kept until the periodic library pass finds it. A series found
    # again by its name has one of ours, that the media server does not know: see
    # ``services.portal.named_ids``.
    series_id     = Column(String(100), nullable=True)
    season_number = Column(OutsideNumber, nullable=True)
    episode_number= Column(OutsideNumber, nullable=True)
    # The played file, without its folders: what a folder rename never changes,
    # so the history of a title the server recreated can be paired back onto it.
    # Empty on the plays recorded before it was kept.
    file_name     = Column(OutsideText(500), nullable=True)

    library_name  = Column(OutsideText(200), nullable=True)
    # The library's own id, kept beside its name: renaming a library in the media
    # server rewrites the name in place, and the plays recorded before the rename
    # would otherwise stop belonging to it. Empty on the plays recorded before it
    # was kept, and on a title the collector could not match to a library.
    library_id    = Column(String(100), nullable=True)
    client_name   = Column(OutsideText(200), nullable=True)
    device_name   = Column(OutsideText(200), nullable=True)
    ip_address    = Column(OutsideText(100), nullable=True)
    play_method   = Column(OutsideText(50), nullable=True)  # DirectPlay, Transcode, DirectStream

    # Container / video / audio streams
    container     = Column(OutsideText(50), nullable=True)
    video_codec   = Column(OutsideText(50), nullable=True)
    audio_codec   = Column(OutsideText(50), nullable=True)
    resolution    = Column(String(20), nullable=True)  # ex: 1080p, 4K
    bitrate       = Column(OutsideNumber, nullable=True)      # bits per second
    audio_language    = Column(OutsideText(50), nullable=True)   # ex: fre, eng, jpn
    subtitle_language = Column(OutsideText(50), nullable=True)   # ex: fre, eng
    # Only on a play without a file name: it bears the language of the first track of its file,
    # and this says whether it had no other. Empty until the media server is asked.
    language_certain  = Column(Boolean, nullable=True)
    genres            = Column(OutsideText(500), nullable=True)  # ex: "Action,Comedy,Drama"

    # Duration
    duration_ticks  = Column(BigInteger, nullable=True)
    position_ticks  = Column(BigInteger, nullable=True)
    # How long the title lasts, on a play imported without it. Apart from
    # ``duration_ticks``: its 0 is how every screen tells an imported play.
    runtime_ticks   = Column(BigInteger, nullable=True)

    started_at    = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    last_seen_at  = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    ended_at      = Column(DateTime(timezone=True), nullable=True)
    is_active     = Column(Boolean, default=True)

    # A new row is opened each time an Emby playback restarts after a stop;
    # this groups the rows of one Emby session (``session_key`` stays unique).
    emby_session_key = Column(String(200), nullable=True, index=True)

    # Continuous measurement, in seconds (services.stats_collector._measure).
    # ``watched_seconds`` is this title's real playback; ``exclusive_seconds``
    # is what counts for the user (video only, concurrent devices once).
    watched_seconds   = Column(Integer, nullable=False, default=0, server_default="0")
    exclusive_seconds = Column(Integer, nullable=False, default=0, server_default="0")
    watched_by_hour   = Column(JSON, nullable=True)  # {"YYYY-MM-DDTHH": seconds}, UTC hours
    last_tick_at      = Column(DateTime(timezone=True), nullable=True)
    last_tick_position_ticks = Column(BigInteger, nullable=True)
    # False for rows rebuilt from the pre-measurement history (estimates).
    measured          = Column(Boolean, nullable=False, default=False, server_default="false")
    completed_at      = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_playback_started", "started_at"),
        Index("ix_playback_user_started", "user_id", "started_at"),
        Index("ix_playback_item_started", "item_type", "started_at"),
        Index("ix_playback_library", "library_name", "started_at"),
        # Asked for every five seconds, among years of plays: written as the query says it, or it is not used.
        Index("ix_playback_sessions_live", "id", postgresql_where=text("is_active IS true"), sqlite_where=text("is_active IS true")),
    )


class PlaybackPauseEvent(Base):
    """One pause/resume cycle observed by the collector.

    A row is created when a session transitions ``playing -> paused`` and
    closed when it transitions back to ``playing`` (the resume tick fills
    ``resumed_at`` and ``duration_seconds``). Open rows (``resumed_at``
    NULL) represent pauses that have not resumed yet — sessions that
    disappear without an explicit resume stay open and never count toward
    the bathroom-break trophy.
    """
    __tablename__ = "playback_pause_events"

    id                = Column(Integer, primary_key=True)
    session_key       = Column(String(200), nullable=False)
    emby_session_id   = Column(String(200), nullable=True)
    user_id           = Column(String(100), nullable=False)
    user_name         = Column(OutsideText(200), nullable=False)
    item_id           = Column(String(100), nullable=False, index=True)
    item_name         = Column(OutsideText(500), nullable=False)
    item_type         = Column(OutsideText(50), nullable=False)

    pause_started_at  = Column(DateTime(timezone=True), nullable=False)
    resumed_at        = Column(DateTime(timezone=True), nullable=True)
    duration_seconds  = Column(Integer, nullable=True)

    created_at        = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        UniqueConstraint("session_key", "pause_started_at", name="uq_pause_session_started"),
        Index("ix_pause_user_started", "user_id", "pause_started_at"),
    )


class PlaybackCompletion(Base):
    """A title counted as watched: its end was reached and enough of its
    runtime was really watched, possibly over several sittings.

    ``source`` is ``live`` when the collector measured it and ``history``
    when it was rebuilt from the estimated pre-measurement sessions.
    """
    __tablename__ = "playback_completions"

    id              = Column(Integer, primary_key=True)
    session_id      = Column(
        Integer, ForeignKey("playback_sessions.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    user_id         = Column(String(100), nullable=False)
    user_name       = Column(OutsideText(200), nullable=False)
    item_id         = Column(String(100), nullable=False)
    item_type       = Column(OutsideText(50), nullable=False)
    item_name       = Column(OutsideText(500), nullable=False)
    series_name     = Column(OutsideText(500), nullable=True)
    # The series by its id, as on the session this completion comes from.
    series_id       = Column(String(100), nullable=True)
    season_number   = Column(OutsideNumber, nullable=True)
    episode_number  = Column(OutsideNumber, nullable=True)
    library_name    = Column(OutsideText(200), nullable=True)
    # The library's own id, as on the session this completion comes from.
    library_id      = Column(String(100), nullable=True)
    runtime_seconds = Column(Integer, nullable=False)
    watched_seconds = Column(Integer, nullable=False)
    # The share of ``watched_seconds`` the user watched alone (no other title
    # playing at the same time), fixed when the title counts as watched.
    exclusive_seconds = Column(Integer, nullable=False, default=0, server_default="0")
    completed_at    = Column(DateTime(timezone=True), nullable=False)
    source          = Column(String(16), nullable=False, default="live", server_default="live")

    __table_args__ = (
        Index("ix_completion_user_item", "user_id", "item_id", "completed_at"),
        Index("ix_completion_completed", "completed_at"),
    )
