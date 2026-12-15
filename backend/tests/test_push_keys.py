"""The instance's signing pair: generated once, kept encrypted, read back whole."""
import pytest
from sqlalchemy import select

from constants.push import (
    VAPID_PRIVATE_SETTING,
    VAPID_PUBLIC_SETTING,
    VAPID_SUBJECT_SETTING,
)
from core.encryption import ENCRYPTED_PREFIX
from models.settings import Setting
from services.portal.push import b64url_decode, ensure_keys, read_keys
from services.settings._kv import set_setting


@pytest.mark.asyncio
async def test_a_fresh_instance_holds_no_pair(db_session):
    assert await read_keys(db_session) is None


@pytest.mark.asyncio
async def test_the_first_call_generates_a_usable_pair(db_session, monkeypatch):
    monkeypatch.setenv("FRONTEND_ORIGIN", "https://portal.example.invalid")

    keys = await ensure_keys(db_session)

    assert keys.private_pem.startswith("-----BEGIN PRIVATE KEY-----")
    assert len(b64url_decode(keys.public_raw)) == 65
    assert keys.subject == "https://portal.example.invalid"


@pytest.mark.asyncio
async def test_the_signing_half_is_encrypted_at_rest(db_session):
    keys = await ensure_keys(db_session)

    stored = (
        await db_session.execute(
            select(Setting.value).where(Setting.key == VAPID_PRIVATE_SETTING)
        )
    ).scalar_one()
    public = (
        await db_session.execute(
            select(Setting.value).where(Setting.key == VAPID_PUBLIC_SETTING)
        )
    ).scalar_one()

    assert stored.startswith(ENCRYPTED_PREFIX)
    assert "PRIVATE KEY" not in stored
    assert await read_keys(db_session) is not None
    # The half every browser is handed stays readable, it is public by design.
    assert public == keys.public_raw


@pytest.mark.asyncio
async def test_a_second_call_hands_back_the_same_pair(db_session):
    first = await ensure_keys(db_session)
    second = await ensure_keys(db_session)

    assert (second.private_pem, second.public_raw) == (first.private_pem, first.public_raw)


@pytest.mark.asyncio
async def test_a_contact_set_by_an_administrator_wins_over_the_origin(db_session, monkeypatch):
    monkeypatch.setenv("FRONTEND_ORIGIN", "https://portal.example.invalid")
    await set_setting(db_session, VAPID_SUBJECT_SETTING, "mailto:admin@example.invalid")

    keys = await ensure_keys(db_session)

    assert keys.subject == "mailto:admin@example.invalid"


@pytest.mark.asyncio
async def test_without_contact_nor_origin_the_subject_stays_empty(db_session, monkeypatch):
    monkeypatch.delenv("FRONTEND_ORIGIN", raising=False)

    keys = await ensure_keys(db_session)

    assert keys.subject == ""
