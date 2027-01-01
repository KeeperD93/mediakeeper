"""Polls: who they ask, what may be asked and answered, and why something is refused."""
from typing import Final, Literal, get_args

AUDIENCE_EVERYONE: Final = "everyone"
AUDIENCE_STAFF: Final = "staff"
AUDIENCE_ADMINS: Final = "admins"
AUDIENCE_MODERATORS: Final = "moderators"
PollAudience = Literal["everyone", "staff", "admins", "moderators"]
POLL_AUDIENCES: Final[tuple[str, ...]] = get_args(PollAudience)

# How long a poll stays open, in hours, and for how many days its result shows once it is over.
PollHours = Literal[12, 24, 168, 360, 720]
ResultDays = Literal[1, 3, 7, 15, 30]
RESULT_DAYS: Final[tuple[int, ...]] = get_args(ResultDays)

MAX_OPEN_POLLS: Final[int] = 3
# Next to the open ones, the latest first.
MAX_RESULTS_SHOWN: Final[int] = 3
ANSWERS_PER_PAGE: Final[int] = 20

# Polls that last at least this long are recalled to whoever did not answer, once a day from that hour
# on the clock of the instance.
REMINDED_FROM_DAYS: Final[int] = 7
REMINDER_HOUR: Final[int] = 10

QUESTION_MAX_CHARS: Final[int] = 200
DESCRIPTION_MAX_CHARS: Final[int] = 1000
OPTION_MAX_CHARS: Final[int] = 100
MIN_OPTIONS: Final[int] = 2
MAX_OPTIONS: Final[int] = 10
ANSWER_MAX_CHARS: Final[int] = 500

# Why a poll or an answer was not saved, worded by the screens.
POLL_NOT_FOUND: Final[str] = "poll_not_found"
POLL_QUESTION_MISSING: Final[str] = "poll_question_missing"
POLL_INVALID_OPTIONS: Final[str] = "poll_invalid_options"
POLL_INVALID_SETTINGS: Final[str] = "poll_invalid_settings"
POLL_ALREADY_OPEN: Final[str] = "poll_already_open"
POLL_TOO_MANY_OPEN: Final[str] = "poll_too_many_open"
POLL_HAS_ANSWERS: Final[str] = "poll_has_answers"
POLL_CHANGED: Final[str] = "poll_changed"
POLL_OVER: Final[str] = "poll_over"
POLL_INVALID_CHOICE: Final[str] = "poll_invalid_choice"
POLL_INVALID_KEY: Final[str] = "poll_invalid_key"
POLL_TEXT_MISSING: Final[str] = "poll_text_missing"
POLL_TEXT_NOT_FOUND: Final[str] = "poll_text_not_found"
POLL_ANSWERED_ELSEWHERE: Final[str] = "poll_answered_elsewhere"
POLL_ANOTHER_ACCOUNT: Final[str] = "poll_another_account"
POLL_ANSWER_FAILED: Final[str] = "poll_answer_failed"
