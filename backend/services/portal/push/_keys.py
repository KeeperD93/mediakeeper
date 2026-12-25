"""The instance's VAPID key pair and the contact it signs with.

Generated the first time a browser asks for the public half, not at boot: the
first sign-in guide and the settings do as they open. The private half goes through
the settings layer under a ``.secret`` name, so it is encrypted at rest like every
other secret of the project.
"""
import hashlib
import hmac
import logging
import os
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from constants import env_vars
from constants.push import (
    PUSH_ENABLED_SETTING,
    VAPID_PRIVATE_SETTING,
    VAPID_PUBLIC_SETTING,
    VAPID_SUBJECT_SETTING,
)
from services.portal.admin_settings import get_portal_flag
from services.portal.push._crypto import b64url_encode, generate_key_pair
from services.settings._kv import get_setting, get_settings_map, set_settings_map

logger = logging.getLogger("mediakeeper.portal.push")


@dataclass(frozen=True)
class VapidKeys:
    """What one send needs: the signing half, the half the browser holds, the contact."""

    private_pem: str
    public_raw: str
    subject: str


def account_mark(keys: VapidKeys, user_id: int) -> str:
    """What a browser may remember this account by: always the same one here, and
    telling whoever reads it nothing, not even the number of the account."""
    seal = hmac.new(keys.private_pem.encode(), f"account:{user_id}".encode(), hashlib.sha256)
    return b64url_encode(seal.digest()[:16])


def _subject(configured: str) -> str:
    """The ``sub`` claim a push service may use to reach the operator.

    An administrator may set a contact; otherwise the portal's own origin
    stands in, which tells a push service nothing it does not already see on
    the request itself. Never anything derived from a member's account.
    """
    if configured:
        return configured
    origin = os.getenv(env_vars.FRONTEND_ORIGIN, "").strip()
    return origin.rstrip("/")


async def read_keys(db: AsyncSession) -> VapidKeys | None:
    """The stored pair, or ``None`` when this instance holds none yet."""
    stored = await get_settings_map(
        db, [VAPID_PRIVATE_SETTING, VAPID_PUBLIC_SETTING, VAPID_SUBJECT_SETTING]
    )
    private = stored.get(VAPID_PRIVATE_SETTING, "")
    public = stored.get(VAPID_PUBLIC_SETTING, "")
    if not private or not public:
        return None
    return VapidKeys(
        private_pem=private,
        public_raw=public,
        subject=_subject(stored.get(VAPID_SUBJECT_SETTING, "")),
    )


async def ready_keys(db: AsyncSession) -> VapidKeys | None:
    """This instance's keys, or ``None`` when it cannot or must not send.

    The one answer to "can a message leave this instance": the administrator's
    switch, a key pair, and a contact to sign with. Never generates a pair: an
    instance no browser asked yet has no device to send to either.
    """
    if not await get_portal_flag(db, PUSH_ENABLED_SETTING):
        return None
    keys = await read_keys(db)
    if keys is None:
        return None
    if not keys.subject:
        logger.warning("[PUSH] No contact set and no portal origin: nothing sent")
        return None
    return keys


async def ensure_keys(db: AsyncSession) -> VapidKeys:
    """The stored pair, generating one on the first call.

    Two first calls at once would each write a pair and the last one would win.
    The browser served by the losing call holds a public half whose private half
    was overwritten: its push service refuses every message, until it opens the
    portal again and subscribes anew (``resume`` of ``usePushDevice.js``). The window
    is one request wide, on a brand-new instance, so it is left as is rather than locked.
    """
    existing = await read_keys(db)
    if existing is not None:
        return existing

    private_pem, public_raw = generate_key_pair()
    await set_settings_map(
        db,
        {VAPID_PRIVATE_SETTING: private_pem, VAPID_PUBLIC_SETTING: public_raw},
    )
    logger.info("[PUSH] Generated this instance's signing key pair")
    subject = await get_setting(db, VAPID_SUBJECT_SETTING)
    return VapidKeys(
        private_pem=private_pem, public_raw=public_raw, subject=_subject(subject)
    )
