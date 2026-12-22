"""One JSON holds an account's back-office and portal preferences: each screen
writes its own and leaves the others alone."""
from __future__ import annotations

import json

import pytest
import pytest_asyncio

import services.settings as settings_mod
from api.changelog import APP_VERSION
from api.portal_changelog import PORTAL_VERSION
from services.settings import get_user_preferences, upsert_user_preferences

PREFERENCES_URL = "/api/auth/preferences"

# What the appearance settings send: no language among them.
APPEARANCE = {
    "theme": "dark", "sidebar_collapsed": True, "accent": "indigo",
    "radius": 4, "particles": False, "glow": 0.5,
}
FROM_ELSEWHERE = {
    "portal_daily_digest_compact": True,
    "portal_daily_digest_dismissed_date": "2026-01-15",
    "portal_daily_digest_dismissed_at": "2026-01-15T08:00:00+00:00",
    "portal_changelog_seen_version": "1.2.3",
    "changelog_seen_version": "1.2.3",
    "locale": "en",
}


@pytest_asyncio.fixture
async def admin_client(client, admin_user, monkeypatch):
    monkeypatch.setenv("MK_ADMIN_USERS", "admin")
    signed_in = await client.post(
        "/api/auth/login", json={"username": "admin", "password": "TestPassword123!"},
    )
    assert signed_in.status_code == 200, signed_in.text
    return client


async def _stored(db_session, user_id: int) -> dict:
    db_session.expire_all()
    return json.loads((await get_user_preferences(db_session, user_id)).preferences)


@pytest.mark.asyncio
async def test_saving_the_appearance_keeps_every_other_choice(admin_client, admin_user, db_session):
    user_id = admin_user.id
    before = FROM_ELSEWHERE | {"radius": 12, "glow": 1.0}
    await upsert_user_preferences(db_session, user_id, preferences=json.dumps(before))

    saved = await admin_client.post(PREFERENCES_URL, json=APPEARANCE)

    assert saved.status_code == 200, saved.text
    assert await _stored(db_session, user_id) == FROM_ELSEWHERE | APPEARANCE


@pytest.mark.asyncio
async def test_the_first_save_holds_what_was_sent(admin_client, admin_user, db_session):
    user_id = admin_user.id
    assert (await admin_client.post(PREFERENCES_URL, json=APPEARANCE)).status_code == 200
    assert await _stored(db_session, user_id) == APPEARANCE
    assert (await admin_client.get(PREFERENCES_URL)).json() == APPEARANCE


@pytest.mark.asyncio
async def test_saving_the_language_keeps_every_other_choice(admin_client, admin_user, db_session):
    user_id = admin_user.id
    before = FROM_ELSEWHERE | APPEARANCE
    await upsert_user_preferences(db_session, user_id, preferences=json.dumps(before))

    assert (await admin_client.post("/api/auth/locale", json={"locale": "fr"})).status_code == 200

    assert await _stored(db_session, user_id) == before | {"locale": "fr"}


@pytest.mark.asyncio
@pytest.mark.parametrize("unreadable", ["{not json", "null", "[1, 2]"])
async def test_unreadable_preferences_do_not_block_a_save(
    admin_client, admin_user, db_session, unreadable,
):
    user_id = admin_user.id
    await upsert_user_preferences(db_session, user_id, preferences=unreadable)

    assert (await admin_client.post(PREFERENCES_URL, json=APPEARANCE)).status_code == 200

    assert await _stored(db_session, user_id) == APPEARANCE


@pytest.mark.asyncio
@pytest.mark.parametrize("url, body, written", [
    (PREFERENCES_URL, APPEARANCE, APPEARANCE),
    ("/api/auth/locale", {"locale": "fr"}, {"locale": "fr"}),
    ("/api/changelog/seen", {}, {"changelog_seen_version": APP_VERSION}),
    ("/api/changelog/combined/seen", {}, {
        "changelog_seen_version": APP_VERSION, "portal_changelog_seen_version": PORTAL_VERSION,
    }),
])
async def test_every_write_reads_under_a_lock(
    admin_client, admin_user, db_session, monkeypatch, url, body, written,
):
    """SQLite has no row lock: what is checked is that the read asks for it."""
    user_id = admin_user.id
    await upsert_user_preferences(db_session, user_id, preferences=json.dumps(FROM_ELSEWHERE))
    real = settings_mod.get_user_preferences
    locks: list[bool] = []

    async def spy(db, account_id, *, lock_row=False):
        locks.append(lock_row)
        return await real(db, account_id, lock_row=lock_row)

    monkeypatch.setattr(settings_mod, "get_user_preferences", spy)

    answer = await admin_client.post(url, json=body)

    assert answer.status_code == 200, answer.text
    assert locks == [True]
    assert await _stored(db_session, user_id) == FROM_ELSEWHERE | written
