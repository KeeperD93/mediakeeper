"""The bell notifications of a title landing in the library.

One home for the family. The sweep reads the Emby <-> TMDB index rather than
the media server, so it costs one query however often it runs, and it owes
nothing to the Discord announcement module — that one looks at new titles only
while a webhook is configured, and these notifications are the portal's own.
"""
import logging
from collections.abc import Sequence

from sqlalchemy import Row, and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import (
    LIBRARY_SEEN_INDEX_SETTING,
    NOTIF_FAVORITE_GENRE_ADDED,
    NOTIF_LIST_ITEM_AVAILABLE,
)
from constants.tmdb_media import TMDB_MEDIA_TV
from core.database import release_connection
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.profile import UserProfile
from models.portal.social import (
    PRIVACY_PRIVATE,
    UserList,
    UserListContributor,
    UserListItem,
)
from models.user import User
from services.portal import notifications as notifs
from services.portal.account_state import ACTIVE_ACCOUNT
from services.portal.adult_in_lists import (
    adult_titles,
    ask_about_listed,
    who_shows_adult,
)
from services.portal.adult_marks_cache import confirmed_marks
from services.portal.follows import (
    TitleKey,
    followers_to_tell,
    tell_arrived_films,
)
from services.portal.personal_genres import genre_ids_of
from services.portal.personal_utils import _coerce_int
from services.portal.requests_heard import told_by_their_request
from services.settings import get_setting, set_setting

logger = logging.getLogger("mediakeeper.portal.library_notifications")

# How many titles one pass looks at. A pass coming back to a library that
# filled up while the instance was down works through the backlog a batch at
# a time, so what it asks TMDB about genres stays bounded.
MAX_TITLES_PER_PASS = 50
# More titles waiting than this are no arrivals: a library read whole for the first time, or a new
# one. Told batch after batch, they would ring every five minutes for days.
MAX_TITLES_WAITING = 500


async def announce_library_arrivals(db: AsyncSession) -> int:
    """Tell the members about the titles that have just landed in the library.

    The mark is the index row of the last title looked at, so a title is
    picked up once and in the order it was indexed. Everything written here
    rides on one transaction with the mark: a pass that breaks halfway leaves
    neither the notifications nor the mark behind. TMDB is asked before any of
    it, for nobody to wait on a row held meanwhile.

    One arrival is told once, by whatever is closest to the member: their
    request, the film they wait for or the series they follow, then a list,
    then a genre.
    """
    mark = _coerce_int(await get_setting(db, LIBRARY_SEEN_INDEX_SETTING))
    if mark is None:
        await _mark_caught_up(db)
        return 0

    waiting = await db.scalar(select(func.count(EmbyTmdbIndex.id)).where(EmbyTmdbIndex.id > mark)) or 0
    if waiting > MAX_TITLES_WAITING:
        # But for the films somebody waits for: these are told below, whatever comes with them.
        logger.info("[LIBRARY] %d titles at once, taken as already told", waiting)
        mark = await _mark_caught_up(db) or mark

    rows = list((await db.execute(
        select(
            EmbyTmdbIndex.id, EmbyTmdbIndex.tmdb_id,
            EmbyTmdbIndex.media_type, EmbyTmdbIndex.title,
        )
        .where(EmbyTmdbIndex.id > mark)
        .order_by(EmbyTmdbIndex.id)
        .limit(MAX_TITLES_PER_PASS)
    )).all())
    if rows:
        await ask_about_listed(db, {(row.tmdb_id, row.media_type) for row in rows})
    marked = await confirmed_marks(db)
    fans = await _genre_fans(db) if rows else {}
    genres = await _genres_of(db, rows) if fans else {}

    # Every time: a title already in the index can turn out to be the film somebody waits for.
    told, heard = await tell_arrived_films(db, rows[-1].id if rows else mark, marked)
    if rows:
        series = [row.tmdb_id for row in rows if row.media_type == TMDB_MEDIA_TV]
        for user_id, titles in (await followers_to_tell(db, series)).items():
            heard.setdefault(user_id, set()).update(titles)
        landed = {(row.tmdb_id, row.media_type) for row in rows}
        for user_id, titles in (await told_by_their_request(db, landed)).items():
            heard.setdefault(user_id, set()).update(titles)
        told += await _tell_list_readers(db, rows, heard)
        told += await _tell_genre_fans(db, fans, genres, heard)
        await set_setting(db, LIBRARY_SEEN_INDEX_SETTING, str(rows[-1].id), commit=False)
    await db.commit()
    if told:
        logger.info("[LIBRARY] %d arrival(s) told over %d title(s)", told, len(rows))
    return told


async def _mark_caught_up(db: AsyncSession) -> int | None:
    """Take the library as already told, without a word to anybody, and return the last row of its index.

    An index with nothing in it yet is left alone: the first scan of a fresh
    install is what fills it, and a mark set before that would make a whole
    library read as news.
    """
    newest = await db.scalar(select(func.max(EmbyTmdbIndex.id)))
    if newest is not None:
        await set_setting(db, LIBRARY_SEEN_INDEX_SETTING, str(newest))
    return newest


def _title_payload(row: Row) -> dict:
    return {"tmdb_id": row.tmdb_id, "media_type": row.media_type, "title": row.title or ""}


async def _live_accounts(db: AsyncSession, user_ids: list[int]) -> list[int]:
    """Of these accounts, the ones still live, in the order they were given."""
    live = set((await db.execute(
        select(User.id).where(User.id.in_(user_ids), ACTIVE_ACCOUNT)
    )).scalars().all())
    return [user_id for user_id in user_ids if user_id in live]


async def _tell_list_readers(
    db: AsyncSession, rows: list[Row], heard: dict[int, set[TitleKey]],
) -> int:
    """Tell whoever put one of these titles in a list, or owns the list it sits in.

    Both are told: the owner keeps the list, and a contributor who added a
    title is the one waiting for it, as long as the list is still theirs to
    read. Several titles landing in the same pass
    are told in one line that says how many — a batch add must not fill a
    bell with one row per title. An adult title is only told to whoever sees it
    in the list.

    ``heard`` holds, per member, the titles something else tells them about,
    left out here. The ones really told are added to it, so the genre sweep
    does not count the same arrival twice. A member who turned this situation
    off was told nothing, and keeps their genre line intact.
    """
    titles = {(row.tmdb_id, row.media_type): row for row in rows}
    items = (await db.execute(
        select(
            UserListItem.tmdb_id,
            UserListItem.media_type,
            UserListItem.added_by_user_id,
            UserList.user_id,
            UserList.privacy,
            UserListContributor.muted,
            (await adult_titles(db, UserListItem)).label("adult"),
        )
        .join(UserList, UserList.id == UserListItem.list_id)
        .outerjoin(UserListContributor, and_(
            UserListContributor.list_id == UserList.id,
            UserListContributor.user_id == UserListItem.added_by_user_id,
        ))
        .where(
            UserListItem.tmdb_id.in_([row.tmdb_id for row in rows]),
            UserList.is_deleted.is_(False),
        )
    )).all()

    adult_lists = [item for item in items if item.adult]
    sees_adult = await who_shows_adult(
        db, {user_id for item in adult_lists for user_id in (item.user_id, item.added_by_user_id)},
    ) if adult_lists else set()
    waiting: dict[int, dict[TitleKey, Row]] = {}
    for item in items:
        key = (item.tmdb_id, item.media_type)
        row = titles.get(key)
        if row is None:
            continue
        readers = {item.user_id}
        if item.privacy != PRIVACY_PRIVATE and not item.muted:
            readers.add(item.added_by_user_id)
        for user_id in readers - {None}:
            if key not in heard.get(user_id, ()) and (not item.adult or user_id in sees_adult):
                waiting.setdefault(user_id, {})[key] = row
    if not waiting:
        return 0

    told = 0
    for user_id in await _live_accounts(db, list(waiting)):
        landed = waiting[user_id]
        payload = (
            {"count": len(landed)} if len(landed) > 1
            else _title_payload(next(iter(landed.values())))
        )
        if await notifs.create(db, user_id, NOTIF_LIST_ITEM_AVAILABLE, payload):
            told += 1
            heard.setdefault(user_id, set()).update(landed)
    return told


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


async def _genres_of(db: AsyncSession, rows: Sequence[Row]) -> dict[TitleKey, set[int]]:
    """What TMDB files each title under. One it says nothing about has no genre
    to match, so it falls out of every count on its own."""
    await release_connection(db)
    return {
        (row.tmdb_id, row.media_type): set(await genre_ids_of(db, row.tmdb_id, row.media_type))
        for row in rows
    }


async def _tell_genre_fans(
    db: AsyncSession, fans: dict[int, set[int]],
    genres: dict[TitleKey, set[int]], heard: dict[int, set[TitleKey]],
) -> int:
    """Tell whoever declared a genre these titles belong to, once for the pass.

    One line per member, saying how many: a library import adds hundreds of
    titles at once, and a member who likes Action would otherwise get a bell
    row for each. A title they already heard about is left out of their count,
    so one arrival is never said twice.
    """
    told = 0
    for user_id, wanted in fans.items():
        count = sum(
            bool(wanted & held) and key not in heard.get(user_id, ()) for key, held in genres.items()
        )
        if count and await notifs.create(db, user_id, NOTIF_FAVORITE_GENRE_ADDED, {"count": count}):
            told += 1
    return told
