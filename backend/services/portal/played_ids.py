"""The media server ids the plays are about, to look titles up in the index or among the removed ones."""
from sqlalchemy import ColumnElement, Subquery, select, union

from models.playback_stats import PlaybackSession


def played_ids(*criteria: ColumnElement[bool]) -> Subquery:
    """Every title played, and every series through its episodes, once each, as ``item_id``.

    To join, or to look up as a whole: two ``IN`` under an ``OR`` are asked again for every
    title once a long history no longer fits the working memory of PostgreSQL.
    """
    return union(
        select(PlaybackSession.item_id).where(*criteria),
        select(PlaybackSession.series_id).where(PlaybackSession.series_id.is_not(None), *criteria),
    ).subquery("played")
