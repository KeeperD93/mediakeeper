"""A bonus limited to libraries: only the titles watched in one of them earn it.

A watched title is matched to its library by the id kept on it, which a rename in
Emby leaves alone, so the bonus holds whatever the library is called afterwards.
A title recorded before the id was kept is matched by name instead, and a rename
does leave that one behind until the repair task stamps it. A title whose library
the collector never found earns nothing extra, and neither does an action outside
watching (a sign-in, a request, a trophy).
"""
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from models.playback_stats import LibraryCache
from models.portal.xp_boost import XpBoostEvent
from services.portal import xp_boost as svc
from services.portal.xp import grant_xp
from services.stats_collector.collect import pay_watch_xp
from tests._watch_xp_helpers import T, account, watch_rows, watched
from tests._watch_xp_recalc_helpers import plan

pytestmark = pytest.mark.asyncio

CHRISTMAS = "Christmas"
CHRISTMAS_ID = "lib-noel"
FILMS_ID = "lib-films"


async def _libraries(db) -> None:
    db.add_all([
        LibraryCache(lib_id=CHRISTMAS_ID, name=CHRISTMAS, collection_type="movies", count_movies=12),
        LibraryCache(lib_id=FILMS_ID, name="Films", collection_type="movies", count_movies=340),
    ])
    await db.commit()


async def _christmas_boost(
    db, *, libraries: Sequence[str] | None = (CHRISTMAS_ID,), around: datetime = T,
) -> None:
    """A ×2 bonus running over ``around``, limited to ``libraries`` unless None.

    ``around``: the moment the grant under test reads. Watch XP reads the instant
    the title counted as watched (``T``); a direct grant reads the present.
    """
    db.add(XpBoostEvent(
        name="Christmas Boost", multiplier=2.0,
        starts_at=around - timedelta(hours=1), ends_at=around + timedelta(hours=1),
        title_criteria={"libraries": list(libraries)} if libraries else None,
    ))
    await db.commit()


@pytest.mark.parametrize(("library", "xp"), [
    (CHRISTMAS, 80),  # watched in the library the bonus names
    ("Films", 40),    # watched in another library
    (None, 40),       # the collector never found the library
])
async def test_a_library_bonus_pays_only_the_titles_of_its_libraries(db_session, library, xp):
    await _libraries(db_session)
    await _christmas_boost(db_session)
    await account(db_session)

    await pay_watch_xp(db_session, [await watched(db_session, library=library)])

    assert [paid for _, _, paid in await watch_rows(db_session)] == [xp]


async def test_a_bonus_without_libraries_still_pays_every_title(db_session):
    await _libraries(db_session)
    await _christmas_boost(db_session, libraries=None)
    await account(db_session)

    await pay_watch_xp(db_session, [await watched(db_session, library="Films")])

    assert [paid for _, _, paid in await watch_rows(db_session)] == [80]


async def _rename_christmas(db, new_name: str = "Winter holidays") -> None:
    library = await db.scalar(select(LibraryCache).where(LibraryCache.lib_id == CHRISTMAS_ID))
    library.name = new_name
    await db.commit()


async def test_a_title_watched_after_a_rename_still_earns_the_bonus(db_session):
    """The admin's choice is an Emby id, which a rename leaves alone: a title
    watched once the library goes by its new name earns the bonus."""
    await _libraries(db_session)
    await _christmas_boost(db_session)
    await account(db_session)
    await _rename_christmas(db_session)

    await pay_watch_xp(db_session, [await watched(
        db_session, library="Winter holidays", library_id=CHRISTMAS_ID,
    )])

    assert [paid for _, _, paid in await watch_rows(db_session)] == [80]


async def test_a_title_watched_before_a_rename_keeps_the_bonus_by_its_id(db_session):
    """The title carries its library's id, which the rename leaves alone: paid
    after the rename (a catch-up, a recalculation), it still earns the bonus."""
    await _libraries(db_session)
    await _christmas_boost(db_session)
    await account(db_session)
    title = await watched(db_session, library=CHRISTMAS, library_id=CHRISTMAS_ID)
    await _rename_christmas(db_session)

    await pay_watch_xp(db_session, [title])

    assert [paid for _, _, paid in await watch_rows(db_session)] == [80]


async def test_a_title_recorded_before_the_id_was_kept_still_follows_the_name(db_session):
    """Remaining limit, pinned here: with no id, the name of its day is all there
    is, and the rename leaves it behind until the repair task stamps the row."""
    await _libraries(db_session)
    await _christmas_boost(db_session)
    await account(db_session)
    title = await watched(db_session, library=CHRISTMAS)  # no id: an older row
    await _rename_christmas(db_session)

    await pay_watch_xp(db_session, [title])

    assert [paid for _, _, paid in await watch_rows(db_session)] == [40]


async def test_a_library_bonus_leaves_the_other_actions_alone(db_session):
    """A request has no library: a bonus limited to some never pays it."""
    await _libraries(db_session)
    await _christmas_boost(db_session, around=datetime.now(UTC))
    user_id = await account(db_session)

    granted = await grant_xp(db_session, user_id, "request_created", "REQ-1")

    assert granted is not None
    assert [paid for _, _, paid in await watch_rows(db_session)] == [5]


async def test_an_unknown_library_id_pays_nothing_extra(db_session):
    """A library deleted from Emby since the bonus was set covers no title."""
    await _libraries(db_session)
    await _christmas_boost(db_session, libraries=["lib-gone"])
    await account(db_session)

    await pay_watch_xp(db_session, [await watched(db_session, library=CHRISTMAS)])

    assert [paid for _, _, paid in await watch_rows(db_session)] == [40]


# The admin settings behind the rule


async def test_the_libraries_offered_hold_movies_or_episodes(db_session):
    """Music and an empty box-set folder are left out; home videos count once they
    hold a movie, and a library Emby calls one counts before its first count."""
    db_session.add_all([
        LibraryCache(lib_id="lib-music", name="Music", collection_type="music", count_movies=0),
        LibraryCache(lib_id="lib-box", name="Collections", collection_type="boxsets", count_movies=0),
        LibraryCache(lib_id="lib-home", name="Home videos", collection_type="homevideos", count_movies=4),
        LibraryCache(lib_id="lib-new", name="New series", collection_type="tvshows", count_episodes=0),
    ])
    await _libraries(db_session)

    offered = await svc.boost_libraries(db_session)

    assert [(lib["name"], lib["id"]) for lib in offered] == [
        (CHRISTMAS, CHRISTMAS_ID), ("Films", FILMS_ID), ("Home videos", "lib-home"), ("New series", "lib-new"),
    ]


@pytest.mark.parametrize("libraries", [
    [],
    [CHRISTMAS_ID, CHRISTMAS_ID],
    [f"  {CHRISTMAS_ID} ", CHRISTMAS_ID],  # an id pasted with spaces matches nothing
])
async def test_the_libraries_of_an_event_are_kept_clean(db_session, libraries):
    """No empty criteria in the database, no surrounding space, and an id never
    kept twice: the action filter trims its own values the same way."""
    created = await svc.create_event(db_session, {
        "name": "Christmas Boost", "starts_at": T, "ends_at": T + timedelta(days=1),
        "title_criteria": {"libraries": libraries},
    })

    assert created["title_criteria"] == ({"libraries": [CHRISTMAS_ID]} if libraries else None)


async def test_the_libraries_of_an_event_can_be_cleared(db_session):
    created = await svc.create_event(db_session, {
        "name": "Christmas Boost", "starts_at": T, "ends_at": T + timedelta(days=1),
        "title_criteria": {"libraries": [CHRISTMAS_ID]},
    })

    updated = await svc.update_event(db_session, created["id"], {"title_criteria": None})

    assert updated["title_criteria"] is None


async def _login_xp_admin(db_session, admin_user, client, portal_login) -> None:
    from services.portal.profiles import get_or_create_profile

    profile = await get_or_create_profile(db_session, admin_user)
    profile.role = "admin"
    await db_session.commit()
    await portal_login(client)


async def test_the_admin_reads_the_libraries_to_choose_from(client, admin_user, db_session, portal_login):
    await _login_xp_admin(db_session, admin_user, client, portal_login)
    await _libraries(db_session)

    r = await client.get("/api/portal/admin/xp-events/libraries")

    assert r.status_code == 200, r.text
    assert r.json()["items"] == [
        {"id": CHRISTMAS_ID, "name": CHRISTMAS}, {"id": FILMS_ID, "name": "Films"},
    ]


@pytest.mark.parametrize(("action_filter", "status"), [
    ("daily_login", 400),        # no watch action: the bonus would pay nothing
    ("watch_movie", 200),
    ("daily_login,watch_episode", 200),
])
async def test_a_library_bonus_needs_a_watch_action(
    client, admin_user, db_session, portal_login, action_filter, status,
):
    await _login_xp_admin(db_session, admin_user, client, portal_login)
    body = {
        "name": "Christmas Boost",
        "starts_at": T.isoformat(),
        "ends_at": (T + timedelta(days=1)).isoformat(),
        "action_filter": action_filter,
        "title_criteria": {"libraries": [CHRISTMAS_ID]},
    }

    r = await client.post("/api/portal/admin/xp-events", json=body)

    assert r.status_code == status, r.text


async def test_the_same_refusal_on_an_edit(client, admin_user, db_session, portal_login):
    await _login_xp_admin(db_session, admin_user, client, portal_login)
    created = await svc.create_event(db_session, {
        "name": "Christmas Boost", "starts_at": T, "ends_at": T + timedelta(days=1),
    })

    r = await client.put(f"/api/portal/admin/xp-events/{created['id']}", json={
        "action_filter": "daily_login", "title_criteria": {"libraries": [CHRISTMAS_ID]},
    })

    assert r.status_code == 400, r.text


# The recalculation applies the same rule


async def test_the_recalculation_pays_the_bonus_to_the_same_titles(db_session):
    await _libraries(db_session)
    await _christmas_boost(db_session)
    await account(db_session)
    await watched(db_session, library=CHRISTMAS)
    # Inside the same bonus window, so only the library tells the two apart.
    await watched(db_session, item="MOVIE-2", at=T + timedelta(minutes=30), library="Films")

    due = await plan(db_session, T + timedelta(days=1))

    assert sorted((row.reference, row.xp) for row in due.targets) == [
        ("MOVIE-1:c1", 80), ("MOVIE-2:c2", 40),
    ]


async def test_the_recalculation_follows_the_id_through_a_rename(db_session):
    """The id on the title is what the recalculation reads first, so a library
    renamed between the play and the recalculation keeps paying its bonus."""
    await _libraries(db_session)
    await _christmas_boost(db_session)
    await account(db_session)
    await watched(db_session, library=CHRISTMAS, library_id=CHRISTMAS_ID)
    await _rename_christmas(db_session)

    due = await plan(db_session, T + timedelta(days=1))

    assert [(row.reference, row.xp) for row in due.targets] == [("MOVIE-1:c1", 80)]


async def test_an_edit_that_says_nothing_of_the_libraries_leaves_them(
    client, admin_user, db_session, portal_login,
):
    """An editor that knows nothing of the libraries cannot drop them."""
    await _login_xp_admin(db_session, admin_user, client, portal_login)
    created = await svc.create_event(db_session, {
        "name": "Christmas Boost", "starts_at": T, "ends_at": T + timedelta(days=1),
        "title_criteria": {"libraries": [CHRISTMAS_ID]},
    })

    r = await client.put(f"/api/portal/admin/xp-events/{created['id']}", json={"enabled": False})

    assert r.status_code == 200, r.text
    assert r.json()["title_criteria"] == {"libraries": [CHRISTMAS_ID]}
    assert r.json()["enabled"] is False


@pytest.mark.parametrize("sent", [{"libraries": []}, None])
async def test_an_edit_clears_the_libraries_when_it_says_so(
    client, admin_user, db_session, portal_login, sent,
):
    await _login_xp_admin(db_session, admin_user, client, portal_login)
    created = await svc.create_event(db_session, {
        "name": "Christmas Boost", "starts_at": T, "ends_at": T + timedelta(days=1),
        "title_criteria": {"libraries": [CHRISTMAS_ID]},
    })

    r = await client.put(
        f"/api/portal/admin/xp-events/{created['id']}", json={"title_criteria": sent},
    )

    assert r.status_code == 200, r.text
    assert r.json()["title_criteria"] is None


async def test_an_edit_of_the_actions_alone_still_needs_a_watch_action(
    client, admin_user, db_session, portal_login,
):
    """The stored libraries count too: an edit that only narrows the actions cannot
    leave a bonus that pays nothing."""
    await _login_xp_admin(db_session, admin_user, client, portal_login)
    created = await svc.create_event(db_session, {
        "name": "Christmas Boost", "starts_at": T, "ends_at": T + timedelta(days=1),
        "title_criteria": {"libraries": [CHRISTMAS_ID]},
    })

    r = await client.put(
        f"/api/portal/admin/xp-events/{created['id']}", json={"action_filter": "daily_login"},
    )

    assert r.status_code == 400, r.text


# What the daily digest announces


async def _digest_boosts(db) -> list[dict]:
    return await svc.active_boosts(db, T, UTC)


async def test_the_digest_names_the_libraries_of_a_bonus(db_session):
    await _libraries(db_session)
    await _christmas_boost(db_session)

    announced = await _digest_boosts(db_session)

    assert [boost["libraries"] for boost in announced] == [[CHRISTMAS]]


async def test_the_digest_says_nothing_of_libraries_when_every_one_counts(db_session):
    await _libraries(db_session)
    await _christmas_boost(db_session, libraries=None)

    announced = await _digest_boosts(db_session)

    assert [boost["libraries"] for boost in announced] == [[]]


async def test_the_digest_drops_a_bonus_whose_libraries_are_all_gone(db_session):
    """It would pay nothing: announcing it would promise XP that never comes."""
    await _libraries(db_session)
    await _christmas_boost(db_session, libraries=["lib-gone"])

    assert await _digest_boosts(db_session) == []


async def test_the_digest_keeps_the_libraries_it_still_knows(db_session):
    await _libraries(db_session)
    await _christmas_boost(db_session, libraries=[CHRISTMAS_ID, "lib-gone"])

    announced = await _digest_boosts(db_session)

    assert [boost["libraries"] for boost in announced] == [[CHRISTMAS]]
