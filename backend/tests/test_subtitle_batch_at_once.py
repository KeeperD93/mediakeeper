"""One batch of subtitles at a time, and one audit: each counts on the daily quota, and « Cancel » stops only one."""
import asyncio
from unittest.mock import AsyncMock

import pytest

from api.subtitles import _batch
from services import subtitle_batch
from tests._session_tokens import session_token

BODY = {"items": [{"emby_item_id": "1", "media_name": "Test Movie", "type": "Movie"}]}


@pytest.fixture
async def site(client, admin_user, monkeypatch):
    client.cookies.set("mk_token", session_token(admin_user.username, "admin"))

    async def profile(_db):
        await asyncio.sleep(0)  # as the database does: another request goes on meanwhile
        return {"languages": ["fre"]}

    monkeypatch.setattr("services.subtitle_profiles.get_default_profile", profile)
    monkeypatch.setattr(_batch, "_at_work", {})
    yield client
    for task in _batch._at_work.values():
        task.cancel()


def _held(monkeypatch, where: str):
    """A work that lasts until it is let go."""
    started, go = [], asyncio.Event()

    async def work(*_args, **_more):
        started.append(1)
        await go.wait()
        return {"summary": {}, "items": []}

    monkeypatch.setattr(where, work)
    return started, go


@pytest.mark.parametrize(("route", "where", "body", "code"), [
    ("batch-download", "services.subtitle_batch.batch_download", BODY, "batch_already_running"),
    ("audit", "services.subtitle_audit.run_audit", {}, "audit_already_running"),
])
async def test_started_twice_at_once_it_runs_once(site, monkeypatch, route, where, body, code):
    started, go = _held(monkeypatch, where)
    answers = await asyncio.gather(*(site.post(f"/api/subtitles/{route}", json=body) for _ in range(4)))
    assert sorted(answer.status_code for answer in answers) == [200, 409, 409, 409]
    assert {answer.json()["detail"] for answer in answers if answer.status_code == 409} == {code}
    await asyncio.sleep(0)
    assert len(started) == 1

    go.set()
    await asyncio.wait_for(asyncio.gather(*_batch._at_work.values()), 5)
    assert (await site.post(f"/api/subtitles/{route}", json=body)).status_code == 200


async def test_a_batch_that_breaks_as_it_starts_leaves_the_place(site, monkeypatch):
    monkeypatch.setattr(subtitle_batch, "_get_local_path_roots", AsyncMock(side_effect=OSError))
    for _ in range(2):
        assert (await site.post("/api/subtitles/batch-download", json=BODY)).status_code == 200
        await asyncio.wait(_batch._at_work.values(), timeout=5)
    assert (await site.get("/api/subtitles/batch-progress")).json()["running"] is False
