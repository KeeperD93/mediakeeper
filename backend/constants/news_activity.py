"""What the members do with the news: the reactions, what is counted, and why one is refused."""
from typing import Final, Literal, get_args

# One smiley each. ``frontend/src/constants/newsActivity.ts`` draws them.
NewsReaction = Literal["like", "love", "laugh", "wow", "sad", "party"]
NEWS_REACTIONS: Final[tuple[str, ...]] = get_args(NewsReaction)

# Openings closer than this are one: clicking in a loop counts nothing more.
NEWS_OPENING_GAP_SECONDS: Final[int] = 10

# Who the administrators list: those who saw a news, opened it, or reacted to it.
NewsAudience = Literal["seen", "opened", "reacted"]
AUDIENCE_PER_PAGE: Final[int] = 50

NEWS_NOT_FOUND: Final[str] = "not_found"
NEWS_OVER: Final[str] = "news_over"
NEWS_REACTIONS_OFF: Final[str] = "news_reactions_off"
NEWS_ANOTHER_ACCOUNT: Final[str] = "news_another_account"
