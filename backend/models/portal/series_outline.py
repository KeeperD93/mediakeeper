from sqlalchemy import JSON, Column, DateTime, Integer

from models.base import Base


class SeriesOutline(Base):
    """What TMDB lists of a series somebody watched that no library holds any more, specials aside.

    Nothing of what anybody watched: a trophy compares it to the plays of each member.
    """
    __tablename__ = "series_outlines"

    tmdb_id  = Column(Integer, primary_key=True, autoincrement=False)
    # ``{"1": [1, 2, 3], "2": null}``: the numbers of its episodes by season, nothing for a season of which too
    # few were played here for anybody to have finished it, or that is not over. One that goes on also has a season
    # "0", of nothing: the whole of it is yet to come. Empty when nobody can have finished any.
    seasons  = Column(JSON(none_as_null=True), nullable=True)
    # The episodes the libraries held of it, by season as well: their titles leave a week after the series.
    held     = Column(JSON(none_as_null=True), nullable=True)
    # ``None`` until TMDB has answered.
    asked_at = Column(DateTime(timezone=True), nullable=True)
