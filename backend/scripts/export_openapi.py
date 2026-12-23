"""Print the OpenAPI schema of the server, without starting it.

Read by the interface check of the addresses it calls
(``frontend/scripts/check-api-routes.mjs``).
"""
import contextlib
import json
import os
import secrets
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    # The application refuses to load without these two; nothing uses them here.
    os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://localhost/unused")
    os.environ.setdefault("JWT_SECRET_KEY", secrets.token_hex(32))
    sys.path.insert(0, str(BACKEND_ROOT))
    # Loading it writes logs, and the schema must be alone on the standard output.
    with contextlib.redirect_stdout(sys.stderr):
        from main import app

        schema = app.openapi()
    json.dump(schema, sys.stdout)


if __name__ == "__main__":
    main()
