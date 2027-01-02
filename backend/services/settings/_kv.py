"""Helpers CRUD : settings, user_preferences, watchlist_scans, notification_channels.

Sensitive keys (API keys, webhooks, passwords — see
``core.encryption.is_sensitive_key``) are encrypted with Fernet before being
stored and decrypted on read. Callers keep using plaintext — encryption is
transparent at this layer.
"""
import json
import zlib

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from constants.db_locks import LOCK_SETTING
from core.database import insert_into, lock_until_commit
from core.encryption import ENCRYPTED_PREFIX, decrypt_value, encrypt_value, is_sensitive_key
from models.notification_channels import NotificationChannel
from models.settings import Setting
from models.user_preferences import UserPreference
from models.watchlist_scans import WatchlistScan


def _without_blanks(key: str) -> str:
    """A key pasted with a space or a line break, which no key holds, is refused by every service."""
    return "".join(key.split())


def _decode(key: str, value: str) -> str:
    if not value:
        return ""
    if is_sensitive_key(key):
        value = decrypt_value(value)
    return _without_blanks(value) if key.endswith(".api_key") else value


def _encode(key: str, value: str) -> str:
    if key.endswith(".api_key"):
        value = _without_blanks(value or "")
    if not value:
        return ""
    if is_sensitive_key(key):
        return encrypt_value(value)
    return value


async def lock_setting(db: AsyncSession, key: str) -> None:
    """Before a value is read, changed, then written whole: of two changes at the same moment, the second waits
    for the first and keeps it. Held until the commit. No lock of its row: the first time, there is none."""
    await lock_until_commit(db, LOCK_SETTING, zlib.crc32(key.encode()) & 0x7FFFFFFF)


async def _add_row(db: AsyncSession, model, column, key: str, **values) -> None:
    """Write a key that was not there. Another first save may bring it meanwhile: this one is then written over it."""
    await db.execute(
        insert_into(db, model).values({column.key: key, **values}).on_conflict_do_update(index_elements=[column], set_=values)
    )


# settings (light config)
async def get_setting(db: AsyncSession, key: str) -> str:
    return (await get_settings_map(db, [key]))[key]


async def get_settings_map(db: AsyncSession, keys: list[str]) -> dict[str, str]:
    """Return several settings in a single query, as they are now: a row the session already
    holds would keep the value it had, even read again under a lock."""
    if not keys:
        return {}
    rows = await db.execute(select(Setting.key, Setting.value).where(Setting.key.in_(keys)))
    values = {key: _decode(key, value) for key, value in rows}
    return {key: values.get(key, "") for key in keys}


async def set_setting(db: AsyncSession, key: str, value: str, *, commit: bool = True):
    await set_settings_map(db, {key: value}, commit=commit)


async def set_settings_map(
    db: AsyncSession,
    values: dict[str, str],
    *,
    commit: bool = True,
) -> None:
    """Create/update several settings with a single commit."""
    if not values:
        return
    result = await db.execute(select(Setting).where(Setting.key.in_(list(values.keys()))))
    existing_rows = {row.key: row for row in result.scalars().all()}
    # In one order for all: two first saves of the same keys would otherwise each wait for the other.
    for key, value in sorted(values.items()):
        stored = _encode(key, value)
        row = existing_rows.get(key)
        if row:
            row.value = stored
        else:
            await _add_row(db, Setting, Setting.key, key, value=stored)
    if commit:
        await db.commit()
    else:
        await db.flush()


async def get_all_settings(
    db: AsyncSession,
    *,
    decrypt_sensitive: bool = False,
) -> dict:
    """Return every setting as a ``{key: value}`` mapping.

    Sensitive values stay encrypted by default (fail-safe): a caller that
    genuinely needs plaintext secrets must opt in with
    ``decrypt_sensitive=True``, so an accidental dump of the result cannot
    leak Fernet-decrypted API keys / passwords to an HTTP response.
    """
    result = await db.execute(select(Setting))
    rows = result.scalars().all()
    if decrypt_sensitive:
        return {r.key: _decode(r.key, r.value) for r in rows}
    return {r.key: r.value for r in rows}


async def encrypt_legacy_sensitive_values(
    db: AsyncSession,
    *,
    commit: bool = True,
) -> dict[str, int]:
    """Encrypt legacy cleartext secrets left by pre-Fernet installs."""
    settings_count = 0
    result = await db.execute(select(Setting))
    for row in result.scalars().all():
        if (
            row.value
            and is_sensitive_key(row.key)
            and not row.value.startswith(ENCRYPTED_PREFIX)
        ):
            row.value = encrypt_value(row.value)
            settings_count += 1

    # NotificationChannel.data is always sensitive (webhook URLs, tokens) —
    # encrypt unconditionally, unlike Settings rows which mix sensitivity.
    channels_count = 0
    result = await db.execute(select(NotificationChannel))
    for row in result.scalars().all():
        if row.data and not row.data.startswith(ENCRYPTED_PREFIX):
            row.data = encrypt_value(row.data)
            channels_count += 1

    if settings_count or channels_count:
        if commit:
            await db.commit()
        else:
            await db.flush()
    return {"settings": settings_count, "notification_channels": channels_count}


# user_preferences
async def get_user_preferences(
    db: AsyncSession, user_id: int, *, lock_row: bool = False,
) -> UserPreference | None:
    stmt = select(UserPreference).where(UserPreference.user_id == user_id)
    if lock_row:
        # FOR UPDATE serializes a read-merge-write of the JSON columns against a
        # concurrent save so neither write is lost. Ignored on SQLite. A missing
        # row cannot be locked, so it is created first.
        await _ensure_preferences_row(db, user_id)
        bind = db.get_bind()
        if bind is not None and bind.dialect.name != "sqlite":
            stmt = stmt.with_for_update()
    return (await db.execute(stmt)).scalar_one_or_none()


async def load_preferences(db: AsyncSession, user_id: int, *, lock_row: bool = False) -> dict:
    """What the account keeps in its preferences; nothing when they cannot be read."""
    row = await get_user_preferences(db, user_id, lock_row=lock_row)
    if not row or not row.preferences:
        return {}
    try:
        kept = json.loads(row.preferences)
    except ValueError:
        return {}
    return kept if isinstance(kept, dict) else {}


async def _ensure_preferences_row(db: AsyncSession, user_id: int) -> None:
    exists = (await db.execute(
        select(UserPreference.id).where(UserPreference.user_id == user_id)
    )).first()
    if exists:
        return
    try:
        async with db.begin_nested():
            db.add(UserPreference(user_id=user_id))
            await db.flush()
    except IntegrityError:  # noqa: S110 -- a concurrent first save created it: lock that one
        pass


async def get_portal_default_language(db: AsyncSession, default: str | None = None) -> str:
    """Instance-wide default portal language (settings key
    ``portal.default_language``). A NULL ``user_profiles.language`` inherits it.
    Falls back to ``default`` then ``MK_DEFAULT_LOCALE``."""
    from core.i18n import DEFAULT_LOCALE, normalize_locale
    raw = await get_setting(db, "portal.default_language")
    return normalize_locale(raw) or normalize_locale(default) or DEFAULT_LOCALE


async def upsert_user_preferences(
    db: AsyncSession,
    user_id: int,
    preferences: str | None = None,
    dashboard_layout: str | None = None,
    table_columns: str | None = None,
    *,
    commit: bool = True,
):
    row = await get_user_preferences(db, user_id)
    if row is None:
        row = UserPreference(user_id=user_id)
        try:
            async with db.begin_nested():
                db.add(row)
                await db.flush()
        except IntegrityError:
            # A concurrent first-save won the user_id unique race: the nested
            # rollback keeps the session usable and we adopt the winning row.
            row = await get_user_preferences(db, user_id)
            if row is None:
                raise
    if preferences is not None:
        row.preferences = preferences
    if dashboard_layout is not None:
        row.dashboard_layout = dashboard_layout
    if table_columns is not None:
        row.table_columns = table_columns
    if commit:
        await db.commit()
    else:
        await db.flush()
    return row


# watchlist_scans
async def get_watchlist_data(db: AsyncSession, scan_key: str) -> str:
    """As it is now: read after a lock, a row the session already holds would keep what it had."""
    return await db.scalar(select(WatchlistScan.data).where(WatchlistScan.scan_key == scan_key)) or ""


async def set_watchlist_data(db: AsyncSession, scan_key: str, data: str, *, commit: bool = True):
    row = await db.scalar(select(WatchlistScan).where(WatchlistScan.scan_key == scan_key))
    if row:
        row.data = data
    else:
        await _add_row(db, WatchlistScan, WatchlistScan.scan_key, scan_key, data=data)
    if commit:
        await db.commit()
    else:
        await db.flush()


# notification_channels
async def get_notification_channel(db: AsyncSession, channel_key: str) -> str:
    result = await db.execute(select(NotificationChannel).where(NotificationChannel.channel_key == channel_key))
    row = result.scalar_one_or_none()
    return decrypt_value(row.data) if row else ""


async def set_notification_channel(
    db: AsyncSession,
    channel_key: str,
    data: str,
    *,
    commit: bool = True,
):
    stored = encrypt_value(data)
    result = await db.execute(select(NotificationChannel).where(NotificationChannel.channel_key == channel_key))
    row = result.scalar_one_or_none()
    if row:
        row.data = stored
    else:
        await _add_row(db, NotificationChannel, NotificationChannel.channel_key, channel_key, data=stored)
    if commit:
        await db.commit()
    else:
        await db.flush()
