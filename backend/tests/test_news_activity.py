"""Seeing, opening and reacting to a news: what is counted, what is refused, and what a member gets back."""
import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import delete, event, func, select, true, update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.news_activity import NEWS_OPENING_GAP_SECONDS, NEWS_REACTIONS
from models.portal.news import News, NewsActivity, NewsRead
from models.user import User
from services.portal import daily_digest_sources, news_activity
from tests._news_helpers import (
    NEWS,
    activity,
    add_news,
    opened,
    reacted,
    seen,
    signed_in,
)
from tests._portal_profile_helpers import make_portal_user
from tests._postgres_database import needs_postgres, somebody_waits

HOUR, DAY = timedelta(hours=1), timedelta(days=1)


@pytest.fixture
async def members(db_session) -> dict[str, int]:
    return {name: (await make_portal_user(db_session, username=name))[0].id for name in ("alice", "bob")}


async def _digest(client, name: str) -> list[dict]:
    answer = await signed_in(client, name).get("/api/portal/daily-digest")
    assert answer.status_code == 200, answer.text
    return answer.json()["digest"]["news"]


@pytest.mark.parametrize("reaction", NEWS_REACTIONS)
async def test_a_member_has_one_smiley_that_they_change_and_take_back(client, db_session, members, reaction):
    news = await add_news(db_session)
    other = next(one for one in NEWS_REACTIONS if one != reaction)

    assert await reacted(client, "bob", news, other) == (200, {"reactions": {"counts": {other: 1}, "mine": other}})
    assert await reacted(client, "alice", news, other) == (200, {"reactions": {"counts": {other: 2}, "mine": other}})
    for _ in range(2):  # the same click sent twice stays there
        assert await reacted(client, "alice", news, reaction) == (
            200, {"reactions": {"counts": {other: 1, reaction: 1}, "mine": reaction}},
        )
    assert await reacted(client, "alice", news, None) == (200, {"reactions": {"counts": {other: 1}, "mine": None}})

    alice, bob = await activity(db_session, news)
    assert (alice.user_id, alice.reaction, alice.reacted_at) == (members["alice"], None, None)
    assert bob.reaction == other and bob.reacted_at is not None


@pytest.mark.parametrize("body", [{}, {"reaction": "angry"}, {"reaction": "like", "user_id": 1}, {"reaction": ""}])
async def test_only_one_of_the_six_smileys_is_taken(client, db_session, members, body):
    news = await add_news(db_session)
    answer = await signed_in(client, "alice").put(f"{NEWS}/{news}/reaction", json={"member": members["alice"]} | body)
    assert answer.status_code == 422
    assert await activity(db_session, news) == []


@pytest.mark.parametrize(("method", "path", "body"), [
    ("post", "seen", {"news": [1]}), ("post", "1/opened", {}), ("put", "1/reaction", {"reaction": "like"}),
])
async def test_a_page_left_open_notes_nothing_for_who_signed_in_since(client, db_session, members, method, path, body):
    """Bob signed in from another tab: a click on the page of Alice is not his."""
    news = await add_news(db_session)
    assert news == 1
    for told in (f"{NEWS}/history", "/api/portal/daily-digest"):
        assert (await signed_in(client, "bob").get(told)).json()["member"] == members["bob"]
    answer = await client.request(method, f"{NEWS}/{path}", json={"member": members["alice"]} | body)
    assert (answer.status_code, answer.json()) == (409, {"detail": "news_another_account"})
    assert (await client.request(method, f"{NEWS}/{path}", json=body)).status_code == 422
    assert await activity(db_session, news) == []


@pytest.mark.parametrize(("news", "refusal"), [
    ({"starts_in": HOUR}, (404, "not_found")),
    ({"starts_in": -DAY, "ends_in": -HOUR}, (409, "news_over")),
    ({"reactions_enabled": False}, (409, "news_reactions_off")),
])
async def test_a_news_that_takes_no_reaction_says_why(client, db_session, members, news, refusal):
    news_id = await add_news(db_session, **news)
    for reaction in ("like", None):
        status, body = await reacted(client, "alice", news_id, reaction)
        assert (status, body["detail"]) == refusal
    assert await activity(db_session, news_id) == []


async def test_what_is_over_can_still_be_read_and_what_did_not_start_cannot(client, db_session, members):
    over, later = await add_news(db_session, ends_in=-HOUR), await add_news(db_session, starts_in=HOUR)
    assert await opened(client, "alice", over, later, 12345) == [200, 404, 404]
    assert await db_session.scalar(select(func.count()).select_from(NewsActivity)) == 1


async def test_the_titles_of_a_window_are_seen_together_but_for_what_is_not_out(client, db_session, members):
    over, live = await add_news(db_session, ends_in=-HOUR), await add_news(db_session)
    later = await add_news(db_session, starts_in=HOUR)
    for _ in range(2):  # the window opened again, the same news named twice
        assert await seen(client, "alice", live, 12345, over, later, live) == 200
    assert await seen(client, "alice", later) == 200
    found = (await db_session.execute(select(NewsActivity.news_id, NewsActivity.user_id).order_by(NewsActivity.news_id))).all()
    assert found == [(over, members["alice"]), (live, members["alice"])]


@pytest.mark.parametrize("news", [[], [0], [2_147_483_648], list(range(1, 52)), None])
async def test_what_was_seen_is_named_and_counted(client, db_session, members, news):
    sent = {"member": members["alice"], "news": news}
    assert (await signed_in(client, "alice").post(f"{NEWS}/seen", json=sent)).status_code == 422


@pytest.mark.parametrize(("method", "path"), [("post", "opened"), ("put", "reaction"), ("get", "audience")])
@pytest.mark.parametrize("news_id", [0, 2_147_483_648])
async def test_a_number_no_news_can_have_is_refused(client, db_session, method, path, news_id):
    ada = (await make_portal_user(db_session, username="ada", role="admin"))[0].id
    sent = {"get": None, "post": {"member": ada}, "put": {"member": ada, "reaction": "like"}}[method]
    assert (await signed_in(client, "ada").request(method, f"{NEWS}/{news_id}/{path}", json=sent)).status_code == 422


async def test_a_news_seen_and_not_opened_stays_new(client, db_session, members):
    news = await add_news(db_session)
    for _ in range(2):
        assert await seen(client, "alice", news) == 200

    [row] = await activity(db_session, news)
    assert (row.user_id, row.opens, row.first_opened_at, row.last_opened_at) == (members["alice"], 0, None, None)
    assert [item["is_new"] for item in await _digest(client, "alice")] == [True]
    assert await db_session.scalar(select(func.count()).select_from(NewsRead)) == 0


async def test_seeing_it_again_keeps_the_first_time(client, db_session, members):
    news = await add_news(db_session)
    first = datetime(2026, 12, 1, tzinfo=UTC)
    db_session.add(NewsActivity(news_id=news, user_id=members["alice"], seen_at=first, opens=0))
    await db_session.commit()
    await seen(client, "alice", news)
    await reacted(client, "alice", news, "like")
    [row] = await activity(db_session, news)
    assert row.seen_at.replace(tzinfo=UTC) == first


async def test_openings_add_up_but_for_a_loop_of_clicks(client, db_session, members):
    news = await add_news(db_session)

    async def opened_after(seconds: float) -> tuple[int, datetime, datetime]:
        await db_session.execute(update(NewsActivity).values(
            last_opened_at=datetime.now(UTC) - timedelta(seconds=seconds),
        ))
        await db_session.commit()
        assert await opened(client, "alice", news) == [200]
        [row] = await activity(db_session, news)
        return row.opens, row.first_opened_at, row.last_opened_at

    assert await opened(client, "alice", news, news, news) == [200, 200, 200]
    [row] = await activity(db_session, news)
    first = row.first_opened_at
    assert (row.opens, row.last_opened_at) == (1, first)

    assert (await opened_after(NEWS_OPENING_GAP_SECONDS - 5))[0] == 1
    opens, kept, last = await opened_after(NEWS_OPENING_GAP_SECONDS + 1)
    assert (opens, kept) == (2, first) and last > first


async def test_reading_and_reacting_have_a_limit_each(client, db_session, members):
    news = await add_news(db_session)
    reading = await opened(client, "alice", *[news] * 61)
    assert (reading.count(200), reading[-1]) == (60, 429)
    assert (await reacted(client, "alice", news, "like"))[0] == 200
    assert await opened(client, "bob", news) == [200]


async def test_the_digest_counts_the_reactions_of_now_and_names_nobody(client, db_session, members):
    """Its payload is kept an hour; the reactions are not."""
    news, quiet = await add_news(db_session, "Loud"), await add_news(db_session, "Quiet", reactions_enabled=False)
    assert {item["id"]: item["reactions"] for item in await _digest(client, "alice")} == {
        news: {"counts": {}, "mine": None}, quiet: None,
    }
    await reacted(client, "bob", news, "love")

    seen = {item["id"]: item for item in await _digest(client, "alice")}
    assert seen[news]["reactions"] == {"counts": {"love": 1}, "mine": None}
    assert seen[news].keys() == {
        "id", "title", "content", "image_url", "type", "pinned", "created_at", "is_new", "reactions",
    }
    assert {item["id"]: item for item in await _digest(client, "bob")}[news]["reactions"]["mine"] == "love"

    # Cut, they are kept for the day they come back.
    for enabled, shown in ((False, None), (True, {"counts": {"love": 1}, "mine": None})):
        await db_session.execute(update(News).where(News.id == news).values(reactions_enabled=enabled))
        await db_session.commit()
        assert {item["id"]: item for item in await _digest(client, "alice")}[news]["reactions"] == shown


@pytest.mark.parametrize("since", [
    delete(News), update(News).values(end_at=datetime(2026, 12, 1, tzinfo=UTC)),
    update(News).values(start_at=datetime(2099, 1, 1, tzinfo=UTC)),
], ids=["deleted", "over", "put off"])
async def test_a_news_no_longer_on_show_leaves_the_digest_kept(client, db_session, members, since):
    kept, gone = await add_news(db_session, "Kept"), await add_news(db_session, "Gone")
    assert {item["id"] for item in await _digest(client, "alice")} == {kept, gone}
    await db_session.execute(since.where(News.id == gone))
    await db_session.commit()
    assert [item["id"] for item in await _digest(client, "alice")] == [kept]


async def test_a_digest_that_held_one_news_alone_is_empty_once_it_is_over(client, db_session, members, monkeypatch):
    """Nothing left to show: the window does not open by itself on that."""
    monkeypatch.setattr(daily_digest_sources, "closest_achievement", AsyncMock(return_value=None))
    monkeypatch.setattr("api.portal_changelog.latest_release", lambda *_: None)
    news = await add_news(db_session)

    async def shown() -> tuple[bool, int]:
        digest = (await signed_in(client, "alice").get("/api/portal/daily-digest")).json()["digest"]
        return digest["empty"], len(digest["news"])

    assert await shown() == (False, 1)
    await db_session.execute(update(News).where(News.id == news).values(end_at=datetime(2026, 12, 1, tzinfo=UTC)))
    await db_session.commit()
    assert await shown() == (True, 0)


async def test_the_activity_leaves_with_the_account_and_with_the_news(client, db_session, members):
    first, second = await add_news(db_session), await add_news(db_session)
    for name in members:
        for news in (first, second):
            assert (await reacted(client, name, news, "party"))[0] == 200
    await db_session.execute(delete(News).where(News.id == first))
    await db_session.commit()
    assert await activity(db_session, first) == [] and len(await activity(db_session, second)) == 2

    await db_session.execute(delete(User).where(User.id == members["bob"]))
    await db_session.commit()
    assert [row.user_id for row in await activity(db_session, second)] == [members["alice"]]


async def test_the_reactions_cost_the_same_for_one_member_and_for_many(client, db_session, members):
    news = [await add_news(db_session, f"News {n}") for n in range(5)]
    engine = db_session.bind.sync_engine

    async def queries() -> int:
        sent: list[str] = []

        def note(*args) -> None:
            sent.append(args[2])

        event.listen(engine, "before_cursor_execute", note)
        try:
            await news_activity.with_reactions(db_session, members["alice"], [{"id": one} for one in news], true())
        finally:
            event.remove(engine, "before_cursor_execute", note)
        return len(sent)

    alone = await queries()
    for number in range(40):
        user_id = (await make_portal_user(db_session, username=f"member{number}"))[0].id
        db_session.add_all(
            NewsActivity(news_id=one, user_id=user_id, seen_at=datetime.now(UTC), opens=0,
                         reaction=NEWS_REACTIONS[number % 6], reacted_at=datetime.now(UTC))
            for one in news
        )
    await db_session.commit()
    assert await queries() == alone <= 2


@needs_postgres
async def test_two_first_openings_at_the_same_moment_are_one(db_session, members):
    news = await add_news(db_session)

    async def opening():
        async with AsyncSession(db_session.bind, expire_on_commit=False) as db:
            await news_activity.note_opened(db, news, members["alice"])

    await asyncio.wait_for(asyncio.gather(*(opening() for _ in range(8))), 20)
    [row] = await activity(db_session, news)
    assert row.opens == 1


@needs_postgres
async def test_two_windows_opened_at_the_same_moment_see_each_news_once(db_session, members):
    """Written in two orders, they would wait for each other: not every time, hence the rounds."""
    news = [await add_news(db_session, f"News {n}") for n in range(50)]

    async def seeing(number: int):
        async with AsyncSession(db_session.bind, expire_on_commit=False) as db:
            await news_activity.note_seen(db, news if number % 2 else news[::-1], members["alice"])

    for _ in range(20):
        await asyncio.wait_for(asyncio.gather(*(seeing(n) for n in range(8))), 20)
        assert await db_session.scalar(select(func.count()).select_from(NewsActivity)) == len(news)
        await db_session.execute(delete(NewsActivity))
        await db_session.commit()


@needs_postgres
async def test_a_news_being_deleted_is_left_out_of_those_seen(db_session, members):
    kept, gone = [await add_news(db_session, f"News {n}") for n in range(2)]

    async def seeing():
        async with AsyncSession(db_session.bind, expire_on_commit=False) as db:
            await news_activity.note_seen(db, [kept, gone], members["alice"])

    async with AsyncSession(db_session.bind) as admin:
        await admin.execute(delete(News).where(News.id == gone))
        pending = asyncio.create_task(seeing())
        await asyncio.wait_for(somebody_waits(db_session.bind), 10)
        await admin.commit()
    await asyncio.wait_for(pending, 10)
    assert (await db_session.scalars(select(NewsActivity.news_id))).all() == [kept]


@needs_postgres
async def test_two_smileys_at_the_same_moment_leave_one(db_session, members):
    news = await add_news(db_session)

    async def reacting(reaction):
        async with AsyncSession(db_session.bind, expire_on_commit=False) as db:
            return await news_activity.react(db, news, members["alice"], reaction)

    answers = await asyncio.wait_for(asyncio.gather(*(reacting(one) for one in NEWS_REACTIONS)), 20)
    [row] = await activity(db_session, news)
    assert row.reaction in NEWS_REACTIONS
    assert all(sum(answer["counts"].values()) == 1 for answer in answers)


@needs_postgres
@pytest.mark.parametrize(("change", "refusal"), [
    (update(News).values(reactions_enabled=False), "news_reactions_off"),
    (delete(News), "not_found"),
])
async def test_a_reaction_waits_for_the_change_being_made(db_session, members, change, refusal):
    """Cut or deleted by an administrator at that very moment: refused, not written nor broken."""
    news = await add_news(db_session)

    async def reacting():
        async with AsyncSession(db_session.bind, expire_on_commit=False) as db:
            await news_activity.react(db, news, members["alice"], "like")

    async with AsyncSession(db_session.bind) as admin:
        await admin.execute(change)
        pending = asyncio.create_task(reacting())
        await asyncio.wait_for(somebody_waits(db_session.bind), 10)
        await admin.commit()
    with pytest.raises(news_activity.NewsRefused) as refused:
        await asyncio.wait_for(pending, 10)
    assert refused.value.code == refusal
    assert await activity(db_session, news) == []
