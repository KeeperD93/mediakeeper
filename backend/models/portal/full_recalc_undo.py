from sqlalchemy import JSON, Column, DateTime, ForeignKey, Integer

from models.base import Base


class FullRecalcUndo(Base):
    """What a member had before the last full recalculation of trophies and XP, and what it made of it: an admin
    can take it back for a while (``constants.full_recalc.UNDO_KEPT_FOR``). One line for each member it changed."""
    __tablename__ = "full_recalc_undo"

    user_id     = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, autoincrement=False)
    # The moment it was about, that names it in the journal, and when it was written.
    as_of       = Column(DateTime(timezone=True), nullable=False)
    written_at  = Column(DateTime(timezone=True), nullable=False)
    # The rows of the ledger that went and those that came: ``[id, action, reference, xp, created_at]``.
    xp_removed  = Column(JSON, nullable=False)
    xp_added    = Column(JSON, nullable=False)
    # Trophy -> ``[before, after]``, with nothing before when there was no line of it.
    trophies    = Column(JSON, nullable=False)
    # Column of the profile -> ``[before, after]``: the title, the frame and the badges worn.
    decorations = Column(JSON, nullable=False)
