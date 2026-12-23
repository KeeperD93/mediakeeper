"""The cookie an account gets by signing in, without going through the sign-in."""
import secrets
import time
from typing import Any

from sqlalchemy import event

from core.security import sign_token
from models.user import User

_ids: dict[str, int] = {}


@event.listens_for(User, "after_insert")
def _numbered(_mapper, _connection, user: User) -> None:
    """A test often only knows its accounts by their name, and a token carries their number."""
    _ids[user.username] = user.id


def session_claims(username: str, scope: str, *, lasts: float = 3600, **claims: Any) -> dict[str, Any]:
    """What the token of the last account made under this name says, or of nobody's.
    ``claims``: what it says otherwise."""
    now = time.time()
    return {
        "sub": username, "scope": scope, "uid": _ids.get(username, 0), "sid": secrets.token_urlsafe(16),
        "iat": now, "remember": False, "exp": int(now + lasts), **claims,
    }


def session_token(username: str, scope: str, *, without: str | None = None, **claims: Any) -> str:
    """``without``: a claim every token carries, left out of this one."""
    said = session_claims(username, scope, **claims)
    return sign_token({name: value for name, value in said.items() if name != without})
