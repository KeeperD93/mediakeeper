"""What members did beside watching, drawn from a seed: requests, messages, evenings, lists…

And the champion, a history long enough to reach the last tier of nearly every family.
"""
import random
from datetime import UTC, datetime, timedelta

from sqlalchemy import update

from constants.requests import (
    REQUEST_APPROVED,
    REQUEST_AVAILABLE,
    REQUEST_PENDING,
    REQUEST_REJECTED,
)
from models.playback_stats import PlaybackPauseEvent, PlaybackSession
from models.portal.chat import ChatMessage, ChatRoom
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.event import EventStatus, MKEvent, MKEventInvitation
from models.portal.profile import UserProfile
from models.portal.request import MediaRequest
from models.portal.social import (
    PRIVACY_COLLABORATIVE,
    PRIVACY_PRIVATE,
    PRIVACY_PUBLIC_READONLY,
    UserList,
    UserListItem,
)
from models.portal.ticket import Ticket
from models.portal.xp_ledger import XpLedger
from services.portal.xp import level_from_xp
from services.watch_hours import spread_over_hours
from tests._trophy_history_helpers import (
    FIRST_DAY,
    TICKS,
    insert_rows,
    put_on_shelf,
)

_STATUSES = (REQUEST_PENDING, REQUEST_APPROVED, REQUEST_AVAILABLE, REQUEST_REJECTED)
_PRIVACIES = (PRIVACY_PRIVATE, PRIVACY_PUBLIC_READONLY, PRIVACY_COLLABORATIVE)
_EVENINGS = (EventStatus.SCHEDULED.value, EventStatus.CANCELLED.value)
# From nothing to just under the level of a Veteran tier: the XP of one more trophy crosses it.
_STARTING_XP = (0, 0, 1_400, 11_800, 32_300, 62_900, 127_300)


async def make_accounts(db, seed: int, ids: dict[str, int], *, most: int = 12) -> None:
    """Up to ``most`` of everything for each member, and a year of activity points."""
    rng = random.Random(seed)  # noqa: S311 -- a repeatable draw, nothing secret
    user_ids = list(ids.values())
    db.add(ChatRoom(id=1, type="general", name="Test room"))
    await db.flush()
    for user_id in user_ids:
        await _one_account(db, rng, user_id, [other for other in user_ids if other != user_id], most)
    await insert_rows(db, XpLedger, [
        {
            "user_id": user_id, "action": rng.choice(("watch_movie", "daily_login", "surprise_used")),
            "reference": f"test-{n}", "xp": rng.choice((5, 10, 40)),
            "created_at": FIRST_DAY + timedelta(days=rng.randrange(400), hours=rng.randrange(24)),
        }
        for n in range(most * 10) for user_id in user_ids if rng.random() < 0.7
    ])
    await db.commit()


async def _one_account(db, rng: random.Random, user_id: int, others: list[int], most: int) -> None:
    def moments() -> list[datetime]:
        return [FIRST_DAY + timedelta(days=rng.randrange(400)) for _ in range(rng.randint(0, most))]

    await insert_rows(db, MediaRequest, [
        {"user_id": user_id, "tmdb_id": n, "media_type": "movie", "title": "Test Movie",
         "status": rng.choice(_STATUSES), "created_at": at}
        for n, at in enumerate(moments())
    ])
    await insert_rows(db, ChatMessage, [
        {"room_id": 1, "user_id": user_id, "content": "Hello", "created_at": at}
        for _ in range(6) for at in moments()
    ])
    await insert_rows(db, Ticket, [
        {"user_id": user_id, "media_title": "Test Movie", "media_type": "movie", "issue_type": "video",
         "description": "Test", "created_at": at}
        for at in moments()
    ])
    for at in moments():
        event = MKEvent(
            creator_user_id=user_id, title="Test evening", tmdb_ids=[1], scheduled_at=at, status=rng.choice(_EVENINGS),
        )
        db.add(event)
        await db.flush()
        for guest in rng.sample([user_id, *others], 2):
            db.add(MKEventInvitation(event_id=event.id, user_id=guest, seat_index=rng.choice((None, 1))))
            await db.flush()
    for at in moments():
        kept = UserList(user_id=user_id, name="Test List", privacy=rng.choice(_PRIVACIES),
                        is_deleted=rng.random() < 0.2, created_at=at)
        db.add(kept)
        await db.flush()
        await insert_rows(db, UserListItem, [
            {"list_id": kept.id, "tmdb_id": n, "media_type": "movie", "added_at": at + timedelta(hours=n)}
            for n in range(rng.randint(0, most * 2))
        ])
    xp = rng.choice(_STARTING_XP)
    await db.execute(update(UserProfile).where(UserProfile.user_id == user_id).values(
        xp=xp, level=level_from_xp(xp),
        # Years are counted up to today: half a year off keeps the number the same for months.
        created_at=datetime.now(UTC) - timedelta(days=365 * rng.randint(0, 11) + 30),
        avatar_custom_path=rng.choice((None, "test.png")),
        selected_title=rng.choice((None, "portal.titles.insomniac")),
    ))


async def make_champion(db, user_id: int, rival_id: int, name: str = "alice") -> None:
    """Four hundred days in a row, ten plays each, wide enough for the last tiers."""
    genres = [f"Test Genre {n}" for n in range(20)] + ["Horror", "Romance", "Family", "Adventure"]
    plays, titles = [], []
    for day in range(400):
        for slot in range(10):
            n = day * 10 + slot
            is_movie = slot < 5
            # Fifty series of three seasons, first episodes in order, then many more series.
            show, season, number = divmod(day, 150)[1] // 3, day % 3 + 1, slot - 4
            if day >= 150:
                show = 50 + day
            at = FIRST_DAY + timedelta(days=day, hours=(0, 1, 2, 3, 5, 12, 12, 13, 14, 20)[slot], minutes=5 * (slot == 6))
            # The films of the last hundred days are seventy-five, again and again.
            film = n % 1900 if day < 300 else day % 15 * 10 + slot
            item_id = f"champion-{film}" if is_movie else f"champion-{show}-{season}-{number}"
            plays.append({
                "session_key": f"champion-{n}", "user_id": f"emby-{name}", "user_name": name,
                "item_id": item_id,
                "item_name": "A Test Christmas" if is_movie else f"Test Episode {number}",
                "item_type": "Movie" if is_movie else "Episode",
                "genres": "Romance" if day == 44 else f"{genres[n % 24]},{genres[(n + 7) % 24]}",  # February 14
                "series_name": None if is_movie else f"Champion Show {show}",
                "season_number": None if is_movie else season, "episode_number": None if is_movie else number,
                "series_id": None if is_movie else f"champion-show-{show}",
                "started_at": at, "last_seen_at": at, "ended_at": at + timedelta(minutes=55), "is_active": False,
                "completed_at": at + timedelta(minutes=50),
                "measured": True, "watched_seconds": 10_800, "exclusive_seconds": 10_800,
                "watched_by_hour": spread_over_hours(at, 10_800),
                "duration_ticks": 5400 * TICKS, "position_ticks": 5400 * TICKS,
                "file_name": "Test Movie.mkv",
                "audio_language": f"t{n % 21}" if n % 21 else "fre", "subtitle_language": f"t{n % 9}", "resolution": "4K",
                "library_name": ("Films", "Test Shows", "Archives")[n % 3], "library_id": f"lib-{n % 3}",
            })
            if is_movie and n < 1900:
                titles.append({
                    "emby_item_id": item_id, "tmdb_id": 500_000 + n, "media_type": "movie", "title": plays[-1]["item_name"],
                    "production_year": 1950 + n % 70,
                    # Twenty languages kept for private use, and French two days out of three.
                    "original_language": "fr" if day % 80 >= 20 else f"q{chr(ord('a') + day % 20)}", "date_created": FIRST_DAY,
                    "collection_id": 500_000 + n // 50, "enriched_at": FIRST_DAY,
                })
    long_ones = {"champion-0": 30, "champion-20": 9}  # a day and more in one sitting, a night asleep
    for play in plays:
        if hours := long_ones.get(play["session_key"]):
            play.update(exclusive_seconds=hours * 3600, watched_seconds=hours * 3600, ended_at=play["started_at"] + timedelta(hours=hours))
    # Evenings spent zapping, more on every weekend, and ten episodes of one series in a day.
    for n in range(240):
        at = FIRST_DAY + timedelta(days=5 + 7 * (n // 60), hours=10, minutes=n % 60)
        plays.append({**plays[9], "session_key": f"champion-zap-{n}", "started_at": at, "ended_at": at,
                      "item_id": f"champion-zap-{n % 15}", "episode_number": 101 + n % 15,
                      "exclusive_seconds": 0, "watched_seconds": 0, "completed_at": None})
    for n in range(17 * 10):
        at = FIRST_DAY + timedelta(days=30 + n // 10, hours=16, minutes=n % 10)
        plays.append({**plays[9], "session_key": f"champion-binge-{n}", "started_at": at, "ended_at": at,
                      "item_id": f"champion-binge-{n}", "series_name": "Champion Long Show",
                      "series_id": "champion-long-show", "episode_number": 11 + n})
    for n in range(10):  # a last day of titles started and dropped
        at = FIRST_DAY + timedelta(days=402, hours=10, minutes=5 * n)
        plays.append({**plays[0], "session_key": f"champion-drop-{n}", "started_at": at, "ended_at": at,
                      "item_id": f"champion-drop-{n}", "exclusive_seconds": 60, "completed_at": None})
    # One of them shared with the rival, at the same time.
    plays.append({**plays[0], "session_key": "champion-rival", "user_id": "emby-bob", "user_name": "bob"})
    await insert_rows(db, PlaybackSession, plays)
    await insert_rows(db, EmbyTmdbIndex, titles)
    # Its fifty series of three seasons, and one more episode of each of the later ones.
    shows = [play for play in plays if (play["series_name"] or "").startswith("Champion Show") and play["completed_at"]]
    await put_on_shelf(db, shows + [
        {**play, "item_id": f"{play['series_id']}-more", "season_number": 4}
        for play in shows if int(play["series_name"].rsplit(" ", 1)[1]) >= 50
    ], "lib-1")
    await insert_rows(db, PlaybackPauseEvent, [
        {"session_key": f"champion-{n}", "user_id": f"emby-{name}", "user_name": name, "item_id": "champion-0",
         "item_name": "Test Movie", "item_type": "Movie", "pause_started_at": FIRST_DAY + timedelta(hours=n),
         "resumed_at": FIRST_DAY + timedelta(hours=n, minutes=3), "duration_seconds": 180}
        for n in range(6)
    ])
    await insert_rows(db, XpLedger, [
        {"user_id": who, "action": "watch_movie", "reference": f"champion-{month}", "xp": xp,
         "created_at": datetime(2024 + month // 12, month % 12 + 1, 15, tzinfo=UTC)}
        for month in range(13) for who, xp in ((user_id, 5000), (rival_id, 4000))
    ] + [
        {"user_id": user_id, "action": "surprise_used", "reference": f"champion-s{n}", "xp": 0, "created_at": FIRST_DAY}
        for n in range(30)
    ])
    await _champion_account(db, user_id, rival_id)
    await db.commit()


async def _champion_account(db, user_id: int, guest_id: int) -> None:
    await insert_rows(db, MediaRequest, [
        {"user_id": user_id, "tmdb_id": 10_000 + n, "media_type": "movie", "title": "Test Movie",
         "status": REQUEST_AVAILABLE, "created_at": FIRST_DAY + timedelta(days=n)}
        for n in range(500)
    ])
    await insert_rows(db, ChatMessage, [
        {"room_id": 1, "user_id": user_id, "content": "Hello", "created_at": FIRST_DAY + timedelta(hours=n)}
        for n in range(500)
    ])
    await insert_rows(db, Ticket, [
        {"user_id": user_id, "media_title": "Test Movie", "media_type": "movie", "issue_type": "video",
         "description": "Test", "created_at": FIRST_DAY + timedelta(days=n)}
        for n in range(15)
    ])
    await insert_rows(db, MKEvent, [
        {"id": 9_000 + n, "creator_user_id": user_id, "title": "Test evening", "tmdb_ids": [1],
         "scheduled_at": FIRST_DAY + timedelta(days=n), "status": EventStatus.SCHEDULED.value}
        for n in range(30)
    ])
    await insert_rows(db, MKEventInvitation, [
        {"event_id": 9_000 + n, "user_id": guest_id, "seat_index": 2} for n in range(30)
    ])
    await insert_rows(db, UserList, [
        {"id": 9_000 + n, "user_id": user_id, "name": "Test List", "privacy": PRIVACY_PUBLIC_READONLY,
         "is_deleted": False, "created_at": FIRST_DAY + timedelta(days=n)}
        for n in range(30)
    ])
    await insert_rows(db, UserListItem, [
        {"list_id": 9_000, "tmdb_id": n, "media_type": "movie", "added_at": FIRST_DAY + timedelta(hours=n)}
        for n in range(250)
    ])
    await db.execute(update(UserProfile).where(UserProfile.user_id == user_id).values(
        xp=127_300, level=level_from_xp(127_300), avatar_custom_path="test.png",
        selected_title="portal.titles.insomniac", created_at=datetime.now(UTC) - timedelta(days=365 * 10 + 30),
    ))
