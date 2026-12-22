"""Whose play it is, and under which name: nobody rather than the wrong person."""
import json

import pytest
from sqlalchemy import select

from models.playback_stats import PlaybackSession
from models.portal.profile import UserProfile
from models.user import User
from services.portal.playback_owner import played_by
from services.portal.title_viewers import get_title_viewers
from tests._gdpr_erased_helpers import purged
from tests._portal_profile_helpers import make_portal_user
from tests._title_viewers_helpers import FILM_ID, film_viewers, index, play

pytestmark = pytest.mark.asyncio


async def test_the_public_name_is_shown_and_never_the_sign_in_one(db_session):
    await index(db_session, "film-1")
    await make_portal_user(db_session, username="alice-login", display_name="alice-login", must_set=True)
    await make_portal_user(db_session, username="boss-login", display_name="Boss", role="admin")
    for login in ("alice-login", "boss-login"):
        await play(db_session, login)

    answer = await get_title_viewers(db_session, "movie", FILM_ID, "en")

    assert "-login" not in json.dumps(answer)
    assert [v["badge"] for v in sorted(answer["viewers"], key=lambda v: v["display_name"] == "Boss")] == [None, "admin"]


async def test_every_play_goes_to_the_account_the_shared_rule_names(db_session):
    """One query for everybody reads what the rule reads account by account."""
    await index(db_session, "film-1")
    await make_portal_user(db_session, username="alice", emby_user_id="shared")
    await make_portal_user(db_session, username="Bob", emby_user_id="shared")
    await make_portal_user(db_session, username="carol", emby_user_id="emby-before-reinstall")
    await make_portal_user(db_session, username="dave", emby_user_id="emby-dave")
    await make_portal_user(db_session, username="erin", emby_user_id=None)
    for days, (name, emby_id) in enumerate([
        ("alice", "shared"), ("BOB", "shared"), ("stranger", "shared"), ("carol", "emby-new"),
        ("renamed", "emby-dave"), ("alice", "emby-dave"), ("erin", "emby-erin"), ("nobody", "emby-nobody"),
    ]):
        await play(db_session, name, emby_id=emby_id, days=days)

    accounts = (await db_session.execute(
        select(User.username, UserProfile.emby_user_id).join(UserProfile, UserProfile.user_id == User.id)
    )).all()
    alone = {}
    for login, emby_id in accounts:
        rows = await db_session.execute(select(PlaybackSession.id).where(played_by(PlaybackSession, emby_id, login)))
        alone[login] = len(rows.all())

    assert {name: v["launches"] for name, v in (await film_viewers(db_session)).items()} == alone == {
        "alice": 1, "Bob": 1, "carol": 1, "dave": 2, "erin": 1,
    }


async def _close(db, username: str, **columns) -> None:
    user = (await db.execute(select(User).where(User.username == username))).scalar_one()
    user.is_active = False
    profile = (await db.execute(select(UserProfile).where(UserProfile.user_id == user.id))).scalar_one()
    for name, value in columns.items():
        setattr(profile, name, value)
    await db.commit()


async def test_a_member_whose_access_ended_did_watch_it(db_session):
    await index(db_session, "film-1")
    await make_portal_user(db_session, username="alice")
    for days, name in enumerate(("alice", "renamed")):
        await play(db_session, name, emby_id="emby-alice", days=days)
    await _close(db_session, "alice")

    assert {name: v["launches"] for name, v in (await film_viewers(db_session)).items()} == {"alice": 2}


@pytest.mark.parametrize(("closed", "name", "shown"), [
    # Between closed accounts, only the name on the play tells.
    (("paul", "lea"), "lea", ["lea"]),
    (("paul", "lea"), "stranger", []),
    # The live one holds the id, whatever name is on it: a member renamed on the media server.
    (("lea",), "paul", ["paul"]),
    (("lea",), "renamed", ["paul"]),
    (("lea",), "lea", ["paul"]),
])
async def test_two_accounts_on_one_media_server_id(db_session, closed, name, shown):
    await index(db_session, "film-1")
    for username in ("paul", "lea"):
        await make_portal_user(db_session, username=username, emby_user_id="shared")
    await play(db_session, name, emby_id="shared")
    for username in closed:
        await _close(db_session, username)

    assert list(await film_viewers(db_session)) == shown


async def test_two_sign_in_names_that_only_differ_by_case_name_nobody(db_session):
    await index(db_session, "film-1")
    await make_portal_user(db_session, username="Alice", display_name="Alice 1", emby_user_id="shared")
    await make_portal_user(db_session, username="alice", display_name="Alice 2", emby_user_id="shared")
    await play(db_session, "alice", emby_id="shared")

    assert await film_viewers(db_session) == {}


async def test_an_empty_media_server_id_links_nobody(db_session):
    await index(db_session, "film-1")
    await make_portal_user(db_session, username="alice", emby_user_id="")
    for days, name in enumerate(("stranger", "alice")):
        row = await play(db_session, name, days=days)
        row.user_id = ""
    await db_session.commit()

    assert {name: v["launches"] for name, v in (await film_viewers(db_session)).items()} == {"alice": 1}


async def test_a_deleted_account_is_gone(db_session):
    await index(db_session, "film-1")
    await make_portal_user(db_session, username="alice")
    row = await play(db_session, "alice")
    await _close(db_session, "alice", deleted_at=row.started_at)

    assert await film_viewers(db_session) == {}


async def test_a_member_erased_at_their_request_is_gone(db_session):
    await index(db_session, "film-1")
    await play(db_session, "alice", emby_id="EMBY-ALICE")
    await purged(db_session, "alice")

    assert await film_viewers(db_session) == {}
    assert (await db_session.execute(select(PlaybackSession.id))).all()  # the play itself stays
