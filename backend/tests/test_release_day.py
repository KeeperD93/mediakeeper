"""When a film comes out where the instance is, and whether it is still to come."""
from datetime import UTC, date, datetime

import pytest

from services.portal import release_day as days
from services.portal.release_day import (
    instance_region,
    instance_today,
    is_to_come,
    release_day,
)
from services.settings import set_setting

TODAY = date(2027, 3, 10)


def _film(*releases: tuple[str, int, str], **more) -> dict:
    """``releases``: country, kind of release, day."""
    return {"release_dates": {"results": [
        {"iso_3166_1": country, "release_dates": [{"type": kind, "release_date": f"{day}T00:00:00.000Z"}]}
        for country, kind, day in releases
    ]}, **more}


@pytest.mark.parametrize(("film", "expected"), [
    # Out abroad for a month, it is still to come here.
    (_film(("US", 3, "2027-02-01"), ("FR", 3, "2027-03-20"), release_date="2027-02-01"), date(2027, 3, 20)),
    # A premiere is for its guests.
    (_film(("FR", 1, "2027-03-01"), ("FR", 3, "2027-03-20")), date(2027, 3, 20)),
    # On disc before any cinema: that is the day it can be seen.
    (_film(("FR", 5, "2027-03-25"), ("FR", 4, "2027-03-15")), date(2027, 3, 15)),
    # Nothing is known here: the first day anywhere.
    (_film(("US", 3, "2027-02-01"), release_date="2027-02-01"), date(2027, 2, 1)),
    (_film(("FR", 1, "2027-03-01"), release_date="2027-04-01"), date(2027, 4, 1)),
    ({"release_date": ""}, None),
    ({"release_dates": None, "release_date": None}, None),
    ({"release_date": "soon"}, None),
])
def test_the_day_is_the_first_one_anybody_can_see_it_here(film, expected):
    assert release_day(film, "FR") == expected


@pytest.mark.parametrize(("day", "status", "to_come"), [
    (date(2027, 3, 11), "Released", True),
    (date(2027, 3, 10), "Post Production", False),
    (date(2027, 3, 9), "In Production", False),
    (None, "Planned", True),
    (None, None, True),
    (None, "Released", False),
    (None, "Canceled", False),
])
def test_a_film_is_to_come_until_its_day(day, status, to_come):
    assert is_to_come({"status": status}, day, TODAY) is to_come


@pytest.mark.parametrize(("language", "region"), [("", "FR"), ("en", "US"), ("sv", "SE"), ("uk", "UK")])
async def test_the_region_follows_the_language_of_the_portal(db_session, language, region):
    await set_setting(db_session, "portal.default_language", language)

    assert await instance_region(db_session) == region


async def test_the_day_is_that_of_the_clock_of_the_instance(db_session, monkeypatch):
    await set_setting(db_session, "system.timezone", "Pacific/Auckland")

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2027, 3, 9, 20, tzinfo=UTC)

    monkeypatch.setattr(days, "datetime", Clock)

    assert await instance_today(db_session) == TODAY
