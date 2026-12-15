"""Settings keys, limits and delivery outcomes of the push chain.

Centralised so the service layer, the API layer and the tests never hand-write
them, and so the key names sit in one reviewed place rather than inline in the
code that reads them.
"""
from typing import Final

__all__ = [
    "VAPID_PUBLIC_SETTING",
    "VAPID_PRIVATE_SETTING",
    "VAPID_SUBJECT_SETTING",
    "PUSH_ENABLED_SETTING",
    "RECORD_SIZE",
    "MAX_PAYLOAD_BYTES",
    "VAPID_TOKEN_TTL_SECONDS",
    "PUSH_TTL_SECONDS",
    "SEND_TIMEOUT_SECONDS",
    "SENT",
    "GONE",
    "RETRY",
    "FAILED",
]

# The private half ends with ``.secret`` so the settings layer encrypts it at
# rest on its own (core.encryption.is_sensitive_key). The public half is handed
# to every browser, so it stays in clear.
VAPID_PUBLIC_SETTING: Final[str] = "portal.push.vapid_public"
VAPID_PRIVATE_SETTING: Final[str] = "portal.push.vapid_private.secret"
VAPID_SUBJECT_SETTING: Final[str] = "portal.push.subject"
# The instance-wide switch, read before every send. Its default and its admin
# control live with the other portal settings (services.portal.admin_settings).
PUSH_ENABLED_SETTING: Final[str] = "portal.push.enabled"

# RFC 8188 record size. One record carries the whole payload: a push service is
# free to refuse more than 4096 bytes of body, and every browser accepts it.
RECORD_SIZE: Final[int] = 4096
# The aes128gcm header rides inside the record as well: the 16-byte salt, the
# record size, the key length and the 65-byte ephemeral key.
_HEADER_BYTES: Final[int] = 16 + 4 + 1 + 65
# What the message itself may weigh, once the header, the 16-byte GCM tag and
# the one-byte record delimiter have taken their share.
MAX_PAYLOAD_BYTES: Final[int] = RECORD_SIZE - _HEADER_BYTES - 16 - 1

# RFC 8292 caps the token at 24 h; half of that leaves room for a clock skew
# without re-signing on every send.
VAPID_TOKEN_TTL_SECONDS: Final[int] = 12 * 3600
# How long a push service keeps the message for a device that is offline.
PUSH_TTL_SECONDS: Final[int] = 24 * 3600
SEND_TIMEOUT_SECONDS: Final[float] = 10.0

# What one delivery came to. ``GONE`` means the device unsubscribed or the
# browser was uninstalled: its row is dropped. ``RETRY`` is a temporary refusal.
SENT: Final[str] = "sent"
GONE: Final[str] = "gone"
RETRY: Final[str] = "retry"
FAILED: Final[str] = "failed"
