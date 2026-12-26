"""While everything is recalculated, nobody else gives or takes a trophy, or the plays it rests on."""
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.routing import iter_route_contexts
from sqlalchemy import func, select

import main
from api._recalculation import no_recalculation
from constants.full_recalc import RECALCULATION_RUNNING, RECALCULATION_WAITED
from models.playback_stats import PlaybackSession
from models.portal.achievement import UserAchievement
from models.portal.xp_ledger import XpLedger
from services.portal.achievements import check_all_achievements, seed_achievements
from services.portal.recalc_lock import (
    RecalculationRefused,
    outside_recalculation,
    recalculation,
)
from services.stats_aggregator.recreated import repair_recreated_items
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token
from tests._stats_recreated_helpers import _client, _movie, _run

DEBUG = "/api/portal/admin/debug"
# What rewrites the plays the trophies and the XP rest on.
ON_THE_PLAYS = {
    ("DELETE", "/api/stats/activity/{activity_id}"),
    ("POST", "/api/stats/activity/bulk-delete"),
    ("DELETE", "/api/stats/users/{user_id}"),
    ("POST", "/api/stats/users/{user_id}/merge"),
    ("POST", "/api/stats/import/jellystats"),
    ("POST", "/api/stats/import/jellystats/purge"),
}
# The recalculation itself: they would wait for their own end.
THEMSELVES = {("POST", f"{DEBUG}/full-recalc/{work}") for work in ("simulate", "apply", "undo")}
# What changes whose they are.
ON_THE_LINKS = {
    ("POST", "/api/portal/admin/users/emby/import"),
    ("POST", "/api/portal/admin/users/emby/links"),
    ("POST", "/api/portal/admin/users/emby/sync-ids"),
}


async def alice_watched_a_film(db) -> int:
    await seed_achievements(db)
    user, _ = await make_portal_user(db, username="alice")
    now = datetime.now(UTC)
    db.add(PlaybackSession(
        session_key="play-1", user_id="emby-alice", user_name="alice", item_id="film-1", item_name="Test Movie", item_type="Movie",
        started_at=now - timedelta(hours=2), last_seen_at=now, ended_at=now, completed_at=now, is_active=False,
    ))
    await db.commit()
    return user.id


async def _trophies(db) -> int:
    return await db.scalar(select(func.count()).select_from(UserAchievement).where(UserAchievement.unlocked.is_(True)))


async def test_a_check_is_skipped_during_a_recalculation_and_the_next_one_gives_everything(db_session):
    alice = await alice_watched_a_film(db_session)

    async with recalculation(db_session):
        assert await check_all_achievements(db_session, alice) == []
        assert await _trophies(db_session) == 0

    assert "secret_first_play" in {one["achievement_id"] for one in await check_all_achievements(db_session, alice)}


async def test_a_recalculation_refuses_to_begin_beside_something_that_is_not_over(db_session):
    async with outside_recalculation(db_session) as is_free:
        assert is_free
        with pytest.raises(RecalculationRefused) as refused:
            async with recalculation(db_session, patience=0.1):
                pytest.fail("it has begun")
    assert refused.value.code == RECALCULATION_WAITED

    async with recalculation(db_session):
        async with outside_recalculation(db_session) as is_free:
            assert not is_free


async def test_a_recreated_title_waits_for_the_next_pass(db_session):
    db_session.add(_movie("k1", "old-1", name="Test Movie"))
    await db_session.commit()
    client = _client(alive=("new-1",), movies=({"Id": "new-1", "Name": "Test Movie"},))

    async with recalculation(db_session):
        out = await _run(db_session, client, apply=True)
        assert (out["paired"], out["applied"], out["error"]) == (1, False, RECALCULATION_RUNNING)
        assert await db_session.scalar(select(PlaybackSession.item_id)) == "old-1"

    assert (await _run(db_session, client, apply=True))["applied"] is True


async def test_looking_for_recreated_titles_is_always_allowed(db_session):
    db_session.add(_movie("k1", "old-1", name="Test Movie"))
    await db_session.commit()
    async with recalculation(db_session):
        assert "error" not in await _run(db_session, _client(alive=("old-1",)))
        assert await repair_recreated_items(db_session) == {"error": "no_active_media_source"}


@pytest.mark.parametrize(("path", "body"), [
    ("/unlock-achievement", {"achievement_id": "movie_buff_1"}),
    ("/grant-xp", {"amount": 50}),
])
async def test_a_gesture_of_the_debug_page_is_refused(client, db_session, path, body):
    alice = await alice_watched_a_film(db_session)
    admin, _ = await make_portal_user(db_session, username="admin", role="admin")
    client.cookies.set(PORTAL_COOKIE, portal_token(admin.username))
    body = {**body, "user_id": alice}

    async with recalculation(db_session):
        refused = await client.post(DEBUG + path, json=body)
        assert (refused.status_code, refused.json()["detail"]) == (409, RECALCULATION_RUNNING)
        assert await _trophies(db_session) == 0
        assert await db_session.scalar(select(func.count()).select_from(XpLedger)) == 0
        assert (await client.get(f"{DEBUG}/users")).status_code == 200  # reading is no gesture

    assert (await client.post(DEBUG + path, json=body)).status_code == 200


async def test_nobody_learns_of_a_recalculation_without_being_an_admin(client, db_session):
    alice = await alice_watched_a_film(db_session)
    body = {"user_id": alice, "amount": 50}

    async with recalculation(db_session):
        assert (await client.post(f"{DEBUG}/grant-xp", json=body)).status_code == 401
        client.cookies.set(PORTAL_COOKIE, portal_token("alice"))
        assert (await client.post(f"{DEBUG}/grant-xp", json=body)).status_code == 403
        assert (await client.post("/api/stats/activity/bulk-delete", json={"ids": [1]})).status_code == 401


async def test_the_plays_are_not_erased_during_a_recalculation(authed_client, db_session):
    await alice_watched_a_film(db_session)

    async with recalculation(db_session):
        for refused in (
            await authed_client.delete("/api/stats/activity/1"),
            await authed_client.post("/api/stats/activity/bulk-delete", json={"ids": [1]}),
            await authed_client.delete("/api/stats/users/emby-alice"),
            await authed_client.post("/api/stats/import/jellystats/purge"),
        ):
            assert (refused.status_code, refused.json()["detail"]) == (409, RECALCULATION_RUNNING)
        assert await db_session.scalar(select(func.count()).select_from(PlaybackSession)) == 1


async def test_nobody_is_linked_to_another_account_during_a_recalculation(authed_client, db_session, monkeypatch):
    await alice_watched_a_film(db_session)

    async def nobody_asks(*_):
        pytest.fail("the media server was asked")

    for module in ("admin_users_links", "admin_users_emby"):
        monkeypatch.setattr(f"services.portal.{module}.list_emby_users", nobody_asks)
    async with recalculation(db_session):
        for refused in (
            await authed_client.post("/api/portal/admin/users/emby/sync-ids", json={}),
            await authed_client.post("/api/portal/admin/users/emby/import", json={"emby_user_ids": ["emby-bob"]}),
            await authed_client.post("/api/portal/admin/users/emby/links", json={"links": [{"profile_id": 1, "emby_user_id": "emby-bob"}]}),
        ):
            assert (refused.status_code, refused.json()["detail"]) == (409, RECALCULATION_RUNNING)


def test_every_route_that_rewrites_what_is_recalculated_waits_for_it():
    """A route added to the debug page is one of them."""
    waits, of_the_debug_page = set(), set()
    for route in iter_route_contexts(main.app.routes):
        writes = {(method, route.path) for method in route.methods or () if method != "GET"}
        if route.path.startswith(DEBUG):
            of_the_debug_page |= writes
        if no_recalculation in {dependency.call for dependency in route.dependant.dependencies}:
            waits |= writes
    assert len(of_the_debug_page) >= 8
    assert THEMSELVES < of_the_debug_page
    assert waits == of_the_debug_page - THEMSELVES | ON_THE_PLAYS | ON_THE_LINKS
