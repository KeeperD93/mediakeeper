"""The empty tables of the application, built once per process and then copied.

Creating and dropping them took some 70 ms, before and after every one of
several thousand tests. Copying a database that already holds them takes less
than one.
"""
import sqlite3
from functools import cache

import sqlalchemy as sa

from models.base import Base


@cache
def empty_schema() -> bytes:
    """A SQLite database file, tables and indexes in place and no row."""
    conn = sqlite3.connect(":memory:")
    Base.metadata.create_all(sa.create_engine("sqlite://", creator=lambda: conn))
    return conn.serialize()


class ConnectionWithTables(sqlite3.Connection):
    """An in-memory database that starts out with the empty tables."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.deserialize(empty_schema())
