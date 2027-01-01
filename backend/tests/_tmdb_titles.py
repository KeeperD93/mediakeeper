"""TMDB as the lists ask it: the name of a title brought to somebody else's list."""
import pytest

from services.portal import lists_entry


@pytest.fixture
def titles_known_to_tmdb(monkeypatch):
    """Every title below a thousand has a name there; the others are unknown."""
    async def title(_db, tmdb_id, _media_type):
        if tmdb_id >= 1000:
            return None
        return {"title": f"Test Movie {tmdb_id}", "year": 2020, "poster_url": None}

    monkeypatch.setattr(lists_entry, "title_from_tmdb", title)
