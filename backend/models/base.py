from sqlalchemy import String
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.types import TypeDecorator


class Base(DeclarativeBase):
    """Declarative base shared by all models (SQLAlchemy 2.x)."""
    pass


class OutsideText(TypeDecorator):
    """A text the application records without choosing it: written without what PostgreSQL has no
    place for, a null character or half an emoji, and cut to the length of the column."""

    impl = String
    cache_ok = True

    def __init__(self, length: int):
        super().__init__(length)
        self.length = length

    def process_bind_param(self, value, dialect):
        return value and value.replace("\x00", "").encode("utf-8", "ignore").decode()[:self.length]

    def coerce_compared_value(self, op, value):
        """What a query looks for stays whole."""
        return self.impl
