"""The series a member follows, and the films they wait for."""
from ._releases import list_reminders, remind_of_release, stop_reminding
from ._series import follow_series, list_followed_series, unfollow_series
from ._title import FollowRefused, is_followed

__all__ = [
    "FollowRefused",
    "follow_series",
    "is_followed",
    "list_followed_series",
    "list_reminders",
    "remind_of_release",
    "stop_reminding",
    "unfollow_series",
]
