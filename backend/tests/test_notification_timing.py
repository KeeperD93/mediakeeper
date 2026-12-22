"""The hours a member keeps for themselves: what counts as quiet, what is saved, and who
may set what."""
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select

from constants.notifications import NOTIF_CHAT_MENTION
from models.portal.notification_settings import UserNotificationSettings
from services.portal.notification_timing import Timing
from services.settings import set_setting
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token

URL = "/api/portal/notification-settings/timing"
DEFAULTS = {
    "quiet_enabled": False, "quiet_from": "23:00", "quiet_until": "07:00",
    "summary_enabled": False, "summary_at": "09:00", "timezone": "UTC",
}


@pytest.mark.parametrize("hours, at, quiet", [
    (("23:00", "07:00"), "22:59", False),
    (("23:00", "07:00"), "23:00", True),
    (("23:00", "07:00"), "00:00", True),
    (("23:00", "07:00"), "06:59", True),
    (("23:00", "07:00"), "07:00", False),
    (("13:00", "15:30"), "12:59", False),
    (("13:00", "15:30"), "13:00", True),
    (("13:00", "15:30"), "15:29", True),
    (("13:00", "15:30"), "15:30", False),
    (("00:00", "07:00"), "23:59", False),
    (("00:00", "07:00"), "00:00", True),
    (("22:00", "00:00"), "23:59", True),
    (("22:00", "00:00"), "00:00", False),
])
def test_the_quiet_hours_start_with_their_first_minute_and_end_before_their_last(hours, at, quiet):
    start, end = map(time.fromisoformat, hours)
    timing = Timing(quiet_enabled=True, quiet_from=start, quiet_until=end)

    assert timing.is_quiet(time.fromisoformat(at)) is quiet
    assert Timing(quiet_from=start, quiet_until=end).is_quiet(time.fromisoformat(at)) is False


@pytest.mark.parametrize("start, hours", [
    # The night the clocks go forward lasts seven hours, the one they go back nine.
    (datetime(2026, 3, 28, 12, tzinfo=UTC), 7),
    (datetime(2026, 10, 24, 12, tzinfo=UTC), 9),
    (datetime(2026, 1, 15, 12, tzinfo=UTC), 8),
])
def test_the_night_of_a_clock_change_is_the_one_the_clock_shows(start, hours):
    paris = ZoneInfo("Europe/Paris")
    minutes = [(start + timedelta(minutes=n)).astimezone(paris) for n in range(24 * 60)]

    quiet = [at for at in minutes if Timing(quiet_enabled=True).is_quiet(at.time())]

    assert len(quiet) == hours * 60
    assert (quiet[0].hour, quiet[-1].hour, quiet[-1].minute) == (23, 6, 59)


async def _sign_in(client, db_session, name: str = "alice") -> int:
    user, _ = await make_portal_user(db_session, username=name, display_name=name.title())
    client.cookies.set(PORTAL_COOKIE, portal_token(name))
    return user.id


async def test_a_member_who_never_chose_reads_the_usual_hours_all_off(client, db_session):
    await _sign_in(client, db_session)

    answer = await client.get(URL)

    assert (answer.status_code, answer.json()) == (200, DEFAULTS)
    assert await db_session.scalar(select(func.count(UserNotificationSettings.id))) == 0


async def test_each_change_keeps_the_others(client, db_session):
    await _sign_in(client, db_session)
    await set_setting(db_session, "system.timezone", "Europe/Paris")

    for change in (
        {"quiet_enabled": True}, {"quiet_from": "22:15"}, {"quiet_until": "06:45"},
        {"summary_enabled": True}, {"summary_at": "18:30"},
    ):
        answer = await client.patch(URL, json=change)
        assert answer.status_code == 200, answer.text

    expected = {
        "quiet_enabled": True, "quiet_from": "22:15", "quiet_until": "06:45",
        "summary_enabled": True, "summary_at": "18:30", "timezone": "Europe/Paris",
    }
    assert answer.json() == expected
    assert (await client.get(URL)).json() == expected


async def test_the_hours_and_the_choices_share_a_row_without_touching_each_other(client, db_session):
    user_id = await _sign_in(client, db_session)

    choices = URL.removesuffix("/timing")
    await client.patch(choices, json={"situations": {NOTIF_CHAT_MENTION: False}})
    await client.patch(URL, json={"quiet_enabled": True})
    await client.patch(choices, json={"situations": {"level_up": False}})

    row = (await db_session.scalars(
        select(UserNotificationSettings).execution_options(populate_existing=True)
    )).one()
    assert (row.user_id, row.quiet_enabled) == (user_id, True)
    assert row.situations == {NOTIF_CHAT_MENTION: False, "level_up": False}


@pytest.mark.parametrize("body", [
    {"quiet_from": "24:00"},
    {"quiet_from": "7:00"},
    {"quiet_from": "07:00:30"},
    {"quiet_from": "07:00Z"},
    {"quiet_from": "٠٧:٠٠"},
    {"quiet_from": 25200},
    {"quiet_enabled": "yes"},
    {"quiet_enabled": 1},
    {"summary_at": "9h"},
    {"summary_enabled": "true"},
    {"until": "07:00"},
    {"summary_from": "2026-01-01"},
])
async def test_anything_but_an_hour_and_a_switch_is_refused(client, db_session, body):
    await _sign_in(client, db_session)

    assert (await client.patch(URL, json=body)).status_code == 422
    assert (await client.get(URL)).json() == DEFAULTS


async def test_quiet_hours_that_end_as_they_start_are_refused_and_nothing_is_kept(client, db_session):
    await _sign_in(client, db_session)

    answer = await client.patch(URL, json={"quiet_enabled": True, "quiet_from": "07:00"})

    assert (answer.status_code, answer.json()["detail"]) == (400, "quiet_hours_empty")
    assert (await client.get(URL)).json() == DEFAULTS


async def test_a_visitor_reads_and_sets_nothing(client):
    assert (await client.get(URL)).status_code == 401
    assert (await client.patch(URL, json={"quiet_enabled": True})).status_code == 401


async def test_a_body_that_names_nothing_changes_nothing(client, db_session):
    await _sign_in(client, db_session)

    for body in ({}, {"quiet_from": None, "quiet_enabled": None}):
        assert (await client.patch(URL, json=body)).json() == DEFAULTS
