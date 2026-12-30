"""What names a title in an answer to the portal."""


def title_key(media_type: str, tmdb_id: int) -> str:
    """TMDB numbers movies and series apart: a number alone may name one of each."""
    return f"{media_type}:{tmdb_id}"
