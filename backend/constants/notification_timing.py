"""When a member's phone may be told: the hours each setting starts with, how long what
follows a message too closely waits, and how far back a summary looks. Every hour is read
on the instance's clock."""
from datetime import time, timedelta
from typing import Final

QUIET_FROM: Final[time] = time(23)
QUIET_UNTIL: Final[time] = time(7)
SUMMARY_AT: Final[time] = time(9)
# What falls due on a date is told from this hour on: nobody is woken up for a date.
NOTICE_HOUR: Final[int] = 10

# A message sent, the next ones of the same situation wait for the end of this window
# and leave as one.
GROUP_WINDOW: Final[timedelta] = timedelta(minutes=5)
# How late they may still leave after a restart. Past it they stay on the bell: a
# database put back from a backup must not tell the phones about last week.
GROUP_LATE_AT_MOST: Final[timedelta] = timedelta(hours=1)

DAILY_SUMMARY: Final[str] = "daily_summary"
# A summary tells what came since the one before. Two days cover an hour moved from one
# end of the day to the other, and keep a summary turned back on from telling months.
SUMMARY_LOOKS_BACK: Final[timedelta] = timedelta(days=2)
# How many are written before they leave: what a server stopped right then may lose.
SUMMARIES_AT_ONCE: Final[int] = 20
