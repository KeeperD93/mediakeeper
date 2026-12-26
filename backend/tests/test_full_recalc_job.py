"""A recalculation behind the screen: one at a time, told as it goes, found again by a page closed and opened again."""
import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from constants.full_recalc import (
    ALREADY_RUNNING,
    NO_SIMULATION,
    NOTHING_TO_UNDO,
    PLAN_CHANGED,
    PORTAL_OPEN,
    RECALC_RUNNING_KEY,
    RECALCULATION_BROKE,
    SIMULATION_STALE,
)
from models.portal.achievement import UserAchievement
from services.portal.full_recalc import _apply, _job, _simulate
from services.settings import get_setting
from tests._full_recalc_apply_helpers import (
    a_past_to_put_right,
    closed_portal,
    everything,
    journal,
    trophy_of,
)
from tests._full_recalc_helpers import WON, hold, there_since, two_players
from tests._full_recalc_job_helpers import (  # noqa: F401 -- a fixture among them
    ROUTE,
    Held,
    ask,
    backups,
    confirmed,
    is_over,
    signed_in,
    simulated,
)
from tests._portal_profile_helpers import make_portal_user


@pytest.fixture
async def players(db_session, client, backups) -> dict[str, int]:  # noqa: F811
    ids = await a_past_to_put_right(db_session)
    await signed_in(client, db_session)
    return ids


async def test_simulated_applied_then_undone_from_the_screen(client, db_session, players):
    before = await everything(db_session)
    simulation = await simulated(client)
    status = (await client.get(ROUTE)).json()
    assert (status["job"]["work"], status["job"]["state"], status["has_simulation"], status["undoable"]) == ("simulate", "done", True, None)
    assert {**await everything(db_session), "settings": None} == {**before, "settings": None}

    applied = await confirmed(client, simulation)
    assert (applied["job"]["state"], applied["job"]["result"]["players"], applied["awaited_since"]) == ("done", 1, None)
    assert applied["undoable"]["as_of"] == simulation["as_of"] and not applied["has_simulation"]
    db_session.expire_all()
    assert not (await trophy_of(db_session, players["alice"], "movie_buff_5")).unlocked
    (line,) = await journal(db_session, "debug.full_recalc")
    assert line.admin_user_id and line.ip

    (answer,) = await ask(client, "undo", {"as_of": applied["undoable"]["as_of"]})
    assert answer.status_code == 202
    await is_over()
    undone = (await client.get(ROUTE)).json()
    assert (undone["job"]["work"], undone["job"]["state"], undone["undoable"]) == ("undo", "done", None) and undone["awaited_since"]
    after = await everything(db_session)
    assert {**after, "settings": None} == {**before, "settings": None}


async def test_what_the_simulation_tells(client, db_session, players):
    await hold(db_session, players["bob"], "movie_buff_5", WON, paid=False)
    carol = (await make_portal_user(db_session, username="carol"))[0].id
    db_session.add(UserAchievement(user_id=carol, achievement_id="movie_buff_5", progress=3, unlocked=False))
    await there_since(db_session)
    simulation = await simulated(client)
    alice, bob, carol = simulation["rows"]
    assert (alice["username"], alice["display_name"], bob["not_reviewed"]) == ("alice", "alice", ["season_binge_1"])
    assert alice["taken"] == [{"achievement_id": "movie_buff_5", "found": 10, "asked": 500, "reason": "films"}]
    assert {"achievement_id": "movie_buff_1", "at": "2026-03-19T13:00:00+00:00"} in alice["given"]
    assert [one["achievement_id"] for one in alice["redated"]] == ["secret_first_play"] and alice["takes_off"] == ["selected_badges", "selected_title"]
    assert bob["kept"] == [{"achievement_id": "movie_buff_5", "reason": "no_xp_row"}]
    assert simulation["taken_from"] == [{"achievement_id": "movie_buff_5", "members": 1, "holders": 2}]
    assert (simulation["players"], simulation["players_changed"], simulation["taken"], simulation["not_reviewed"]) == (3, 1, 1, 1)
    assert carol["lower"] == [{"achievement_id": "movie_buff_5", "shown": 3, "found": 0}] and carol["taken"] == carol["kept"] == []
    assert simulation["xp_after"] - simulation["xp_before"] == alice["xp_after"] - alice["xp"] != 0
    assert (simulation["levels_up"], simulation["levels_down"]) == (0, 1) and simulation["broken"] == []


async def test_a_member_with_nothing_to_say_of_is_not_listed(client, db_session, backups):  # noqa: F811
    await two_players(db_session)
    await signed_in(client, db_session)
    simulation = await simulated(client)
    assert (simulation["players"], simulation["rows"]) == (2, [])


async def test_two_clicks_start_one_simulation(client, players, monkeypatch):
    held = Held(monkeypatch, _simulate, "plan_apart")
    (first,) = await ask(client, "simulate")
    await asyncio.wait_for(held.reached.wait(), 10)
    (second,) = await ask(client, "simulate")
    assert (first.status_code, second.status_code) == (202, 202)
    assert first.json()["job"]["started_at"] == second.json()["job"]["started_at"] and second.json()["job"]["state"] == "running"
    held.goes_on.set()
    await is_over()


async def test_nothing_else_starts_beside_an_application(client, players, monkeypatch):
    """Another tab, another admin: refused at once, whatever they ask."""
    simulation = await simulated(client)
    held = Held(monkeypatch, _apply, "create_backup")
    body = {"as_of": simulation["as_of"], "plan": simulation["plan"]}
    clicks = await ask(client, "apply", body, body, body)
    assert sorted(one.status_code for one in clicks) == [202, 409, 409]
    await asyncio.wait_for(held.reached.wait(), 10)
    assert (await client.get(ROUTE)).json()["job"]["step"] == "backing_up"
    for (refused,) in (await ask(client, "simulate"), await ask(client, "apply", body)):
        assert (refused.status_code, refused.json()["detail"]) == (409, ALREADY_RUNNING)
    held.goes_on.set()
    await is_over()
    assert (await client.get(ROUTE)).json()["job"]["state"] == "done"


async def test_how_far_it_is(client, players, monkeypatch):
    real, seen = _simulate.plan_apart, []

    async def told_twice(as_of, *, progress, **options):
        for done in (1, 2):
            progress(done, 2)
            seen.append((await client.get(ROUTE)).json()["job"])
        return await real(as_of, progress=progress, **options)

    monkeypatch.setattr(_simulate, "plan_apart", told_twice)
    await simulated(client)
    assert [(one["step"], one["done"], one["total"], one["state"]) for one in seen] == [("planning", 1, 2, "running"), ("planning", 2, 2, "running")]


async def test_what_is_refused_at_once(client, db_session, players):
    simulation = await simulated(client)
    body = {"as_of": simulation["as_of"], "plan": simulation["plan"]}
    old = {**body, "as_of": (datetime.now(UTC) - timedelta(hours=2)).isoformat()}
    assert (await client.post(f"{ROUTE}/apply", json=old)).json()["detail"] == SIMULATION_STALE
    nothing = await client.post(f"{ROUTE}/undo", json={"as_of": simulation["as_of"]})
    assert (nothing.status_code, nothing.json()["detail"]) == (409, NOTHING_TO_UNDO)
    await closed_portal(db_session, False)
    refused = await client.post(f"{ROUTE}/apply", json=body)
    assert (refused.status_code, refused.json()["detail"]) == (409, PORTAL_OPEN)
    # The simulation is still the last thing that was done.
    assert (await client.get(ROUTE)).json()["job"]["work"] == "simulate"


async def test_what_is_refused_later_is_told_and_another_can_start(client, db_session, players):
    simulation = await simulated(client)
    await hold(db_session, players["bob"], "movie_buff_2", WON)
    status = await confirmed(client, simulation)
    assert (status["job"]["state"], status["job"]["error"], status["has_simulation"]) == ("failed", PLAN_CHANGED, True)
    assert await get_setting(db_session, RECALC_RUNNING_KEY) == ""
    assert (await confirmed(client, await simulated(client)))["job"]["state"] == "done"


async def test_what_the_admin_leaves_goes_with_it(client, db_session, players):
    simulation = await simulated(client)
    simulation["as_of"] = simulation["as_of"].removesuffix("+00:00")  # read as UTC all the same
    status = await confirmed(client, simulation, keep=[{"user_id": players["alice"], "achievement_id": "movie_buff_5"}])
    assert (status["job"]["result"]["taken"], status["job"]["result"]["spared"]) == (0, 1)


async def test_something_that_breaks_says_so_and_not_what(client, players, monkeypatch, caplog):
    async def broken(*_, **__):
        raise RuntimeError("/data/secret")

    monkeypatch.setattr(_simulate, "plan_apart", broken)
    await ask(client, "simulate")
    await is_over()
    answer = await client.get(ROUTE)
    assert answer.json()["job"]["error"] == RECALCULATION_BROKE
    assert "/data/secret" not in answer.text and "/data/secret" in caplog.text
    assert (await client.get(f"{ROUTE}/simulation")).json()["detail"] == NO_SIMULATION


@pytest.mark.parametrize("role", [None, "viewer", "moderator"])
async def test_it_is_for_admins(client, db_session, backups, role):  # noqa: F811
    if role:
        await signed_in(client, db_session, role)
    refused = {
        (await client.get(ROUTE)).status_code, (await client.get(f"{ROUTE}/simulation")).status_code,
        *[(await client.post(f"{ROUTE}/{work}", json={})).status_code for work in ("simulate", "apply", "undo")],
    }
    assert refused == {403 if role else 401} and _job._job is None


async def test_what_it_does_not_know_is_refused(client, players):
    now = datetime.now(UTC).isoformat()
    for work, body in (
        ("apply", {"as_of": now, "plan": "x", "force": True}), ("apply", {"as_of": now}), ("undo", {"as_of": now, "all": True}),
        ("apply", {"as_of": now, "plan": "x", "keep": [{"user_id": 1, "achievement_id": "a", "why": "b"}]}),
    ):
        assert (await client.post(f"{ROUTE}/{work}", json=body)).status_code == 422
