"""Who saw, opened and reacted to a news: the numbers and the names, for the administrators alone."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import event, select, update

from constants.news_activity import AUDIENCE_PER_PAGE
from models.portal.news import NewsActivity
from models.portal.profile import UserProfile
from services.portal import news_activity, news_audience
from tests._news_helpers import NEWS, add_news, member_of, reacted, signed_in
from tests._portal_profile_helpers import make_portal_user

AT = datetime(2026, 12, 1, 12, tzinfo=UTC)


@pytest.fixture
async def members(db_session) -> dict[str, int]:
    """Bob hides from the public statistics; Carol never chose a name."""
    await make_portal_user(db_session, username="ada", role="admin")
    return {
        name: (await make_portal_user(db_session, username=name, display_name=shown, **more))[0].id
        for name, shown, more in (
            ("alice", "Alice In Town", {}), ("bob", "Bob", {"is_public": False}), ("carol", "carol", {"must_set": True}),
        )
    }


def _did(news: int, user_id: int, minutes: int, *, opens: int = 0, reaction: str | None = None) -> NewsActivity:
    at = AT + timedelta(minutes=minutes)
    return NewsActivity(
        news_id=news, user_id=user_id, seen_at=at, opens=opens,
        first_opened_at=at if opens else None, last_opened_at=at + timedelta(days=opens) if opens else None,
        reaction=reaction, reacted_at=at if reaction else None,
    )


async def _audience(client, news: int, **query) -> dict:
    answer = await signed_in(client, "ada").get(f"{NEWS}/{news}/audience", params=query)
    assert answer.status_code == 200, answer.text
    return answer.json()


async def _stats(client) -> dict[str, dict]:
    page = (await signed_in(client, "ada").get(f"{NEWS}/admin")).json()
    return {item["title"]: item["stats"] for item in page["items"]}


async def test_the_list_counts_the_members_and_every_opening(client, db_session, members):
    read, ignored = await add_news(db_session, "Read"), await add_news(db_session, "Ignored")
    db_session.add_all([
        _did(read, members["alice"], 0, opens=3, reaction="love"),
        _did(read, members["bob"], 1, opens=1, reaction="love"),
        _did(read, members["carol"], 2),
    ])
    await db_session.commit()
    nothing = {"seen": 0, "opened": 0, "opens": 0, "reactions": {}}
    assert await _stats(client) == {
        "Read": {"seen": 3, "opened": 2, "opens": 4, "reactions": {"love": 2}}, "Ignored": nothing,
    }

    # Corrected, a news keeps its numbers; cut, its reactions too.
    for change in ({"title": "Read", "content": "<p>Corrected.</p>"}, {"reactions_enabled": False}):
        assert (await client.put(f"{NEWS}/{read}", json=change)).status_code == 200
        assert (await _stats(client))["Read"]["reactions"] == {"love": 2}
    assert (await client.delete(f"{NEWS}/{ignored}")).status_code == 200


async def test_what_was_out_before_the_numbers_says_so(client, db_session, members):
    """None counted then does not mean none. One published today is counted from its first day."""
    await add_news(db_session, "Before", counted_from_start=False)
    ada = signed_in(client, "ada")
    assert (await ada.post(NEWS, json={"title": "Today", "content": "Body"})).status_code == 200

    page = (await ada.get(f"{NEWS}/admin")).json()
    assert {item["title"]: item["counted_from_start"] for item in page["items"]} == {"Before": False, "Today": True}


async def test_each_number_unfolds_on_its_names_the_latest_first(client, db_session, members):
    news = await add_news(db_session)
    db_session.add_all([
        _did(news, members["alice"], 0, opens=3, reaction="love"),
        _did(news, members["bob"], 1, opens=1),
        _did(news, members["carol"], 2),
    ])
    await db_session.commit()

    async def usernames(show: str) -> list[str]:
        found = await _audience(client, news, show=show)
        assert found["total"] == len(found["items"])
        # Those of now, which the list of the news may have read a while ago.
        assert found["stats"] == {"seen": 3, "opened": 2, "opens": 4, "reactions": {"love": 1}}
        return [item["username"] for item in found["items"]]

    assert await usernames("seen") == ["carol", "bob", "alice"]
    assert await usernames("opened") == ["alice", "bob"]  # Alice opened it last
    assert await usernames("reacted") == ["alice"]

    carol, bob, alice = (await _audience(client, news))["items"]
    assert alice == {
        "name": "Alice In Town", "username": "alice", "seen_at": "2026-12-01T12:00:00+00:00", "opens": 3,
        "first_opened_at": "2026-12-01T12:00:00+00:00", "last_opened_at": "2026-12-04T12:00:00+00:00",
        "reaction": "love", "reacted_at": "2026-12-01T12:00:00+00:00",
    }
    assert bob["name"] == "Bob"
    assert carol["name"] not in (None, "carol")  # what the members read in place of a name never chosen


async def test_a_deleted_account_counts_without_its_names(client, db_session, members):
    news = await add_news(db_session)
    await reacted(client, "alice", news, "like")
    await db_session.execute(
        update(UserProfile).where(UserProfile.user_id == members["alice"]).values(deleted_at=datetime.now(UTC))
    )
    await db_session.commit()
    found = await _audience(client, news, show="reacted")
    assert (found["total"], found["items"][0]["name"], found["items"][0]["username"]) == (1, None, None)


async def test_the_names_come_a_page_at_a_time_and_at_the_same_cost(client, db_session, members):
    news = await add_news(db_session)
    for number in range(AUDIENCE_PER_PAGE + 2):
        user_id = (await make_portal_user(db_session, username=f"member{number:02}"))[0].id
        db_session.add(_did(news, user_id, number))
    await db_session.commit()

    first, second = [await _audience(client, news, page=page) for page in (1, 2)]
    assert first["total"] == second["total"] == AUDIENCE_PER_PAGE + 2
    assert [item["username"] for item in first["items"]] == [f"member{n:02}" for n in range(51, 1, -1)]
    assert [item["username"] for item in second["items"]] == ["member01", "member00"]

    sent: list[str] = []
    engine = db_session.bind.sync_engine

    def note(*args) -> None:
        sent.append(args[2])

    event.listen(engine, "before_cursor_execute", note)
    try:
        await news_audience.list_audience(db_session, news, "seen", page=1, lang="fr")
    finally:
        event.remove(engine, "before_cursor_execute", note)
    assert len(sent) == 4


async def test_an_unknown_news_or_list_is_refused(client, db_session, members):
    news = await add_news(db_session)
    ada = signed_in(client, "ada")
    assert (await ada.get(f"{NEWS}/12345/audience")).status_code == 404
    assert (await ada.get(f"{NEWS}/{news}/audience", params={"show": "absent"})).status_code == 422
    assert (await ada.get(f"{NEWS}/{news}/audience", params={"page": 0})).status_code == 422


async def test_no_member_ever_reads_a_name(client, db_session, members):
    """Everything a member, moderator included, gets of the news another one reacted to."""
    news = await add_news(db_session)
    await reacted(client, "alice", news, "like")
    await make_portal_user(db_session, username="mona", role="moderator")
    for name in ("bob", "mona"):
        reader = signed_in(client, name)
        for path in (f"{NEWS}/{news}/audience", f"{NEWS}/admin"):
            assert (await reader.get(path)).status_code == 403
        told = [await reader.get(path) for path in (NEWS, f"{NEWS}/unread", f"{NEWS}/history", "/api/portal/daily-digest")]
        mine = {"member": await member_of(client, name)}
        told.append(await reader.post(f"{NEWS}/seen", json=mine | {"news": [news]}))
        told.append(await reader.post(f"{NEWS}/{news}/opened", json=mine))
        told.append(await reader.put(f"{NEWS}/{news}/reaction", json=mine | {"reaction": "like"}))
        for answer in told:
            assert answer.status_code == 200
            assert "Alice" not in answer.text and '"alice"' not in answer.text and '"stats"' not in answer.text


async def test_the_form_cuts_the_reactions_of_one_news(client, db_session, members):
    ada = signed_in(client, "ada")
    body = {"title": "Test", "content": "Body"}
    open_to_all = (await ada.post(NEWS, json=body)).json()["id"]
    cut = (await ada.post(NEWS, json=body | {"reactions_enabled": False})).json()["id"]

    async def held() -> dict[int, bool]:
        return {item["id"]: item["reactions_enabled"] for item in (await ada.get(f"{NEWS}/admin")).json()["items"]}

    assert await held() == {open_to_all: True, cut: False}
    # An edit that does not speak of them, from a page opened before the update, leaves them as they are.
    assert (await ada.put(f"{NEWS}/{cut}", json=body)).status_code == 200
    assert await held() == {open_to_all: True, cut: False}
    assert (await ada.put(f"{NEWS}/{cut}", json={"reactions_enabled": None})).status_code == 422
    assert (await ada.put(f"{NEWS}/{cut}", json={"reactions_enabled": True})).status_code == 200
    assert await held() == {open_to_all: True, cut: True}


async def test_the_moment_of_a_list_is_never_empty_in_it(db_session, members):
    """A smiley taken back leaves the list of those who reacted."""
    news = await add_news(db_session)
    db_session.add(_did(news, members["alice"], 0, reaction="like"))
    await db_session.commit()
    await news_activity.react(db_session, news, members["alice"], None)
    assert (await news_audience.list_audience(db_session, news, "reacted", page=1, lang="fr"))["total"] == 0
    assert await db_session.scalar(select(NewsActivity.reacted_at)) is None
