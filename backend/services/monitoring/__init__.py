"""Runtime monitoring — webhook alerting on critical incidents."""
from .events import ALERT_COLORS, ALERT_TITLES, AlertType
from .payload import build_alert_payload
from .webhook import (
    DEBOUNCE_WINDOW_SEC,
    ENV_WEBHOOK_VAR,
    HTTP_TIMEOUT_SEC,
    alert_outage,
    alert_outages,
    outage_over,
    reset_debounce_state,
    send_alert,
)

__all__ = [
    "ALERT_COLORS",
    "ALERT_TITLES",
    "AlertType",
    "DEBOUNCE_WINDOW_SEC",
    "ENV_WEBHOOK_VAR",
    "HTTP_TIMEOUT_SEC",
    "alert_outage",
    "alert_outages",
    "build_alert_payload",
    "outage_over",
    "reset_debounce_state",
    "send_alert",
]
