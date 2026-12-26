"""Send runtime alerts to a Discord webhook with in-memory debounce.

Design notes:

- The webhook URL is read from ``MK_DISCORD_ALERT_WEBHOOK`` at every send.
  When the variable is unset (or empty), :func:`send_alert` returns
  silently — the feature is fully opt-in.
- A small in-memory dict tracks the last send timestamp per alert type
  and subject (the task, the loop) and suppresses duplicates inside the
  debounce window.
- What is tried again and again (:func:`alert_outage`) is announced once
  per outage, not once per try.
- State is lost on restart, which is acceptable: a restart is itself a
  strong signal, and one more alert then says the outage outlived it.
- Failures of the webhook itself (timeout, HTTP error, exception) are
  logged and swallowed. We never re-trigger an alert from inside
  the alert path, otherwise a flapping webhook would create an infinite
  loop.
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from collections.abc import Iterable
from typing import Any

from services.discord import send_discord_webhook

from .events import AlertType
from .payload import build_alert_payload

logger = logging.getLogger("mediakeeper.monitoring")

ENV_WEBHOOK_VAR = "MK_DISCORD_ALERT_WEBHOOK"
DEBOUNCE_WINDOW_SEC = 30 * 60
HTTP_TIMEOUT_SEC = 5.0

_last_sent: dict[tuple[AlertType, str], float] = {}
_announced: set[tuple[AlertType, str]] = set()  # the outages under way
_lock = asyncio.Lock()


def _now() -> float:
    return time.monotonic()


def reset_debounce_state() -> None:
    """Clear the in-memory state. Tests only."""
    _last_sent.clear()
    _announced.clear()


async def alert_outage(alert_type: AlertType, subject: str, context: dict[str, Any] | None = None) -> None:
    """To be called at each failure of ``subject``: one alert per outage, however many tries
    fail. The network can be what is down: each try sends it again until one gets through."""
    await alert_outages(alert_type, [subject], context)


async def alert_outages(
    alert_type: AlertType, subjects: Iterable[str], context: dict[str, Any] | None = None,
) -> None:
    """``alert_outage`` for what failed together, often for one reason: a single alert, unless
    each of them was announced already."""
    new = [subject for subject in subjects if (alert_type, subject) not in _announced]
    named = ", ".join(new)
    try:
        if new and await send_alert(alert_type, context, subject=named):
            _announced.update((alert_type, subject) for subject in new)
    except Exception:  # an alert is never worth what it is about
        logger.exception("[monitoring] %s not announced for %s", alert_type.value, named)


def outage_over(alert_type: AlertType, subject: str) -> None:
    """``subject`` works again: its next failure is another outage."""
    _announced.discard((alert_type, subject))


async def send_alert(
    alert_type: AlertType,
    context: dict[str, Any] | None = None,
    *,
    subject: str = "",
    version: str | None = None,
) -> bool:
    """Push a runtime alert to the configured webhook. ``subject`` tells apart what the
    same type of alert can be about: the silence of one never covers another.

    Returns ``True`` if the payload was actually sent, ``False`` if the
    call was a no-op (webhook not configured, debounce hit) or if the
    HTTP delivery failed. Never raises.
    """
    webhook_url = os.getenv(ENV_WEBHOOK_VAR, "").strip()
    if not webhook_url:
        return False

    async with _lock:
        last = _last_sent.get((alert_type, subject))
        now = _now()
        if last is not None and (now - last) < DEBOUNCE_WINDOW_SEC:
            return False
        _last_sent[alert_type, subject] = now

    if version is None:
        try:
            from api.changelog import APP_VERSION

            version = APP_VERSION
        except Exception:
            version = "unknown"

    payload = build_alert_payload(alert_type, context, version)

    try:
        sent = await asyncio.wait_for(
            send_discord_webhook(webhook_url, payload),
            timeout=HTTP_TIMEOUT_SEC,
        )
    except Exception as exc:
        logger.warning("[monitoring] webhook delivery failed for %s: %s", alert_type.value, exc)
        return False

    if not sent:
        logger.warning("[monitoring] webhook rejected delivery for %s", alert_type.value)
    return bool(sent)
