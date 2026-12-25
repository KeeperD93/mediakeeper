"""The language picked in the setup wizard is the one of the instance, members included."""
import pytest

from core import i18n
from services.settings import get_portal_default_language, set_setting


@pytest.mark.asyncio
@pytest.mark.parametrize("picked, already, given", [("en", None, "en"), ("fr", None, "fr"), ("en", "fr", "fr")])
async def test_the_wizard_gives_the_instance_its_language(authed_client, db_session, picked, already, given):
    if already:
        await set_setting(db_session, "portal.default_language", already)
    answer = await authed_client.post("/api/onboarding/complete", headers={"X-MK-Locale": picked})
    assert answer.status_code == 200
    assert await get_portal_default_language(db_session) == given


@pytest.mark.asyncio
async def test_the_language_of_the_compose_file_outlives_the_wizard(authed_client, db_session, monkeypatch):
    """Whoever installs can read another language than the members."""
    monkeypatch.setattr(i18n, "GIVEN_LOCALE", "en")
    monkeypatch.setattr(i18n, "DEFAULT_LOCALE", "en")
    answer = await authed_client.post("/api/onboarding/complete", headers={"X-MK-Locale": "fr"})
    assert answer.status_code == 200
    assert await get_portal_default_language(db_session) == "en"
