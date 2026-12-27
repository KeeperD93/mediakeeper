"""The new Portal version in the daily digest: shown until the viewer closes a digest that
shows it, marked new until they open it, and worth opening the digest for."""
import json
from unittest.mock import AsyncMock, patch

import pytest

from api import portal_changelog
from constants.changelog import PORTAL_SEEN_VERSION_KEY
from services.portal import daily_digest as dd_svc
from services.portal import daily_digest_sources as sources
from services.settings import get_user_preferences, upsert_user_preferences
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token

DIGEST_URL = "/api/portal/daily-digest"
RELEASE = {
    "version": "1.2.3",
    "date": "2026-11-13",
    "categories": {"Changed": ["Test change"], "Fixed": ["Test fix one", "Test fix two"]},
}


@pytest.fixture
def quiet_sources():
    """Every other block is empty, so the version is judged alone."""
    quota = {"used": 0, "max_allowed": 0, "unlimited": False, "remaining": 0}
    stubs = [
        patch.object(sources, "recent_adds", AsyncMock(return_value=[])),
        patch.object(sources, "upcoming_events", AsyncMock(return_value=[])),
        patch.object(sources, "ranking_snapshot", AsyncMock(
            return_value={"position": 0, "total": 0, "movement": 0, "top3": []},
        )),
        patch.object(sources, "quota_snapshot", AsyncMock(return_value=quota)),
        patch.object(sources, "open_tickets_count", AsyncMock(return_value=0)),
        patch.object(sources, "current_streak", AsyncMock(return_value=0)),
        patch.object(sources, "closest_achievement", AsyncMock(return_value=None)),
        patch.object(portal_changelog, "latest_release", return_value=RELEASE),
        patch.object(portal_changelog, "PORTAL_VERSION", RELEASE["version"]),
    ]
    for stub in stubs:
        stub.start()
    yield
    for stub in stubs:
        stub.stop()


def _shown(version: str) -> dict:
    return {"portal_daily_digest_release": {"version": version}}


def test_a_new_version_shows_marked_new_until_opened():
    assert dd_svc._release_block(RELEASE, {}) == {**RELEASE, "is_new": True}
    assert dd_svc._release_block(RELEASE, {PORTAL_SEEN_VERSION_KEY: "1.2.3"})["is_new"] is False


def test_once_closed_it_is_left_to_the_changelog():
    assert dd_svc._release_block(RELEASE, _shown("1.2.3")) is None
    # The record of an earlier build, when the version stayed a week.
    earlier = {"portal_daily_digest_release": {"version": "1.2.3", "since": "2026-11-13T12:00:00+00:00"}}
    assert dd_svc._release_block(RELEASE, earlier) is None


@pytest.mark.parametrize("record", [_shown("1.2.2"), {"portal_daily_digest_release": "1.2.3"}, {"portal_daily_digest_release": {}}])
def test_an_older_version_closed_or_a_strange_record_does_not_hide_it(record):
    assert dd_svc._release_block(RELEASE, record) is not None


def test_no_dated_version_means_no_block():
    assert dd_svc._release_block(None, {}) is None


@pytest.mark.asyncio
async def test_closing_the_digest_that_shows_it_is_the_last_time(client, db_session, quiet_sources):
    user, _ = await make_portal_user(db_session, username="alice")
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))
    assert (await client.get(DIGEST_URL)).json()["digest"]["release"]["version"] == "1.2.3"

    closed = await client.post(f"{DIGEST_URL}/dismiss", json={"release": "1.2.3"})

    assert closed.status_code == 200, closed.text
    answer = (await client.get(DIGEST_URL)).json()
    assert (answer["dismissed"], answer["digest"]["release"]) == (True, None)


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [None, {}, {"release": None}, {"release": "1.2.2"}], ids=["no body", "an older page", "none shown", "the version before"])
async def test_a_digest_opened_before_the_update_does_not_use_up_the_only_time(client, db_session, quiet_sources, body):
    user, _ = await make_portal_user(db_session, username="alice")
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))

    assert (await client.post(f"{DIGEST_URL}/dismiss", json=body)).status_code == 200

    assert (await client.get(DIGEST_URL)).json()["digest"]["release"]["version"] == "1.2.3"


@pytest.mark.asyncio
async def test_closing_a_digest_without_the_version_keeps_what_was_shown(db_session):
    user, _ = await make_portal_user(db_session, username="alice")

    await dd_svc.mark_dismissed(db_session, user.id, release_version="1.2.3")
    await dd_svc.mark_dismissed(db_session, user.id)

    assert dd_svc._release_block(RELEASE, await dd_svc._load_prefs(db_session, user.id)) is None


@pytest.mark.asyncio
async def test_a_new_version_alone_opens_the_digest(db_session, quiet_sources):
    user, _ = await make_portal_user(db_session, username="alice")

    digest = await dd_svc.build_digest(db_session, user, use_cache=False, release=RELEASE)
    assert digest["release"]["is_new"] is True
    assert digest["empty"] is False

    await upsert_user_preferences(
        db_session, user.id, preferences=json.dumps({PORTAL_SEEN_VERSION_KEY: "1.2.3"}),
    )
    digest = await dd_svc.build_digest(db_session, user, use_cache=False, release=RELEASE)
    assert digest["release"]["is_new"] is False
    assert digest["empty"] is True


@pytest.mark.asyncio
async def test_opening_the_version_refreshes_the_cached_digest(client, db_session, quiet_sources):
    user, _ = await make_portal_user(db_session, username="alice")
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))

    before = (await client.get(DIGEST_URL)).json()["digest"]
    seen = await client.post("/api/portal/changelog/seen", json={"version": "1.2.3"})
    after = (await client.get(DIGEST_URL)).json()["digest"]

    assert seen.status_code == 200, seen.text
    assert before["release"]["version"] == "1.2.3"
    assert (before["release"]["is_new"], after["release"]["is_new"]) == (True, False)
