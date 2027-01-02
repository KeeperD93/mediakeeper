"""The films and the series that arrive are told on Discord once each, whatever happens to Discord, to
MediaKeeper or to the clock meanwhile.

The queue, the settings and the delivery are the real ones; Emby, Discord and the time are not.
"""
import asyncio
import json
from collections import Counter
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.url_safety import UnsafeOutboundURL
from models.notification_log import NotificationLog
from services.discord import send
from services.notification_engine import _classify, added_media
from services.settings import (
    get_notification_channel,
    set_notification_channel,
    set_setting,
)

START = datetime(2027, 1, 1, 20, tzinfo=UTC)
MAIN, OTHER = "https://discord.com/api/webhooks/1/secret", "https://discord.com/api/webhooks/2/secret"
MINUTE, HOUR, DAY = 60, 3600, 86400


class Stopped(BaseException):
    """MediaKeeper is stopped there."""


class World:
    """Emby, Discord and the time. ``answer``: what a webhook answers, by its address."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db
        self.now = START
        self.shelf: list[dict] = []
        self.heard: Counter = Counter()
        self.tries = 0
        self.answer = lambda _webhook: 204

    async def latest(self, _db, limit: int) -> list[dict]:
        return sorted(self.shelf, key=lambda item: item["DateCreated"], reverse=True)[:limit]

    async def item_by_id(self, _db, item_id: str) -> dict | None:
        return next((item for item in self.shelf if item["Id"] == item_id), None)

    async def post(self, url: str, *, content, headers, timeout):
        self.tries += 1
        answer = self.answer(url)
        if isinstance(answer, BaseException):
            raise answer
        if answer == 204:
            self.heard[url.split("/")[-2], json.loads(content)["said"]] += 1
        return SimpleNamespace(status_code=answer, headers={"Retry-After": "0"})

    async def passes(self, seconds: int = MINUTE) -> None:
        """The task of every minute, for that long."""
        for _ in range(0, seconds, MINUTE):
            async with AsyncSession(self._db.bind, expire_on_commit=False) as db:
                await added_media._process_notifications(db)
            self.now += timedelta(seconds=MINUTE)

    async def listen(self, *urls: str) -> None:
        webhooks = [{"url": url, "name": url.split("/")[-2], "events": {"added": True}} for url in urls]
        await set_notification_channel(self._db, "discord", json.dumps({"enabled": True, "delay": 0, "webhooks": webhooks}))

    def arrive(self, *numbers: int, **fields) -> None:
        self.shelf += [{
            "Id": f"film-{n}", "Type": "Movie", "Name": f"Test Movie {n}", "Overview": "x", "ProductionYear": 2026,
            "DateCreated": (self.now + timedelta(milliseconds=n)).isoformat(), **fields,
        } for n in numbers]


async def _payload(item, *_args, **_kwargs) -> dict:
    return {"said": f"{item['Name']} {item['ChildCount']}" if item["Type"] in ("Grouped", "Season", "Series") else item["Name"]}


@pytest.fixture
async def world(db_session, monkeypatch):
    world = World(db_session)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return world.now

    for name, value in {
        "datetime": Clock, "get_latest_items": world.latest, "fetch_item_by_id": world.item_by_id,
        "build_discord_payload": _payload, "_get_emby_config": AsyncMock(return_value=("http://emby.test", "key")),
    }.items():
        monkeypatch.setattr(added_media, name, value)
    monkeypatch.setattr(added_media.asyncio, "sleep", AsyncMock())
    monkeypatch.setattr(_classify, "_get_emby_episodes", AsyncMock(return_value={}))
    monkeypatch.setattr(send, "get_external_client", lambda: SimpleNamespace(post=world.post))
    monkeypatch.setattr("core.webhooks.validate_outbound_url", AsyncMock())
    await world.listen(MAIN)
    await world.passes()  # the first one only notes the date
    return world


def _each_once(world, *numbers: int, webhook: str = "1") -> bool:
    heard = {said: times for (who, said), times in world.heard.items() if who == webhook}
    return heard == {f"Test Movie {n}": 1 for n in numbers}


async def _history(db) -> dict[str, list[str]]:
    rows: dict[str, list[str]] = {}
    for title, status in await db.execute(select(NotificationLog.title, NotificationLog.status).order_by(NotificationLog.id)):
        rows.setdefault(title, []).append(status)
    return rows


@pytest.mark.parametrize("outage", [
    httpx.ConnectTimeout("no"), UnsafeOutboundURL("dns_resolution_failed"), 503, 429,
], ids=["silent", "no network", "in error", "asks to wait"])
async def test_what_arrives_while_discord_is_away_is_told_when_it_is_back(db_session, world, outage):
    world.answer = lambda _webhook: outage
    world.arrive(*range(6))
    await world.passes(3 * HOUR)
    assert not world.heard
    assert world.tries <= 2 * 3 * 60  # one title a minute is enough to know, asked again once when told to wait

    world.answer = lambda _webhook: 204
    await world.passes(HOUR)
    assert _each_once(world, *range(6))
    # Late is not failed: the page showed a failure for each, then the same title as sent.
    assert await _history(db_session) == {f"Test Movie {n}": ["sent"] for n in range(6)}


async def test_more_than_discord_takes_at_once_goes_on_at_the_next_pass(db_session, world):
    taken = iter(range(30))
    world.answer = lambda _webhook: 204 if next(taken, None) is not None else 429
    world.arrive(*range(45))
    await world.passes()
    assert sum(world.heard.values()) == 30
    world.answer = lambda _webhook: 204
    await world.passes()
    assert _each_once(world, *range(45))


async def test_a_whole_library_read_again_is_not_told_title_by_title(db_session, world):
    world.arrive(*range(120))
    await world.passes(5 * MINUTE)
    assert _each_once(world, *range(70, 120))


def _three_seasons_arrive(world) -> None:
    episode = {"Type": "Episode", "SeriesId": "series", "SeriesName": "Test Series"}
    for season in (1, 2, 3):
        world.arrive(*range(season * 100, season * 100 + 40), **episode, ParentIndexNumber=season)


async def test_more_than_one_page_of_episodes_makes_one_message_for_each_season(db_session, world):
    _three_seasons_arrive(world)
    world.arrive(1)
    await world.passes(5 * MINUTE)
    assert world.heard == {("1", "Test Series 40"): 3, ("1", "Test Movie 1"): 1}


async def test_an_emby_too_busy_for_the_long_list_is_asked_again(db_session, world, monkeypatch):
    """It reads the new files at that moment: the date of the newest was kept, and the others never told."""
    short = world.latest

    async def busy(db, limit):
        return await short(db, limit) if limit <= 50 else []

    monkeypatch.setattr(added_media, "get_latest_items", busy)
    _three_seasons_arrive(world)
    await world.passes(5 * MINUTE)
    assert not world.heard
    monkeypatch.setattr(added_media, "get_latest_items", short)
    await world.passes(5 * MINUTE)
    assert world.heard == {("1", "Test Series 40"): 3}


async def test_switched_on_again_the_announcements_start_from_the_last_day(db_session, world):
    """Everything that had come meanwhile was told at once, three months of it."""
    world.answer = lambda _webhook: 503
    world.arrive(1)
    await world.passes()
    await world.listen()
    for day in range(1, 31):
        world.now = START + timedelta(days=day)
        world.arrive(day + 100)
        await world.passes()
    world.answer = lambda _webhook: 204
    world.now += timedelta(hours=1)
    await world.listen(MAIN)
    await world.passes(HOUR)
    assert _each_once(world, 130)
    assert await _history(db_session) == {"Test Movie 1": ["failed"], "Test Movie 130": ["sent"]}


async def test_nothing_is_asked_about_what_waits_for_the_end_of_the_night(db_session, world, monkeypatch):
    asked = AsyncMock(side_effect=world.item_by_id)
    monkeypatch.setattr(added_media, "fetch_item_by_id", asked)
    monkeypatch.setattr(added_media, "_is_dnd", AsyncMock(return_value=True))
    world.arrive(1, 2)
    await world.passes(HOUR)
    assert asked.await_count == 0
    monkeypatch.setattr(added_media, "_is_dnd", AsyncMock(return_value=False))
    await world.passes()
    assert _each_once(world, 1, 2)


@pytest.mark.parametrize("sent_before", [0, 1, 6])
async def test_a_stop_in_the_middle_neither_loses_nor_repeats(db_session, world, sent_before):
    world.arrive(*range(10))

    def stop_after(_webhook):
        return 204 if sum(world.heard.values()) < sent_before else Stopped()

    world.answer = stop_after
    with pytest.raises(Stopped):
        await world.passes()
    world.answer = lambda _webhook: 204
    await world.passes()
    assert _each_once(world, *range(10))


async def test_each_webhook_hears_of_a_title_once(db_session, world):
    """One of the two is away: the other is not told again at each try."""
    await world.listen(MAIN, OTHER)
    world.answer = lambda webhook: 204 if webhook == MAIN else httpx.ConnectTimeout("no")
    world.arrive(1, 2)
    await world.passes(HOUR)
    assert _each_once(world, 1, 2)
    assert _each_once(world, webhook="2")
    world.answer = lambda _webhook: 204
    await world.passes(HOUR)
    assert _each_once(world, 1, 2)
    assert _each_once(world, 1, 2, webhook="2")


async def test_a_webhook_that_was_deleted_is_not_asked_all_day(db_session, world):
    world.answer = lambda _webhook: 404
    world.arrive(1, 2)
    await world.passes(HOUR)
    assert world.tries == 2
    assert await _history(db_session) == {"Test Movie 1": ["failed"], "Test Movie 2": ["failed"]}


async def test_a_title_waits_a_day_and_no_more(db_session, world):
    world.answer = lambda _webhook: 503
    world.arrive(1)
    await world.passes()
    world.now += timedelta(seconds=DAY)
    world.arrive(2)
    await world.passes()
    world.answer = lambda _webhook: 204
    await world.passes()
    assert _each_once(world, 2)
    assert json.loads(await get_notification_channel(db_session, "queue")) == []
    assert await _history(db_session) == {"Test Movie 1": ["failed"], "Test Movie 2": ["sent"]}


async def test_the_episodes_of_a_season_wait_together(db_session, world):
    episode = {"Type": "Episode", "SeriesId": "series", "SeriesName": "Test Series", "ParentIndexNumber": 1}
    world.answer = lambda _webhook: 503
    world.arrive(1, 2, **episode)
    await world.passes(HOUR)
    world.arrive(3, **episode)
    world.answer = lambda _webhook: 204
    await world.passes(HOUR)
    assert world.heard == {("1", "Test Series 3"): 1}


async def test_a_file_dated_years_ahead_does_not_hush_what_arrives_after_it(db_session, world):
    world.arrive(1, DateCreated=(START + timedelta(days=5000)).isoformat())
    world.arrive(2)
    await world.passes()
    world.arrive(3)
    await world.passes()
    assert _each_once(world, 2, 3)


async def test_a_page_of_files_dated_years_ahead_hides_nothing(db_session, world):
    world.arrive(*range(100, 180), DateCreated=(START + timedelta(days=5000)).isoformat())
    world.arrive(1, 2)
    await world.passes()
    assert _each_once(world, 1, 2)


async def test_a_last_date_kept_from_a_clock_ahead_hushes_nothing(db_session, world):
    await set_setting(db_session, added_media.LAST_DATE_SETTING, (START + timedelta(days=5000)).isoformat())
    await world.passes()
    world.arrive(1)
    await world.passes()
    assert _each_once(world, 1)


async def test_what_was_queued_under_a_clock_ahead_does_not_wait_for_that_date(db_session, world):
    world.now += timedelta(days=30)
    world.answer = lambda _webhook: 503
    world.arrive(1)
    await world.passes()
    world.now -= timedelta(days=30)
    world.answer = lambda _webhook: 204
    await world.passes()
    assert _each_once(world, 1)


async def test_an_error_of_the_engine_is_one_of_the_task(monkeypatch):
    """Kept to the log, it left the task shown as successful."""
    monkeypatch.setattr(added_media, "_process_notifications", AsyncMock(side_effect=ValueError))
    with pytest.raises(ValueError):
        await asyncio.wait_for(added_media.check_and_send_notifications(), 10)
