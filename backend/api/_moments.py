"""The dates a page sends."""
from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator

from core.datetimes import assume_utc

# Far from both ends of the calendar: no zone and no few years added to one of these lead out of it.
_YEARS = range(1900, 9000)


def _in_the_calendar(value: datetime) -> datetime:
    if value.year >= _YEARS.stop:  # "31/12/9999", the way to say that it never ends
        return value.replace(year=_YEARS.stop - 1, month=12, day=31)
    if value.year not in _YEARS:
        raise ValueError("date_out_of_range")
    return value


CalendarDate = Annotated[datetime, AfterValidator(_in_the_calendar)]
# Without a zone, it is one of UTC: two of them can always be compared.
UtcDate = Annotated[CalendarDate, AfterValidator(assume_utc)]
