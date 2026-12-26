"""Sending one message to one device, and reading what the push service answers.

The address comes from the member's own browser, so it is validated like any
other outbound URL and the connect is DNS-pinned by the shared external client
(:mod:`core.safe_http`): a forged subscription cannot aim the server at a
private address.

Two helpers come from :mod:`core.webhooks`, generic despite living there: a
short non-secret id for the logs, and a capped wait on a Retry-After.
"""
import asyncio
import json
import logging
import time

import httpx

from constants.push import (
    FAILED,
    GONE,
    MAX_PAYLOAD_BYTES,
    PUSH_TTL_SECONDS,
    RETRY,
    SEND_TIMEOUT_SECONDS,
    SENT,
    TIMED_OUT,
)
from core.http_client import get_external_client
from core.log_text import failure
from core.url_safety import UnsafeOutboundURL, validate_outbound_url
from core.webhooks import parse_retry_after_header, webhook_log_id
from services.portal.push._crypto import (
    InvalidSubscription,
    encrypt_payload,
    vapid_authorization,
)
from services.portal.push._keys import VapidKeys

logger = logging.getLogger("mediakeeper.portal.push")

# What a push service answers when the device unsubscribed or the browser went
# away: its row is dropped rather than retried.
_GONE_STATUSES = frozenset({404, 410})
_OK_STATUSES = frozenset({200, 201, 202})

# When a push service last took a message from here, on the monotonic clock.
_last_taken = float("-inf")


def _serialize(payload: dict) -> bytes:
    """Compact UTF-8 JSON, the form the service worker reads."""
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _headers(endpoint: str, keys: VapidKeys, expires_in: int | None) -> dict[str, str]:
    # Normal urgency lets a sleeping phone take the message when it next wakes
    # up. One that would be dropped before the usual wait is over cannot wait.
    hurried = expires_in is not None and expires_in < PUSH_TTL_SECONDS
    return {
        "Authorization": vapid_authorization(
            endpoint,
            private_pem=keys.private_pem,
            public_raw=keys.public_raw,
            subject=keys.subject,
        ),
        "Content-Encoding": "aes128gcm",
        "Content-Type": "application/octet-stream",
        "TTL": str(expires_in if hurried else PUSH_TTL_SECONDS),
        "Urgency": "high" if hurried else "normal",
    }


async def send_to_device(
    endpoint: str,
    *,
    p256dh: str,
    auth: str,
    payload: dict,
    keys: VapidKeys,
    expires_in: int | None = None,
) -> str:
    """Deliver ``payload`` to one device, as one of the outcomes of
    :mod:`constants.push`.

    ``expires_in`` is for a message that means nothing past that many seconds:
    under a day, the push service drops it then, and hurries until then.

    No answer of a push service, and no key a browser handed over, raises here:
    the caller gets an outcome to act on. A broken instance key does raise, that
    being a configuration fault rather than a delivery.

    Lasts ``SEND_TIMEOUT_SECONDS`` at most, whatever is at the other end: the
    client's own timeout starts over at every byte, and a service that sends one
    now and then would never reach it. To be called with no database connection
    in hand.
    """
    log_id = webhook_log_id(endpoint)
    body = _serialize(payload)
    if len(body) > MAX_PAYLOAD_BYTES:
        # Shortening belongs to whoever writes the message, not here: cutting
        # JSON mid-string would hand the browser something it cannot read.
        logger.error(
            "[PUSH] Message of %d bytes is over the %d-byte limit for %s",
            len(body),
            MAX_PAYLOAD_BYTES,
            log_id,
        )
        return FAILED

    if not keys.subject:
        logger.error("[PUSH] No contact set and no portal origin: refusing to send")
        return FAILED

    started = time.monotonic()
    try:
        async with asyncio.timeout(SEND_TIMEOUT_SECONDS):
            try:
                await validate_outbound_url(endpoint)
            except UnsafeOutboundURL as exc:
                logger.warning("[PUSH] Refused the address of %s: %s", log_id, exc)
                return FAILED
            return await _seal_and_post(
                endpoint, body, p256dh=p256dh, auth=auth, keys=keys,
                expires_in=expires_in, log_id=log_id,
            )
    except TimeoutError:
        logger.warning("[PUSH] Gave up on %s after %.0f s", log_id, SEND_TIMEOUT_SECONDS)
        # Whatever it hung on, its name included, this may be our own network: only
        # another message going through meanwhile says that it is not.
        return TIMED_OUT if _last_taken > started else FAILED


async def _seal_and_post(
    endpoint: str, body: bytes, *, p256dh: str, auth: str, keys: VapidKeys,
    expires_in: int | None, log_id: str,
) -> str:
    try:
        sealed = encrypt_payload(body, p256dh=p256dh, auth=auth)
    except InvalidSubscription as exc:
        logger.warning("[PUSH] Unusable keys on %s: %s", log_id, exc)
        return GONE

    return await _post(endpoint, sealed, _headers(endpoint, keys, expires_in), log_id)


async def _post(endpoint: str, sealed: bytes, headers: dict[str, str], log_id: str) -> str:
    """One POST, retried once when the service asks us to wait."""
    outcome, wait = await _deliver_once(endpoint, sealed, headers, log_id)
    if outcome is not None:
        return outcome

    await asyncio.sleep(wait)
    outcome, _wait = await _deliver_once(endpoint, sealed, headers, log_id)
    # Asked to wait twice: left for the next pass rather than retried again.
    return RETRY if outcome is None else outcome


async def _deliver_once(
    endpoint: str, sealed: bytes, headers: dict[str, str], log_id: str
) -> tuple[str | None, float]:
    """One POST. Returns its outcome, or ``None`` and the wait when asked to retry."""
    global _last_taken
    try:
        # The status line is all that counts: the body is left unread, being of
        # any size, and no push service sends its sender elsewhere.
        async with get_external_client().stream(
            "POST", endpoint, content=sealed, headers=headers,
            # The clock of the whole send is the only one.
            timeout=None, follow_redirects=False,
        ) as res:
            status, retry_after = res.status_code, res.headers.get("Retry-After")
    except (httpx.HTTPError, httpx.InvalidURL, UnsafeOutboundURL) as exc:
        # What follows the host is all it takes to write to the device.
        said = failure(exc, hide=endpoint.split("/", 3)[-1])
        logger.warning("[PUSH] Could not reach %s: %s", log_id, said)
        return FAILED, 0.0

    if status in _OK_STATUSES:
        _last_taken = time.monotonic()
        return SENT, 0.0
    if status in _GONE_STATUSES:
        logger.info("[PUSH] %s is gone (%d)", log_id, status)
        return GONE, 0.0
    if status == 429:
        return None, parse_retry_after_header(retry_after)
    logger.warning("[PUSH] %s answered %d", log_id, status)
    return FAILED, 0.0
