"""What the hundred percent asks for: the same trophies for the Masters, the last one and the counters."""
from datetime import UTC, datetime

import pytest
from sqlalchemy import select, update

from models.portal.achievement import UserAchievement
from models.portal.profile import UserProfile
from models.portal.xp_ledger import XpLedger
from models.user import User
from services.portal.achievement_defs import ACHIEVEMENT_DEFS, META_TARGET_CATEGORY
from services.portal.achievements import (
    check_all_achievements,
    get_achievements_for_profile,
    seed_achievements,
)
from services.portal.achievements_required import (
    ULTIMATE,
    load_required_trophies,
    master_thresholds,
    required_trophies,
    trophies_of,
)
from services.portal.admin_users_feed import list_user_trophies
from services.portal.trophy_rules import RULES, Player, rule_key
from services.portal.user_import import ensure_user_for_emby_session
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token

NOW = datetime(2026, 6, 15, 12, tzinfo=UTC)
EVERYTHING = {definition["id"] for definition in ACHIEVEMENT_DEFS}
# Written out: a list read from the code would agree with whatever it says.
NEVER = {"secret_total", "longtime_member_4", "voter_1", "voter_2", "voter_3"}
WITH_OTHERS = {
    "competitor_1", "competitor_2", "competitor_3", "competitor_4", "competitor_5", "competitor_6",
    "organizer_1", "organizer_2", "organizer_3", "organizer_4",
    "secret_king", "secret_sync", "secret_lonely", "secret_ghost", "secret_pilot",
}


def test_the_hundred_percent_leaves_out_what_was_decided_and_nothing_else():
    assert required_trophies(alone=False) == EVERYTHING - NEVER
    # Alone, the Master of Ranking has nothing left to ask for.
    assert required_trophies(alone=True) == EVERYTHING - NEVER - WITH_OTHERS - {"meta_master_ranking"}


@pytest.mark.parametrize("alone", [False, True])
def test_the_hundred_percent_can_be_reached(alone):
    """Every trophy earned by doing something, those left out aside, brings all the others."""
    required = required_trophies(alone)
    thresholds = {**{d["id"]: d["threshold"] for d in ACHIEVEMENT_DEFS}, **master_thresholds(required)}
    earned_by_holding = {
        d["id"] for d in ACHIEVEMENT_DEFS
        if d["condition_type"] in ("achievements_unlocked", "meta", ULTIMATE)
    }
    held = dict.fromkeys(required - earned_by_holding, NOW)
    while True:
        player = Player(now=NOW, zone=UTC, held=held, required=required)
        more = {
            d["id"] for d in ACHIEVEMENT_DEFS
            if d["id"] in earned_by_holding - held.keys()
            and RULES[rule_key(d["id"], d["condition_type"])].read(player).met(thresholds[d["id"]])
        }
        if not more:
            break
        held |= dict.fromkeys(more, NOW)
    assert held.keys() == required


def test_a_master_with_nothing_to_ask_for_is_never_given():
    ranking = RULES["meta_master_ranking"]
    required = required_trophies(alone=True)
    player = Player(now=NOW, zone=UTC, held=dict.fromkeys(trophies_of("ranking"), NOW), required=required)
    assert ranking.read(player).toward(1) < master_thresholds(required)["meta_master_ranking"]


async def _hold(db, user, *but: str) -> None:
    """Every trophy unlocked, those named aside."""
    db.add_all([
        UserAchievement(user_id=user.id, achievement_id=trophy, progress=1, unlocked=True, unlocked_at=NOW)
        for trophy in EVERYTHING - set(but)
    ])
    await db.commit()


async def _played(db, *names: str) -> None:
    """One film each: what puts somebody in the ranking."""
    for user_id in list(await db.scalars(select(User.id).where(User.username.in_(names)))):
        db.add(XpLedger(user_id=user_id, action="watch_movie", reference="item-1", xp=10, created_at=NOW))
    await db.commit()


async def _given(db, user) -> set[str]:
    """By two checks: the last one of all is asked before the Masters."""
    return {unlock["achievement_id"] for _ in range(2) for unlock in await check_all_achievements(db, user.id)}


@pytest.mark.asyncio
@pytest.mark.parametrize("missing", [*sorted(NEVER), *sorted(WITH_OTHERS)])
async def test_who_plays_alone_needs_nobody_for_the_last_trophies(db_session, missing):
    """Each of those left out, missing alone, holds nobody back while there is nobody else."""
    alice, _ = await make_portal_user(db_session, username="alice")
    await seed_achievements(db_session)
    await _hold(db_session, alice, ULTIMATE, missing, "meta_master_ranking")
    assert await _given(db_session, alice) == {ULTIMATE}


@pytest.mark.asyncio
@pytest.mark.parametrize(("missing", "master", "given"), [
    ("longtime_member_4", "meta_master_dedication", True),
    ("secret_total", "meta_master_profile", True),
    ("voter_1", "meta_master_community", True),
    ("secret_lonely", "meta_master_dedication", False),
    ("secret_king", "meta_master_ranking", False),
    ("organizer_4", "meta_master_community", False),
    ("secret_first_play", "meta_master_special", False),
])
async def test_with_a_second_player_everything_else_is_asked_for(db_session, missing, master, given):
    alice, _ = await make_portal_user(db_session, username="alice")
    await make_portal_user(db_session, username="bob")
    await _played(db_session, "bob")
    await seed_achievements(db_session)
    await _hold(db_session, alice, ULTIMATE, missing, master)
    assert await _given(db_session, alice) == ({ULTIMATE, master} if given else set())


@pytest.mark.asyncio
@pytest.mark.parametrize("bob", ["never let in", "private", "switched off", "never seen", "given a trophy", "shown"])
async def test_somebody_the_ranking_never_shows_gives_nobody_a_rank(db_session, bob):
    """Whoever watches on the media server gets an account, waiting for an admin, and the ones let in may
    never come: with no other player the monthly ranking makes no contest, and the hundred percent cannot
    ask for one."""
    alice, _ = await make_portal_user(db_session, username="alice")
    await seed_achievements(db_session)
    if bob == "never let in":
        await ensure_user_for_emby_session(db_session, emby_username="bob", emby_user_id="emby-bob")
    else:
        user, profile = await make_portal_user(db_session, username="bob", is_public=bob != "private")
        user.is_active = profile.account_active = bob != "switched off"
        if bob == "given a trophy":  # The ranking only adds up what somebody did.
            db_session.add(XpLedger(user_id=user.id, action="achievement_unlocked", reference="ach:test", xp=20))
    await _played(db_session, "alice", *([] if bob in {"never seen", "given a trophy"} else ["bob"]))
    await _hold(db_session, alice, ULTIMATE, *WITH_OTHERS, "meta_master_ranking")
    alone = bob != "shown"
    assert await load_required_trophies(db_session, alice.id) == required_trophies(alone)
    payload = await get_achievements_for_profile(db_session, alice.id)
    assert payload["total_count"] == len(required_trophies(alone))
    assert (await _given(db_session, alice) == {ULTIMATE}) is alone


@pytest.mark.asyncio
async def test_hiding_from_the_ranking_brings_nothing(client, db_session):
    """Alice goes private, by the screen of the settings: Bob is still there to rank against."""
    alice, _ = await make_portal_user(db_session, username="alice")
    await make_portal_user(db_session, username="bob")
    await _played(db_session, "alice", "bob")
    await seed_achievements(db_session)
    await _hold(db_session, alice, ULTIMATE, *WITH_OTHERS, *META_TARGET_CATEGORY)
    client.cookies.set(PORTAL_COOKIE, portal_token("alice"))
    assert (await client.put("/api/portal/profiles/me", json={"is_public": False})).status_code == 200
    assert await _given(db_session, alice) == {
        master for master, category in META_TARGET_CATEGORY.items() if WITH_OTHERS.isdisjoint(trophies_of(category))
    }
    everything = len(required_trophies(alone=False))
    assert (await get_achievements_for_profile(db_session, alice.id))["total_count"] == everything
    page = await client.get(f"/api/portal/profiles/by-user-id/{alice.id}/public")
    assert page.json()["achievements"]["total"] == everything


@pytest.mark.asyncio
async def test_two_players_can_be_asked_for_different_things(db_session):
    """Bob is private: he has Alice to rank against, and she has nobody. Checked in turn, neither is judged
    nor shown on the list of the other."""
    alice, _ = await make_portal_user(db_session, username="alice")
    bob, _ = await make_portal_user(db_session, username="bob", is_public=False)
    await _played(db_session, "alice", "bob")
    await seed_achievements(db_session)
    master = "meta_master_community"
    for user in (alice, bob):
        await _hold(db_session, user, ULTIMATE, *WITH_OTHERS, "meta_master_ranking", master)
    given = [await _given(db_session, user) for user in (bob, alice, bob)]
    assert given == [set(), {ULTIMATE, master}, set()]
    for user, alone in ((alice, True), (bob, False)):
        drawer = await list_user_trophies(db_session, user.id)
        shown = {trophy["id"]: trophy["threshold"] for trophy in [*drawer["unlocked"], *drawer["in_progress"]]}
        assert shown[master] == master_thresholds(required_trophies(alone))[master]


@pytest.mark.asyncio
async def test_the_masters_follow_who_plays_here(db_session):
    """Asked again at each check, and shown so before it. An account that earns nothing is no player."""
    alice, _ = await make_portal_user(db_session, username="alice")
    bob, _ = await make_portal_user(db_session, username="bob", emby_user_id=None)
    await _played(db_session, "bob")
    await seed_achievements(db_session)
    master = "meta_master_community"

    async def shown() -> dict:
        items = (await get_achievements_for_profile(db_session, alice.id))["items"]
        return {item["id"]: item for item in items}

    alone, together = (master_thresholds(required_trophies(only)) for only in (True, False))
    assert alone[master] < together[master]
    assert (await shown())[master]["threshold"] == alone[master]
    assert not (await shown())["secret_sync"]["required"]
    await _hold(db_session, alice, ULTIMATE, *WITH_OTHERS, "meta_master_ranking", master)

    await db_session.execute(update(UserProfile).where(UserProfile.user_id == bob.id).values(emby_user_id="emby-bob"))
    await db_session.commit()
    assert (await shown())[master]["threshold"] == together[master]
    assert (await shown())["secret_sync"]["required"]
    assert await _given(db_session, alice) == set()
    assert (await shown())[master]["progress"] == alone[master]


@pytest.mark.asyncio
async def test_the_counters_stop_at_a_hundred_percent(db_session):
    """One held without being asked for adds nothing to either side."""
    alice, _ = await make_portal_user(db_session, username="alice")
    await seed_achievements(db_session)
    await _hold(db_session, alice)
    payload = await get_achievements_for_profile(db_session, alice.id)
    assert payload["unlocked_count"] == payload["total_count"] == len(required_trophies(alone=True))
    assert {item["id"] for item in payload["items"] if not item["required"]} == NEVER | WITH_OTHERS | {"meta_master_ranking"}


def test_every_master_is_of_a_category_that_exists():
    assert all(trophies_of(category) for category in META_TARGET_CATEGORY.values())
    assert ULTIMATE not in trophies_of("meta")
