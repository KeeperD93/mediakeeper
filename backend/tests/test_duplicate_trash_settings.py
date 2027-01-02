"""The settings of the trash of the Duplicates page, and what the page says keeps it from emptying."""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from _duplicates_bench import copy, delete, media_root
from _postgres_database import needs_postgres, somebody_waits
from _trash_bench import URL, days_pass, put, seen, trash
from sqlalchemy.ext.asyncio import AsyncSession

from models.scheduler_task import SchedulerTask
from services.duplicate_trash import (
    TrashSettings,
    _settings,
    get_trash_settings,
    save_trash_settings,
)
from services.settings import set_setting

TEST_MOVIE = "Test Movie.mkv"


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    return media_root(monkeypatch, tmp_path).resolve()


async def _settings_of(client) -> dict:
    return (await client.get(f"{URL}/settings")).json()


async def _set(client, on: bool, days: int, replaces: dict | None = None):
    former = replaces or await _settings_of(client)
    return await client.put(f"{URL}/settings", json={"on": on, "days": days, "replaces": former})


async def test_a_trash_turned_off_meanwhile_deletes_nothing_on_its_word(authed_client, media):
    """Alice reads "in the trash for 30 days", Bob turns the trash off, Alice confirms."""
    film, other = copy(media, "A"), copy(media, "B")
    assert (await _set(authed_client, on=False, days=30)).status_code == 200

    assert await delete(authed_client, film, other, for_good=False) == {"error": "trash_off"}
    assert film.exists()

    assert await delete(authed_client, film, other, for_good=True) == {"success": True}
    assert seen(media) == {f"B/{TEST_MOVIE}": "B"}


async def test_the_settings_of_another_administrator_are_not_written_over(authed_client, media):
    assert (await _set(authed_client, on=True, days=90)).json() == {"on": True, "days": 90}

    stale = await _set(authed_client, on=False, days=5, replaces={"on": True, "days": 30})

    assert (stale.status_code, stale.json()["detail"]) == (409, "trash_settings_changed")
    assert await _settings_of(authed_client) == {"on": True, "days": 90}


async def test_turning_the_trash_off_shortens_no_delay(authed_client, media):
    """Installed again, MediaKeeper shows its thirty days, while each file keeps the year it was promised."""
    put(copy(media, "A"), copy(media, "Kept"))
    days_pass(media, 101, limit=365)

    assert (await _set(authed_client, on=False, days=30)).json() == {"on": False, "days": 30}
    assert [entry["left"] for entry in (await trash(authed_client))["items"]] == [265]

    assert (await _set(authed_client, on=False, days=120)).status_code == 200
    assert [entry["left"] for entry in (await trash(authed_client))["items"]] == [20]


@needs_postgres
async def test_of_two_administrators_at_the_same_instant_the_second_is_told(db_session, monkeypatch):
    """The first time too, when nothing is saved yet that could be held."""
    write, second = _settings.set_settings_map, None
    shown, mine, theirs = TrashSettings(True, 30), TrashSettings(True, 90), TrashSettings(False, 5)

    async def slow_write(db, values):
        nonlocal second
        if second is None:
            second = asyncio.create_task(save_trash_settings(db_session, theirs, shown))
            await somebody_waits(db_session.bind)
        await write(db, values)

    monkeypatch.setattr(_settings, "set_settings_map", slow_write)
    async with asyncio.timeout(20), AsyncSession(db_session.bind, expire_on_commit=False) as first:
        assert await save_trash_settings(first, mine, shown) is True
        assert await second is False

        assert await get_trash_settings(first) == mine


@pytest.mark.parametrize("body", [
    {"on": True, "days": 0}, {"on": True, "days": 366}, {"on": True}, {"days": 30}, {"on": True, "days": 30, "more": 1},
])
async def test_settings_out_of_bounds_are_refused(authed_client, media, body):
    response = await authed_client.put(f"{URL}/settings", json={**body, "replaces": {"on": True, "days": 30}})
    assert response.status_code == 422


@pytest.mark.parametrize("held", ["", "0", "-3", "366", "soon", "9" * 30])
async def test_days_that_make_no_sense_are_thirty(authed_client, db_session, media, held):
    await set_setting(db_session, "duplicates.trash_days", held)

    assert await _settings_of(authed_client) == {"on": True, "days": 30}


@pytest.mark.parametrize("row, said", [
    (None, None),
    ({"enabled": True, "interval_sec": 86400}, None),
    ({"enabled": False, "interval_sec": 86400}, "off"),
    ({"enabled": True, "interval_sec": 7 * 86400}, "slow"),
])
async def test_the_page_says_what_keeps_the_trash_from_emptying(authed_client, db_session, media, row, said):
    if row:
        db_session.add(SchedulerTask(key="duplicates_trash", label="Trash", **row))
        await db_session.commit()

    assert (await trash(authed_client))["task"] == said


async def test_a_test_instance_never_empties_it(authed_client, media, monkeypatch):
    monkeypatch.setenv("MK_INSTANCE_ROLE", "dev")
    assert (await trash(authed_client))["task"] == "held"
