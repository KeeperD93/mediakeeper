from sqlalchemy import Integer, String
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.types import TypeDecorator

from constants.db_limits import MAX_DB_INT


class Base(DeclarativeBase):
    """Declarative base shared by all models (SQLAlchemy 2.x)."""
    pass


def storable(text: str, length: int) -> str:
    """A text without what PostgreSQL has no place for, a null character or half an emoji, and cut to
    the length of its column."""
    return text.replace("\x00", "").encode("utf-8", "ignore").decode()[:length]


class OutsideText(TypeDecorator):
    """A text the application records without choosing it: written as far as it is ``storable``."""

    impl = String
    cache_ok = True

    def __init__(self, length: int):
        super().__init__(length)
        self.length = length

    def process_bind_param(self, value, dialect):
        return value and storable(value, self.length)

    def coerce_compared_value(self, op, value):
        """What a query looks for stays whole."""
        return self.impl


class OutsideNumber(TypeDecorator):
    """A number the application records without choosing it: left empty when its column has no place for it."""

    impl = Integer
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return value if isinstance(value, int) and abs(value) <= MAX_DB_INT else None

    def coerce_compared_value(self, op, value):
        """What a query looks for stays whole."""
        return self.impl
