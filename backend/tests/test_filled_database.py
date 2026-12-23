"""The rows an update is tried on cover every table, and what an update loses is seen."""
import copy

from models.base import Base
from tests._filled_database import ROWS, fill, losses, snapshot


async def test_every_table_gets_rows(db_session):
    connection = await db_session.connection()
    await connection.run_sync(fill)

    held = await connection.run_sync(snapshot)
    empty = sorted(name for name in Base.metadata.tables if not held[name])
    assert not empty, f"Add rows for {empty} to tests/_filled_database.py: updates are tried on them"
    # A renamed column would be left out without a word.
    columns = {(table, column) for table, rows in ROWS.items() for row in rows for column in row}
    unknown = sorted((t, c) for t, c in columns if t not in Base.metadata.tables or c not in Base.metadata.tables[t].c)
    assert not unknown


async def test_what_an_update_loses_is_seen(db_session):
    connection = await db_session.connection()
    await connection.run_sync(fill)
    before = await connection.run_sync(snapshot)
    assert losses(before, before) == []

    after = copy.deepcopy(before)
    del after["news"]["101"], after["watch_parties"]
    after["chat_messages"]["105"][1] = "?????"
    after["users"]["200"] = ["new", "x", "True"]
    after["scheduler_tasks"] = {}
    assert losses(before, after) == [
        "chat_messages: 1 rows changed, ['105']",
        "news: 1 rows gone, ['101']",
        "watch_parties: 1 rows gone, ['101']",
    ]
