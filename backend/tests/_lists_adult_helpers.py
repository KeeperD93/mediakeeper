"""Shared setup for the tests of the adult titles the lists hide. Fictional data only."""
import pytest
from sqlalchemy import select, update

from models.portal.adult_mark import AdultSignal
from models.portal.profile import UserProfile
from models.portal.social import UserListItem
from models.user import User
from services.portal import adult_in_lists

DRAMA, ADULT, TAGGED, WORDED, BARE = 1, 2, 3, 4, 5
KEYWORD_OF_PORNOGRAPHY = 445


def signals(**said) -> dict:
    return {
        "adult": False, "title": "Test Movie", "original_title": "", "overview": "A story.", "genres": [18],
        "keyword_ids": set(), **said,
    }


class Tmdb:
    """What it says of each film, or the error it answers with. ``asked``: each one it was asked about,
    ``patience``: whether whoever asked would wait and ask again."""

    def __init__(self) -> None:
        self.asked: list[int] = []
        self.patience: list[bool] = []
        self.films: dict[int, dict | BaseException] = {
            ADULT: signals(adult=True),
            TAGGED: signals(keyword_ids={KEYWORD_OF_PORNOGRAPHY}),
            WORDED: signals(overview="A pornographic film."),
            BARE: signals(genres=[]),
        }

    async def key(self, db) -> str:
        self.db = db
        return "test-key"

    async def signals(self, _media_type, tmdb_id, _db=None, *, strict, language, patient=False) -> dict:
        assert strict
        assert not self.db.in_transaction(), "a connection is held while TMDB answers"
        self.asked.append(tmdb_id)
        self.patience.append(patient)
        self.language = language
        said = self.films.get(tmdb_id, signals())
        if isinstance(said, BaseException):
            raise said
        return said


@pytest.fixture(autouse=True)
def tmdb(monkeypatch) -> Tmdb:
    tmdb = Tmdb()
    monkeypatch.setattr(adult_in_lists, "get_adult_signals", tmdb.signals)
    monkeypatch.setattr(adult_in_lists, "_get_tmdb_key", tmdb.key)
    monkeypatch.setattr(adult_in_lists, "_unanswered", type(adult_in_lists._unanswered)())
    return tmdb


async def id_of(db, name: str) -> int:
    return await db.scalar(select(User.id).where(User.username == name))


async def shows_adult(db, name: str) -> None:
    await db.execute(update(UserProfile).where(UserProfile.user_id == await id_of(db, name)).values(hide_adult=False))
    await db.commit()


async def from_before(db, list_id: int, *numbers: int) -> None:
    """Titles a list has held since a version that asked nothing about them."""
    db.add_all(
        UserListItem(list_id=list_id, tmdb_id=number, media_type="movie", title=f"Test Movie {number}", poster_url=f"/{number}.jpg")
        for number in numbers
    )
    await db.commit()


async def known(db) -> dict[int, tuple[bool, bool]]:
    """Of each film asked about, whether it is adult, and without genre."""
    rows = await db.scalars(select(AdultSignal).order_by(AdultSignal.tmdb_id).execution_options(populate_existing=True))
    return {one.tmdb_id: (one.is_adult, one.genreless) for one in rows}
