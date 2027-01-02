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
from services.settings import get_notification_channel, set_notification_channel

START = datetime(2027, 1, 1, 20, tzinfo=UTC)
MAIN, OTHER = "https://discord.com/api/webhooks/1/secret", "https://discord.com/api/webhooks/2/secret"
MINUTE, HOUR, DAY = 60, 3600, 86400


class Stopped(BaseException):
    """MediaKeeper is stopped there."""


@pytest.fixture
async def world(db_session, monkeypatch):
    world = SimpleNamespace(now=START, shelf=[], heard=Counter(), tries=0, answer=lambda _webhook: 204, between=lambda: None)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return world.now

    async def latest(_db, limit):
        return sorted(world.shelf, key=lambda item: item["DateCreated"], reverse=True)[:limit]

    async def post(url, *, content, headers, timeout):
        world.tries += 1
        answer = world.answer(url)
        if isinstance(answer, BaseException):
            raise answer
        if answer == 204:
            world.heard[url.split("/")[-2], json.loads(content)["said"]] += 1
        return SimpleNamespace(status_code=answer, headers={"Retry-After": "0"})

    async def payload(item, *_args, **_kwargs):
        return {"said": f"{item['Name']} {item['ChildCount']}" if item["Type"] in ("Grouped", "Season", "Series") else item["Name"]}

    async def sleep(_seconds):
        world.between()

    async def item_by_id(_db, item_id):
        return next((item for item in world.shelf if item["Id"] == item_id), None)

    monkeypatch.setattr(added_media, "datetime", Clock)
    monkeypatch.setattr(added_media.asyncio, "sleep", sleep)
    monkeypatch.setattr(added_media, "_get_emby_config", AsyncMock(return_value=("http://emby.test", "key")))
    monkeypatch.setattr(added_media, "get_latest_items", latest)
    monkeypatch.setattr(added_media, "fetch_item_by_id", item_by_id)
    monkeypatch.setattr(added_media, "build_discord_payload", payload)
    monkeypatch.setattr(_classify, "_get_emby_episodes", AsyncMock(return_value={}))
    monkeypatch.setattr(send, "get_external_client", lambda: SimpleNamespace(post=post))
    monkeypatch.setattr("core.webhooks.validate_outbound_url", AsyncMock())

    async def passes(seconds: int = MINUTE) -> None:
        """The task of every minute, for that long."""
        for _ in range(0, seconds, MINUTE):
            async with AsyncSession(db_session.bind, expire_on_commit=False) as db:
                await added_media._process_notifications(db)
            world.now += timedelta(seconds=MINUTE)

    async def listen(*urls: str) -> None:
        webhooks = [{"url": url, "name": url.split("/")[-2], "events": {"added": True}} for url in urls]
        await set_notification_channel(db_session, "discord", json.dumps({"enabled": True, "delay": 0, "webhooks": webhooks}))

    def arrive(*numbers: int, **fields) -> None:
        world.shelf += [{
            "Id": f"film-{n}", "Type": "Movie", "Name": f"Test Movie {n}", "Overview": "x", "ProductionYear": 2026,
            "DateCreated": (world.now + timedelta(milliseconds=n)).isoformat(), **fields,
        } for n in numbers]

    world.passes, world.listen, world.arrive = passes, listen, arrive
    await listen(MAIN)
    await passes()  # the first one only notes the date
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
    assert await _history(db_session) == {f"Test Movie {n}": ["failed", "sent"] for n in range(6)}


async def test_more_than_discord_takes_at_once_goes_on_at_the_next_pass(db_session, world):
    taken = iter(range(30))
    world.answer = lambda _webhook: 204 if next(taken, None) is not None else 429
    world.arrive(*range(45))
    await world.passes()
    assert sum(world.heard.values()) == 30
    world.answer = lambda _webhook: 204
    await world.passes()
    assert _each_once(world, *range(45))


async def test_more_than_one_page_of_arrivals_is_told_whole(db_session, world):
    world.arrive(*range(120))
    await world.passes(5 * MINUTE)
    assert _each_once(world, *range(120))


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
