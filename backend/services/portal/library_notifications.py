"""The bell notifications of a title landing in the library.

One home for the family. The sweep reads the Emby <-> TMDB index rather than
the media server, so it costs one query however often it runs, and it owes
nothing to the Discord announcement module — that one looks at new titles only
while a webhook is configured, and these notifications are the portal's own.
"""
import logging

from sqlalchemy import Row, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import (
    LIBRARY_SEEN_INDEX_SETTING,
    NOTIF_FAVORITE_GENRE_ADDED,
    NOTIF_LIST_ITEM_AVAILABLE,
)
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.profile import UserProfile
from models.portal.social import UserList, UserListItem
from models.user import User
from services.portal import notifications as notifs
from services.portal.account_state import ACTIVE_ACCOUNT
from services.portal.personal_genres import genre_ids_of
from services.portal.personal_utils import _coerce_int
from services.settings import get_setting, set_setting

logger = logging.getLogger("mediakeeper.portal.library_notifications")

# How many titles one pass looks at. A pass coming back to a library that
# filled up while the instance was down works through the backlog a batch at
# a time, so what it asks TMDB about genres stays bounded.
MAX_TITLES_PER_PASS = 50
# More titles waiting than this are no arrivals: a library read whole for the first time, or a new
# one. Told batch after batch, they would ring every five minutes for days.
MAX_TITLES_WAITING = 500

# A title of the index, as the bell speaks of it.
TitleKey = tuple[int, str]


async def announce_library_arrivals(db: AsyncSession) -> int:
    """Tell the members about the titles that have just landed in the library.

    The mark is the index row of the last title looked at, so a title is
    picked up once and in the order it was indexed. Everything written here
    rides on one transaction with the mark: a pass that breaks halfway leaves
    neither the notifications nor the mark behind.
    """
    mark = _coerce_int(await get_setting(db, LIBRARY_SEEN_INDEX_SETTING))
    if mark is None:
        await _mark_caught_up(db)
        return 0

    waiting = await db.scalar(select(func.count(EmbyTmdbIndex.id)).where(EmbyTmdbIndex.id > mark)) or 0
    if waiting > MAX_TITLES_WAITING:
        logger.info("[LIBRARY] %d titles at once, taken as already told", waiting)
        await _mark_caught_up(db)
        return 0

    rows = list((await db.execute(
        select(
            EmbyTmdbIndex.id, EmbyTmdbIndex.tmdb_id,
            EmbyTmdbIndex.media_type, EmbyTmdbIndex.title,
        )
        .where(EmbyTmdbIndex.id > mark)
        .order_by(EmbyTmdbIndex.id)
        .limit(MAX_TITLES_PER_PASS)
    )).all())
    if not rows:
        return 0

    told, already = await _tell_list_readers(db, rows)
    told += await _tell_genre_fans(db, rows, already)
    await set_setting(db, LIBRARY_SEEN_INDEX_SETTING, str(rows[-1].id), commit=False)
    await db.commit()
    if told:
        logger.info("[LIBRARY] %d arrival(s) told over %d title(s)", told, len(rows))
    return told


async def _mark_caught_up(db: AsyncSession) -> None:
    """Take the library as already told, without a word to anybody.

    An index with nothing in it yet is left alone: the first scan of a fresh
    install is what fills it, and a mark set before that would make a whole
    library read as news.
    """
    newest = await db.scalar(select(func.max(EmbyTmdbIndex.id)))
    if newest is None:
        return
    await set_setting(db, LIBRARY_SEEN_INDEX_SETTING, str(newest))


def _title_payload(row: Row) -> dict:
    return {"tmdb_id": row.tmdb_id, "media_type": row.media_type, "title": row.title or ""}


async def _live_accounts(db: AsyncSession, user_ids: list[int]) -> list[int]:
    """Of these accounts, the ones still live, in the order they were given."""
    live = set((await db.execute(
        select(User.id).where(User.id.in_(user_ids), ACTIVE_ACCOUNT)
    )).scalars().all())
    return [user_id for user_id in user_ids if user_id in live]


async def _tell_list_readers(
    db: AsyncSession, rows: list[Row],
) -> tuple[int, dict[int, set[TitleKey]]]:
    """Tell whoever put one of these titles in a list, or owns the list it sits in.

    Both are told: the owner keeps the list, and a contributor who added a
    title is the one waiting for it. Several titles landing in the same pass
    are told in one line that says how many — a batch add must not fill a
    bell with one row per title.

    Also returns, per member, the titles they were really told about, so the
    genre sweep does not count the same arrival twice. A member who turned
    this situation off was told nothing, and keeps their genre line intact.
    """
    titles = {(row.tmdb_id, row.media_type): row for row in rows}
    items = (await db.execute(
        select(
            UserListItem.tmdb_id,
            UserListItem.media_type,
            UserListItem.added_by_user_id,
            UserList.user_id,
        )
        .join(UserList, UserList.id == UserListItem.list_id)
        .where(
            UserListItem.tmdb_id.in_([row.tmdb_id for row in rows]),
            UserList.is_deleted.is_(False),
        )
    )).all()

    waiting: dict[int, dict[TitleKey, Row]] = {}
    for item in items:
        key = (item.tmdb_id, item.media_type)
        row = titles.get(key)
        if row is None:
            continue
        for user_id in {item.user_id, item.added_by_user_id} - {None}:
            waiting.setdefault(user_id, {})[key] = row
    if not waiting:
        return 0, {}

    told = 0
    announced: dict[int, set[TitleKey]] = {}
    for user_id in await _live_accounts(db, list(waiting)):
        landed = waiting[user_id]
        payload = (
            {"count": len(landed)} if len(landed) > 1
            else _title_payload(next(iter(landed.values())))
        )
        if await notifs.create(db, user_id, NOTIF_LIST_ITEM_AVAILABLE, payload):
            told += 1
            announced[user_id] = set(landed)
    return told, announced


async def _genre_fans(db: AsyncSession) -> dict[int, set[int]]:
    """The live accounts that declared a favourite genre, and which ones."""
    rows = (await db.execute(
        select(UserProfile.user_id, UserProfile.favorite_genres)
        .join(User, User.id == UserProfile.user_id)
        .where(ACTIVE_ACCOUNT, UserProfile.favorite_genres.is_not(None))
        .order_by(UserProfile.user_id)
    )).all()
    fans: dict[int, set[int]] = {}
    for user_id, genres in rows:
        wanted = {gid for g in genres or () if (gid := _coerce_int(g)) is not None}
        if wanted:
            fans[user_id] = wanted
    return fans


async def _tell_genre_fans(
    db: AsyncSession, rows: list[Row], already: dict[int, set[TitleKey]],
) -> int:
    """Tell whoever declared a genre these titles belong to, once for the pass.

    One line per member, saying how many: a library import adds hundreds of
    titles at once, and a member who likes Action would otherwise get a bell
    row for each. A title their list already told them about is left out of
    their count, so one arrival is never said twice, and one TMDB says nothing
    about is left out of every count.
    """
    fans = await _genre_fans(db)
    if not fans:
        return 0

    counted: dict[int, int] = {}
    for row in rows:
        # A title TMDB says nothing about has no genre to match, so it falls
        # out of every count on its own.
        genres = set(await genre_ids_of(db, row.tmdb_id, row.media_type))
        key = (row.tmdb_id, row.media_type)
        for user_id, wanted in fans.items():
            if key in already.get(user_id, ()) or not wanted & genres:
                continue
            counted[user_id] = counted.get(user_id, 0) + 1

    told = 0
    for user_id, count in counted.items():
        if await notifs.create(db, user_id, NOTIF_FAVORITE_GENRE_ADDED, {"count": count}):
            told += 1
    return told
