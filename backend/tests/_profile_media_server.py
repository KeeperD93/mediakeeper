"""What Alice played, and the media server that knows her: for the tests of Mon profil. Fictional data only."""
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest

from models.playback_stats import PlaybackSession
from tests._answering_services import Services, shelf
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token

NOON = datetime(2026, 5, 1, 12, tzinfo=UTC)
HOUR = 36 * 10**9  # in ticks
PROFILE = "/api/portal/catalog/profile-full"
ALICE = "u1"
HER_ITEMS = f"/Users/{ALICE}/Items"
UNNAMED = ""  # The user of a play that nothing ties to an account of the media server.


def film(number: int, *, times: int = 0, **more) -> dict:
    """``times``: how many Alice saw it, as the media server counts."""
    return {
        "Id": f"f{number}", "Type": "Movie", "Name": f"Test Movie {number}", "ProviderIds": {"Tmdb": str(number)},
        "ImageTags": {"Primary": "x"}, "RunTimeTicks": HOUR, "UserData": {"PlayCount": times, "Played": times > 0}, **more,
    }


def series(number: int, **more) -> dict:
    return film(number) | {"Id": f"s{number}", "Type": "Series", "Name": f"Test Show {number}", **more}


def episode(show: int, number: int, season: int | None = 1, *, times: int = 0, **more) -> dict:
    return film(number, times=times) | {
        "Id": f"s{show}-{season}-{number}", "Type": "Episode", "Name": f"Story {number}", "LocationType": "FileSystem",
        "ParentIndexNumber": season, "IndexNumber": number, **more,
    }


def _to_anybody(items: Iterable[dict]) -> list[dict]:
    """What Alice saw is told when asked about her alone."""
    return [{key: value for key, value in item.items() if key != "UserData"} for item in items]


def holds(services: Services, *items: dict, episodes: Iterable[dict] = ()) -> None:
    """The media server has ``items``, and ``episodes`` in their series."""
    services.gives |= {"/System/Info": {"Id": "server"}, "/Items": shelf(_to_anybody(items)), HER_ITEMS: shelf(list(items))}
    for show in (item["Id"] for item in items if item["Type"] == "Series"):
        services.gives[f"/Shows/{show}/Episodes"] = _of_a_series([one for one in episodes if one["Id"].startswith(f"{show}-")])


def _of_a_series(episodes: list[dict]):
    def give(request: httpx.Request) -> Any:
        return {"Items": episodes if request.url.params.get("UserId") == ALICE else _to_anybody(episodes)}
    return give


def play(item: dict, *, watched: float = 1.0, ago: int = 0, user_id: str = ALICE, **more) -> PlaybackSession:
    """Alice played ``item``, ``ago`` hours before the others, up to ``watched`` of it."""
    at = NOON - timedelta(hours=ago)
    show = item["Id"].split("-")[0] if item["Type"] == "Episode" else None
    return PlaybackSession(**{
        "session_key": f"{item['Id']}-{ago}-{user_id}", "user_id": user_id, "user_name": "alice", "item_id": item["Id"],
        "item_name": item["Name"], "item_type": item["Type"], "series_name": show and f"Test Show {show[1:]}",
        "started_at": at, "last_seen_at": at, "ended_at": at, "is_active": False,
        "duration_ticks": HOUR, "position_ticks": int(HOUR * watched), **more,
    })


@pytest.fixture
async def alice(services, client, db_session):
    """Signed in to the portal."""
    await make_portal_user(db_session, username="alice", emby_user_id=ALICE)
    client.cookies.set(PORTAL_COOKIE, portal_token("alice"))
    return client


async def remember(db, *plays: PlaybackSession) -> None:
    db.add_all(plays)
    await db.commit()


async def open_page(visitor, address: str = PROFILE, **asked) -> dict:
    answer = await visitor.get(address, params=asked)
    assert answer.status_code == 200, answer.text
    return answer.json()
