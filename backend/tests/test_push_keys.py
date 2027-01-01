"""The instance's signing pair: generated once, kept encrypted, read back whole."""
import asyncio

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.push import (
    VAPID_PRIVATE_SETTING,
    VAPID_PUBLIC_SETTING,
    VAPID_SUBJECT_SETTING,
)
from core.encryption import ENCRYPTED_PREFIX
from models.settings import Setting
from services.portal.push import b64url_decode, ensure_keys, read_keys
from services.settings._kv import set_setting, set_settings_map
from tests._postgres_database import needs_postgres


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


@needs_postgres
@pytest.mark.asyncio
@pytest.mark.parametrize("before", [
    {},
    {VAPID_PUBLIC_SETTING: "old", VAPID_PRIVATE_SETTING: "unreadable"},
])
async def test_phones_asking_together_are_all_given_the_pair_that_stays(db_session, before):
    await set_settings_map(db_session, before)
    if before:
        private = await db_session.scalar(select(Setting).where(Setting.key == VAPID_PRIVATE_SETTING))
        private.value = f"{ENCRYPTED_PREFIX}written-with-another-key"
        await db_session.commit()

    # Nobody has a pair to read before all of them ask: ten, for the fifteen connections there are.
    together = asyncio.Barrier(10)

    async def phone() -> str:
        async with AsyncSession(db_session.bind, expire_on_commit=False) as session:
            # A row the session holds on to must not hide the pair another call just wrote.
            session.info["held"] = (await session.scalars(select(Setting))).all()
            await together.wait()
            return (await ensure_keys(session)).public_raw

    async with asyncio.timeout(30):
        given = await asyncio.gather(*(phone() for _ in range(10)))

    assert set(given) == {(await read_keys(db_session)).public_raw}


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
