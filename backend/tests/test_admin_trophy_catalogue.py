"""Admin debug: the catalogue of the trophies, their holders and the progress of one member."""
from contextlib import contextmanager
from datetime import UTC, datetime

import pytest
from sqlalchemy import event

from models.portal.achievement import UserAchievement
from models.user import User
from services.portal.achievement_defs import ACHIEVEMENT_DEFS
from services.portal.achievements import seed_achievements
from services.portal.achievements_required import (
    master_thresholds,
    required_trophies,
)
from services.portal.admin_users_constants import SOURCE_LOCAL
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token

CATALOGUE = "/api/portal/admin/debug/achievements"
FILM_FAN, SECRET = "movie_buff_2", "secret_halloween"
MONDAY, TUESDAY = datetime(2026, 3, 9, 20, tzinfo=UTC), datetime(2026, 3, 10, 20, tzinfo=UTC)


def _holders(achievement_id: str) -> str:
    return f"{CATALOGUE}/{achievement_id}/holders"


def _progress(user_id: int) -> str:
    return f"/api/portal/admin/debug/users/{user_id}/achievements"


def _signs_in(client, user: User) -> None:
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))


async def _admin(client, db_session) -> User:
    """A local account, as on a real instance: it plays no part in the percentages."""
    admin, profile = await make_portal_user(db_session, username="admin", role="admin", emby_user_id=None)
    profile.source = SOURCE_LOCAL
    await db_session.commit()
    _signs_in(client, admin)
    return admin


async def _hold(db_session, user: User, achievement_id: str = FILM_FAN, *, at: datetime = MONDAY, **fields) -> None:
    fields = {"progress": 30, "unlocked": True, "unlocked_at": at} | fields
    db_session.add(UserAchievement(user_id=user.id, achievement_id=achievement_id, **fields))
    await db_session.commit()


@pytest.fixture(autouse=True)
async def trophies(db_session):
    await seed_achievements(db_session)


@pytest.fixture
def queries(db_session):
    """Counts what is asked of the database inside the block."""
    engine, asked = db_session.bind.sync_engine, []

    def note(_conn, _cursor, statement, *_):
        asked.append(statement)

    @contextmanager
    def count():
        asked.clear()
        event.listen(engine, "before_cursor_execute", note)
        try:
            yield asked
        finally:
            event.remove(engine, "before_cursor_execute", note)

    return count


async def test_the_catalogue_tells_everything_of_every_trophy(client, db_session):
    await _admin(client, db_session)
    alice, _ = await make_portal_user(db_session, username="alice")
    for name in ("bob", "carol", "dave"):
        await make_portal_user(db_session, username=name)
    await _hold(db_session, alice)

    body = (await client.get(CATALOGUE)).json()

    assert body["players"] == 4
    assert body["finished_means"] == {"reached": 85, "watched": 75, "days": 30}
    items = {item["id"]: item for item in body["items"]}
    assert len(items) == len(ACHIEVEMENT_DEFS) == len(body["items"])
    assert items[FILM_FAN] == {
        "id": FILM_FAN, "name_key": "portal.achievements.movieBuff",
        "description_key": "portal.achievements.movieBuff_desc", "icon": "Film", "category": "watching",
        "secondary_category": None, "tier": 2, "tiers": 5, "rarity": "uncommon", "secret": False, "threshold": 30, "xp_reward": 50,
        "title_reward": None, "holders": 1, "rarity_pct": 25,
        "how_to": {"rule": "watch_movies", "values": {}}, "forgets_series": False,
    }
    assert items["movie_buff_5"]["title_reward"] == "portal.titles.projectionist"
    assert items["completionist_1"]["forgets_series"] is items["season_binge_1"]["forgets_series"] is True
    assert items[SECRET]["secret"] is True
    assert (items[SECRET]["tier"], items[SECRET]["tiers"]) == (3, 1)
    assert items[SECRET]["secondary_category"] == "special"
    assert items[SECRET]["how_to"] == {"rule": SECRET, "values": {"day": "10-31"}}


async def test_the_holders_come_with_their_names_and_dates(client, db_session):
    admin = await _admin(client, db_session)
    alice, _ = await make_portal_user(db_session, username="alice.login", display_name="Alice")
    bob, bobs = await make_portal_user(db_session, username="bob.login", display_name="Bob")
    carol, carols = await make_portal_user(db_session, username="carol", display_name="Carol")
    dave, _ = await make_portal_user(db_session, username="dave")
    await _hold(db_session, alice)
    await _hold(db_session, bob, at=TUESDAY)
    await _hold(db_session, admin, unlocked_at=None)  # a gift older than its date
    await _hold(db_session, carol)
    await _hold(db_session, dave, unlocked=False, unlocked_at=None, progress=12)
    bob.is_active = bobs.account_active = False  # deactivated: keeps it
    carol.is_active, carols.deleted_at = False, TUESDAY  # deleted, as on the page of the users
    await db_session.commit()

    resp = await client.get(_holders(FILM_FAN))

    assert resp.status_code == 200, resp.text
    assert resp.json()["items"] == [
        {
            "user_id": bob.id, "username": "bob.login", "display_name": "Bob",
            "unlocked_at": TUESDAY.isoformat(), "counted": False,
        },
        {
            "user_id": alice.id, "username": "alice.login", "display_name": "Alice",
            "unlocked_at": MONDAY.isoformat(), "counted": True,
        },
        {"user_id": admin.id, "username": "admin", "display_name": "admin", "unlocked_at": None, "counted": False},
    ]
    assert (await client.get(_holders(SECRET))).json() == {"items": []}


async def test_the_progress_of_a_member_covers_every_trophy(client, db_session):
    await _admin(client, db_session)
    alice, profile = await make_portal_user(db_session, username="alice")
    await make_portal_user(db_session, username="bob")
    profile.xp, profile.level = 350, 2
    await _hold(db_session, alice, "movie_buff_1", progress=4)  # given, or its threshold has moved since
    await _hold(db_session, alice, unlocked=False, unlocked_at=None, progress=12)
    await _hold(db_session, alice, "movie_buff_3", unlocked=False, unlocked_at=None, progress=80)

    body = (await client.get(_progress(alice.id))).json()

    assert (body["xp"], body["level"], body["earns"]) == (350, 2, True)
    items = {item["id"]: item for item in body["items"]}
    assert len(items) == len(ACHIEVEMENT_DEFS)
    assert items["movie_buff_1"] == {
        "id": "movie_buff_1", "unlocked": True, "unlocked_at": MONDAY.isoformat(), "progress": 10, "threshold": 10,
    }
    assert items[FILM_FAN] == {
        "id": FILM_FAN, "unlocked": False, "unlocked_at": None, "progress": 12, "threshold": 30,
    }
    assert items["movie_buff_3"]["progress"] == items["movie_buff_3"]["threshold"] == 75
    assert items[SECRET]["progress"] == 0
    master = "meta_master_special"
    assert items[master]["threshold"] == master_thresholds(required_trophies(alone=True))[master]


async def test_an_account_without_a_profile_starts_from_nothing(client, db_session):
    await _admin(client, db_session)
    bob = User(username="bob", hashed_password="x", is_active=True, must_change_password=False)
    db_session.add(bob)
    await db_session.commit()
    await _hold(db_session, bob)

    body = (await client.get(_progress(bob.id))).json()
    assert (body["xp"], body["level"], body["earns"]) == (0, 1, False)
    holder = (await client.get(_holders(FILM_FAN))).json()["items"][0]
    assert (holder["display_name"], holder["counted"]) == ("bob", False)


async def test_what_does_not_exist_is_not_found(client, db_session):
    await _admin(client, db_session)
    for url, code in ((_holders("test_trophy"), "achievement_not_found"), (_progress(99999), "user_not_found")):
        resp = await client.get(url)
        assert (resp.status_code, resp.json()["detail"]) == (404, code)


async def test_only_an_administrator_reads_them(client, db_session):
    member, _ = await make_portal_user(db_session, username="alice")
    moderator, _ = await make_portal_user(db_session, username="bob", role="moderator")
    urls = (CATALOGUE, _holders(FILM_FAN), _progress(member.id))
    for url in urls:
        assert (await client.get(url)).status_code == 401, url
    for user in (member, moderator):
        _signs_in(client, user)
        for url in urls:
            resp = await client.get(url)
            assert (resp.status_code, resp.json()["detail"]) == (403, "admin_required"), url


async def test_more_members_ask_nothing_more_of_the_database(client, db_session, queries):
    await _admin(client, db_session)
    alice, _ = await make_portal_user(db_session, username="alice")
    await _hold(db_session, alice)
    urls = (CATALOGUE, _holders(FILM_FAN), _progress(alice.id))
    await client.get(CATALOGUE)  # the first call of a session also stamps the visit

    async def asked() -> list[int]:
        counts = []
        for url in urls:
            with queries() as statements:
                assert (await client.get(url)).status_code == 200
            counts.append(len(statements))
        return counts

    for_one = await asked()
    for n in range(20):
        member, _ = await make_portal_user(db_session, username=f"member-{n}")
        await _hold(db_session, member)
    assert await asked() == for_one
    assert len((await client.get(_holders(FILM_FAN))).json()["items"]) == 21
