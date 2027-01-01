"""The series a member follows, and the films they wait for."""
from ._film_news import announce_releases, tell_arrived_films
from ._new_episodes import announce_new_episodes
from ._readers import TitleKey, followers_to_tell
from ._releases import list_reminders, remind_of_release, stop_reminding
from ._series import follow_series, list_followed_series, unfollow_series
from ._title import FollowRefused, is_followed

__all__ = [
    "FollowRefused",
    "TitleKey",
    "announce_new_episodes",
    "announce_releases",
    "follow_series",
    "followers_to_tell",
    "is_followed",
    "list_followed_series",
    "list_reminders",
    "remind_of_release",
    "stop_reminding",
    "tell_arrived_films",
    "unfollow_series",
]
