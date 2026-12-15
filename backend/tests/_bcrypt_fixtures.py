"""Cheap password hashing for the suite, production code untouched.

Cost 12 takes about a quarter of a second a hash, and the suite hashes or signs
in hundreds of times. Tests hash at the cheapest cost bcrypt accepts; a verify
reads its cost from the hash it checks, so logins get cheap with it. Both sides
are pinned by ``test_password_bcrypt5``: the cost production asks for, and the
fact that the suite still gets the cheap one.
"""
import bcrypt
import pytest

_REAL_GENSALT = bcrypt.gensalt
TEST_BCRYPT_ROUNDS = 4


@pytest.fixture(scope="session", autouse=True)
def _cheap_bcrypt():
    """Hash at the cheapest cost for the whole run."""
    def gensalt(rounds: int = 12, prefix: bytes = b"2b") -> bytes:
        return _REAL_GENSALT(rounds=TEST_BCRYPT_ROUNDS, prefix=prefix)

    bcrypt.gensalt = gensalt
    try:
        yield
    finally:
        bcrypt.gensalt = _REAL_GENSALT


@pytest.fixture
def real_gensalt():
    """The untouched ``bcrypt.gensalt``, to read the cost production asks for."""
    return _REAL_GENSALT
