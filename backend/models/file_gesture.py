"""What was done to the files of the media from the file manager: one row by gesture, and one by file."""
from sqlalchemy import JSON, Column, DateTime, ForeignKey, Index, Integer, String

from constants.file_gestures import Origin, Status
from models.base import Base


class FileGesture(Base):
    __tablename__ = "file_gestures"

    # Given by the page: the same one sent twice is one gesture.
    id = Column(String(36), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    origin = Column(String(16), nullable=False, default=Origin.PERSON)
    kind = Column(String(16), nullable=False)
    status = Column(String(16), nullable=False, default=Status.ASKED, index=True)
    asked_at = Column(DateTime(timezone=True), nullable=False, index=True)
    ended_at = Column(DateTime(timezone=True), nullable=True)
    # The gesture this one takes back.
    undoes = Column(String(36), ForeignKey("file_gestures.id", ondelete="SET NULL"), nullable=True)
    total = Column(Integer, nullable=False, default=0)
    done = Column(Integer, nullable=False, default=0)
    # The files it said would go, when it deletes: another number found, and nothing is deleted.
    expected_files = Column(Integer, nullable=True)


class FileGestureLine(Base):
    __tablename__ = "file_gesture_lines"
    __table_args__ = (Index("uq_file_gesture_lines_rank", "gesture_id", "rank", unique=True),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    gesture_id = Column(String(36), ForeignKey("file_gestures.id", ondelete="CASCADE"), nullable=False)
    rank = Column(Integer, nullable=False)
    # What was asked, then, once planned, each file of the line from where to where.
    line = Column(JSON, nullable=False)
    # ``None`` until it is over.
    result = Column(String(40), nullable=True)
    undone_at = Column(DateTime(timezone=True), nullable=True)
