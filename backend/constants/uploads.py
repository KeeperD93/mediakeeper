"""How big what the server receives may be."""
from typing import Final

_MIB: Final[int] = 1024 * 1024

# Well above what any page sends, a file aside.
MAX_BODY_BYTES: Final[int] = 5 * _MIB
# What is checked field by field before anybody is signed in.
OPEN_ROUTE_BODY_BYTES: Final[int] = 64 * 1024
# Open to all: each of them says itself how little it takes.
OPEN_PATHS: Final[frozenset[str]] = frozenset({
    "/api/auth/login",
    "/api/auth/logout",
    "/api/auth/portal-login",
    "/api/csp-violation-report",
})
# What comes around a file in a form: its name, its type, the other fields.
FORM_MARGIN_BYTES: Final[int] = _MIB
MAX_STATS_IMPORT_BYTES: Final[int] = 200 * _MIB

# Files of hundreds of megabytes, for the administrators.
LARGE_UPLOAD_PATHS: Final[frozenset[str]] = frozenset({
    "/api/backup/upload-restore",
    "/api/backup/upload-restore-json",
    "/api/stats/import/jellystats",
})
