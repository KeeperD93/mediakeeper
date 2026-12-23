"""Login-security marker, block timings, sign-in refusal codes and the security
dashboard API's error codes, shared by the sign-in and password-change routes, the
rate-limit keys, the CSP report log and the dashboard."""
from typing import Final

__all__ = [
    "UNKNOWN_CLIENT_IP",
    "SIGN_IN_SCOPES",
    "ALL_SCOPES",
    "FAIL_WINDOW_SECONDS",
    "TEMP_BLOCK_SECONDS",
    "LOGIN_BLOCKED",
    "LOGIN_RATE_LIMITED",
    "INVALID_CREDENTIALS",
    "ACCOUNT_DISABLED",
    "ACCOUNT_NOT_LINKED",
    "MEDIA_SERVER_NOT_CONFIGURED",
    "MEDIA_SERVER_UNREACHABLE",
    "SELF_BLOCK_FORBIDDEN",
    "INVALID_SCOPE",
    "BLOCK_REQUIRES_IP_OR_USERNAME",
    "INVALID_IP",
]

#: Stands in for a client IP that cannot be read: stored and matched like an
#: address by the sign-in and password-change routes, and a single shared
#: rate-limit bucket.
UNKNOWN_CLIENT_IP: Final[str] = "unknown"

#: The two doors a person signs in through, as the attempts log names them. The
#: third scope it holds is a password change, made by someone already in.
SIGN_IN_SCOPES: Final[tuple[str, ...]] = ("admin", "portal")
#: What a block names to hold on every one of them.
ALL_SCOPES: Final[str] = "all"

#: How long a failed attempt counts, and how long the automatic block it can set lasts.
FAIL_WINDOW_SECONDS: Final[int] = 300
TEMP_BLOCK_SECONDS: Final[int] = 600

#: Sign-in refusals that come with a wait, read by the sign-in page: a block in
#: force, and the per-minute limit on the two sign-in routes.
LOGIN_BLOCKED: Final[str] = "login_blocked"
LOGIN_RATE_LIMITED: Final[str] = "login_rate_limited"

#: Other sign-in refusals. Only a wrong password counts as a failure: an account that
#: is inactive, or linked to somebody else on the media server, is told so once the
#: password is accepted, and a media server that cannot judge it leaves nothing to count.
INVALID_CREDENTIALS: Final[str] = "invalid_credentials"
ACCOUNT_DISABLED: Final[str] = "account_disabled"
ACCOUNT_NOT_LINKED: Final[str] = "account_not_linked"
MEDIA_SERVER_NOT_CONFIGURED: Final[str] = "media_server_not_configured"
MEDIA_SERVER_UNREACHABLE: Final[str] = "media_server_unreachable"

#: Error codes of the security dashboard API (manual blocks, attempts filter).
SELF_BLOCK_FORBIDDEN: Final[str] = "self_block_forbidden"
INVALID_SCOPE: Final[str] = "invalid_scope"
BLOCK_REQUIRES_IP_OR_USERNAME: Final[str] = "block_requires_ip_or_username"
INVALID_IP: Final[str] = "invalid_ip"
