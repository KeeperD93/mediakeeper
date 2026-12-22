"""Searching whom to invite: by the name the others see, never by the sign-in name.

A search that also matched the sign-in name, returned or not, would let a member find
out letter by letter who hides behind a pseudo.
"""
import pytest

from services.portal._pseudo_words import generate_pseudo
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token

SEARCH = "/api/portal/profiles/search/users"


@pytest.fixture
async def search(client, db_session):
    viewer, _ = await make_portal_user(db_session, username="alice")
    client.cookies.set(PORTAL_COOKIE, portal_token(viewer.username))

    async def _search(query: str, lang: str = "fr", **params) -> list[str]:
        r = await client.get(SEARCH, params={"q": query, **params}, headers={"x-mk-locale": lang})
        assert r.status_code == 200, r.text
        return [member["display_name"] for member in r.json()["items"]]

    return _search


async def test_a_chosen_name_is_found_and_the_sign_in_name_is_not(db_session, search):
    await make_portal_user(db_session, username="carol_login", display_name="Zoé la Rouge")

    assert await search("la rou") == ["Zoé la Rouge"]
    assert await search("carol") == []
    assert await search("login") == []


async def test_a_name_still_owed_is_found_by_its_generated_pseudo_only(db_session, search):
    # Provisioning copied the sign-in name into the profile: it is nobody's pseudo.
    member, _ = await make_portal_user(
        db_session, username="carol_login", display_name="carol_login", must_set=True,
    )
    french, english = (generate_pseudo(member.id, lang) for lang in ("fr", "en"))

    assert await search("carol") == []
    assert await search(french[:6]) == [french]
    # In the reader's language, as they see it everywhere else.
    assert await search(english, lang="en") == [english]
    assert await search(english, lang="fr") == ([english] if french == english else [])


@pytest.mark.parametrize("typed", ["zoe", "ZOÉ", "  zoé ", "Zoe\u0301"])
async def test_accents_case_and_spaces_do_not_hide_anyone(db_session, search, typed):
    await make_portal_user(db_session, username="carol_login", display_name="Zoé")

    assert await search(typed) == ["Zoé"]


@pytest.mark.parametrize("typed", ["%", "_", "\\", "o_e"])
async def test_a_wildcard_is_a_character_like_another(db_session, search, typed):
    await make_portal_user(db_session, username="carol_login", display_name="Zoé")

    assert await search(typed) == []


async def test_the_list_is_in_order_and_cut_after_the_match(db_session, search):
    for number, name in enumerate(["Max C", "Emma", "max b", "Max A"]):
        await make_portal_user(db_session, username=f"member{number}", display_name=name)

    assert await search("max", limit=2) == ["Max A", "max b"]
