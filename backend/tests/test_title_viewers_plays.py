"""Whose play it is, under which name, and which plays belong to a film held under several ids."""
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
    await play(db_session, "alice")
    await _close(db_session, "alice")

    assert list(await film_viewers(db_session)) == ["alice"]


async def test_a_closed_account_leaves_a_shared_id_to_the_live_one(db_session):
    await index(db_session, "film-1")
    await make_portal_user(db_session, username="old", emby_user_id="shared")
    await make_portal_user(db_session, username="new", emby_user_id="shared")
    await play(db_session, "old", emby_id="shared")
    await play(db_session, "new", emby_id="shared", days=1)
    await _close(db_session, "old")

    found = await film_viewers(db_session)
    assert {name: v["launches"] for name, v in found.items()} == {"new": 2}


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


async def test_two_versions_and_a_recreated_film_are_one_title(db_session):
    await index(db_session, "film-new", "film-4k")
    await make_portal_user(db_session, username="alice")
    for days, item in enumerate(("film-dropped", "film-new", "film-4k")):
        await play(db_session, "alice", item=item, days=days)

    alice = (await film_viewers(db_session))["alice"]
    assert (alice["completions"], alice["launches"], alice["watched_seconds"]) == (3, 3, 18000)


async def test_a_namesake_keeps_its_own_plays(db_session):
    await index(db_session, "film-1")
    await index(db_session, "remake", tmdb_id=54321)
    await make_portal_user(db_session, username="alice")
    await play(db_session, "alice", item="film-1")
    await play(db_session, "alice", item="remake", days=1)
    await play(db_session, "alice", item="film-dropped", days=2)  # of either: nobody can tell

    assert (await film_viewers(db_session))["alice"]["launches"] == 1


async def test_a_film_once_mistaken_for_this_one_stays_out(db_session):
    """The media server named it wrongly at the time, and knows better since."""
    await index(db_session, "film-1")
    await index(db_session, "mistaken", tmdb_id=1, title="Other Movie")
    await make_portal_user(db_session, username="alice")
    await play(db_session, "alice", item="film-1")
    await play(db_session, "alice", item="mistaken", item_name="Test Movie", days=1)

    assert (await film_viewers(db_session))["alice"]["launches"] == 1


async def test_an_episode_of_a_series_bearing_the_name_stays_out(db_session):
    await index(db_session, "film-1")
    await index(db_session, "series-item", tmdb_id=1, media_type="tv", title="Test Movie")
    await make_portal_user(db_session, username="alice")
    await play(db_session, "alice", item="film-1")
    await play(db_session, "alice", item="episode-1", item_type="Episode", series_name="Test Movie", days=1)

    assert (await film_viewers(db_session))["alice"]["launches"] == 1


async def test_a_title_the_library_does_not_hold_has_no_viewer(db_session):
    assert await get_title_viewers(db_session, "movie", FILM_ID, "fr") == {"viewers": [], "episodes_available": None}
