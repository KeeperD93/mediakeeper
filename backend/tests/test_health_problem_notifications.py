"""The administrator hears of a problem the library health scan finds when it
appears, not at every scan, and never of what a broken scan had missed."""
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from constants.notifications import NOTIF_HEALTH_PROBLEM
from models.healthcheck import HealthCheckResult
from services.healthcheck import scan as health_scan
from services.portal import notifications as notifs
from tests._detached_notices_helpers import told
from tests._portal_profile_helpers import make_portal_user

OLD_CODEC = {"type": "obsolete_codec", "severity": "warning", "detail": "WMV3"}
NO_AUDIO = {"type": "no_audio", "severity": "critical", "detail": ""}
LARGE = {"type": "large_file", "severity": "info", "detail": "60 Go"}


@pytest.fixture
async def owner(db_session, monkeypatch):
    monkeypatch.setenv("MK_ADMIN_USERS", "owner")
    await make_portal_user(db_session, username="helper", role="admin")
    return (await make_portal_user(db_session, username="owner", role="admin"))[0].id


@pytest.fixture
def scan(db_session, monkeypatch):
    """Run one scan over a library described as ``{item id: its issues}``."""
    async def run(library: dict[str, list[dict]], *, status: int = 200) -> dict:
        class FakeClient:
            async def get(self, _url, params=None, **_kwargs):
                if params["Limit"] == 0:
                    return AsyncMock(status_code=200, json=lambda: {"TotalRecordCount": len(library)})
                items = [
                    {"Id": item_id, "Name": f"Movie {item_id}", "Type": "Movie"} for item_id in library
                ]
                return AsyncMock(status_code=status, json=lambda: {"Items": items})

        monkeypatch.setattr(health_scan, "_load_config", AsyncMock(return_value={}))
        monkeypatch.setattr(health_scan, "get_active_media_source", AsyncMock(
            return_value={"source": "emby", "url": "http://emby.test", "api_key": "key"},
        ))
        monkeypatch.setattr(health_scan, "get_internal_client", lambda: FakeClient())
        monkeypatch.setattr(health_scan, "_load_library_map", AsyncMock(return_value={}))
        monkeypatch.setattr(health_scan, "_analyze_item", lambda item, _: library[item["Id"]])
        result = await health_scan.run_healthcheck(db_session)
        # The scan saved its own work: nothing left for a rollback to undo.
        await db_session.rollback()
        return result
    return run


async def _lines(db) -> list[tuple[int, dict]]:
    return [(n.user_id, n.payload) for n in await told(db, NOTIF_HEALTH_PROBLEM)]


@pytest.mark.asyncio
async def test_a_problem_is_told_when_it_appears_and_not_again(db_session, owner, scan):
    await scan({"a": [OLD_CODEC], "b": []})
    assert await _lines(db_session) == []

    for _ in range(2):
        await scan({"a": [OLD_CODEC], "b": [NO_AUDIO]})

    assert await _lines(db_session) == [(owner, {"count": 1, "title": "Movie b"})]


@pytest.mark.asyncio
async def test_another_problem_on_the_same_file_is_news(db_session, owner, scan):
    await scan({"a": [OLD_CODEC]})

    await scan({"a": [OLD_CODEC, NO_AUDIO]})

    assert len(await _lines(db_session)) == 1


@pytest.mark.asyncio
async def test_several_new_problems_make_one_line(db_session, owner, scan):
    await scan({"a": []})

    await scan({name: [OLD_CODEC, NO_AUDIO] for name in "abc"})

    assert await _lines(db_session) == [(owner, {"count": 3, "title": ""})]


@pytest.mark.asyncio
async def test_a_remark_is_no_problem(db_session, owner, scan):
    await scan({"a": []})

    await scan({"a": [LARGE]})

    assert await _lines(db_session) == []


@pytest.mark.asyncio
async def test_a_scan_that_missed_part_of_the_library_does_not_make_old_problems_new(
    db_session, owner, scan
):
    await scan({"a": [OLD_CODEC]})
    await scan({"a": [OLD_CODEC]}, status=500)
    await scan({"a": [OLD_CODEC]})
    assert await _lines(db_session) == []

    # Back on a full library, a new one is heard of again.
    await scan({"a": [OLD_CODEC], "b": [NO_AUDIO]})
    assert len(await _lines(db_session)) == 1


@pytest.mark.asyncio
async def test_a_problem_that_came_during_a_broken_scan_is_told_by_the_next(db_session, owner, scan):
    await scan({"a": [OLD_CODEC]})
    await scan({"a": [OLD_CODEC], "b": [NO_AUDIO]}, status=500)
    await scan({"a": [OLD_CODEC], "b": [NO_AUDIO]})
    assert await _lines(db_session) == [(owner, {"count": 1, "title": "Movie b"})]


@pytest.mark.asyncio
async def test_the_results_are_kept_even_when_the_bell_breaks(db_session, owner, scan, monkeypatch):
    await scan({"a": []})

    async def refuses(*_args, **_kwargs):
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr(notifs, "create_many", refuses)

    assert (await scan({"a": [NO_AUDIO]}))["issues"] == 1
    assert (await db_session.scalars(select(HealthCheckResult.item_id))).all() == ["a"]
