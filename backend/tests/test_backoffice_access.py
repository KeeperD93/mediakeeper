"""The backoffice gate exposed to the portal payload.

``has_backoffice_access`` decides whether the portal shows the Dashboard
shortcut. It reads the stored hash through a memoised check, because the
bcrypt behind it used to run on the event loop on every portal load.
"""
import pytest

from core import security
from core.security import (
    EXTERNAL_AUTH_PASSWORD_SENTINEL,
    has_backoffice_access,
    hash_password,
    is_external_auth_only_password,
)

LISTED = "admin"


@pytest.fixture(autouse=True)
def _clear_cache():
    """A memoised answer must not cross test boundaries."""
    security._sentinel_password_cached.cache_clear()
    yield
    security._sentinel_password_cached.cache_clear()


@pytest.fixture
def local_hash():
    return hash_password("TestPassword123!")


@pytest.fixture
def sentinel_hash():
    return hash_password(EXTERNAL_AUTH_PASSWORD_SENTINEL)


def _counting_verify(counter):
    real = security.verify_password

    def verify(plain, hashed):
        counter.append(hashed)
        return real(plain, hashed)

    return verify


def test_a_listed_active_account_with_its_own_password_gets_in(local_hash):
    assert has_backoffice_access(LISTED, local_hash, is_active=True) is True


@pytest.mark.parametrize("username, is_active", [
    (LISTED, False),      # suspended
    ("member", True),     # not listed in MK_ADMIN_USERS
    (None, True),         # no session
])
def test_anyone_else_is_turned_down(username, is_active, local_hash):
    assert has_backoffice_access(username, local_hash, is_active=is_active) is False


def test_an_imported_account_has_no_local_password_to_sign_in_with(sentinel_hash):
    assert has_backoffice_access(LISTED, sentinel_hash, is_active=True) is False


def test_no_stored_hash_spends_no_bcrypt_at_all(monkeypatch):
    """An empty hash cannot be the sentinel, so the gate answers on the listing
    alone — the real password check belongs to the sign-in route."""
    seen = []
    monkeypatch.setattr(security, "verify_password", _counting_verify(seen))

    assert has_backoffice_access(LISTED, None, is_active=True) is True
    assert seen == []


def test_the_same_hash_is_only_checked_once(monkeypatch, local_hash):
    seen = []
    monkeypatch.setattr(security, "verify_password", _counting_verify(seen))

    for _ in range(3):
        assert has_backoffice_access(LISTED, local_hash, is_active=True) is True

    assert seen == [local_hash]


def test_a_changed_password_is_checked_again(monkeypatch, local_hash):
    """A new password is a new hash, so no answer can go stale."""
    seen = []
    monkeypatch.setattr(security, "verify_password", _counting_verify(seen))
    renewed = hash_password("AnotherPassword123!")

    has_backoffice_access(LISTED, local_hash, is_active=True)
    has_backoffice_access(LISTED, renewed, is_active=True)

    assert seen == [local_hash, renewed]


def test_the_sign_in_check_itself_stays_unmemoised(monkeypatch, local_hash):
    """The sign-in path spends the same bcrypt time on every listed name,
    existing account or not; a memoised answer would shorten the second try.
    """
    seen = []
    monkeypatch.setattr(security, "verify_password", _counting_verify(seen))

    is_external_auth_only_password(local_hash)
    is_external_auth_only_password(local_hash)

    assert seen == [local_hash, local_hash]
