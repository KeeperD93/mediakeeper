"""XP Boost Event model — admin-defined date ranges with XP multipliers.

Used to run themed XP campaigns (Christmas double-XP, Halloween triple-XP, etc.).
Multiple events can be active at the same time; they multiply together.
"""
from sqlalchemy import JSON, Boolean, Column, DateTime, Float, Integer, String, func

from models.base import Base


class XpBoostEvent(Base):
    __tablename__ = "xp_boost_events"

    id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False)
    description = Column(String(500), nullable=True)
    multiplier = Column(Float, nullable=False, default=2.0)
    starts_at = Column(DateTime(timezone=True), nullable=False)
    ends_at = Column(DateTime(timezone=True), nullable=False)
    # Optional comma-separated action filter (e.g. "achievement_unlocked,watch_movie").
    # Empty / NULL means "applies to all actions".
    action_filter = Column(String(500), nullable=True)
    # Which titles the event covers, as ``{"libraries": ["<Emby library id>", ...]}``.
    # NULL / empty means "every title". A watched title is matched to a library
    # through the library name kept on it, so a title watched before a rename in
    # Emby stops matching. One map for every title criterion to come (genres,
    # release years, original language, all-or-any), so they ship without another
    # migration.
    title_criteria = Column(JSON, nullable=True)
    enabled = Column(Boolean, nullable=False, default=True)
    # When the bell told the members this boost had started; empty until then,
    # so the check that spots an open window announces it once (migration 084).
    announced_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
