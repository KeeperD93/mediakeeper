"""The rows an update is tried on cover every table, and what an update loses is seen."""
import copy
import logging

from models.base import Base
from models.portal.social import VALID_PRIVACY
from services.portal.achievements import check_all_achievements, seed_achievements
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


async def test_the_rows_read_as_what_the_server_writes(db_session, caplog):
    """An image is started on them: a value nobody writes would stop its tasks. The trophies
    read what these members watched, asked for and wrote."""
    connection = await db_session.connection()
    await connection.run_sync(fill)
    await seed_achievements(db_session)

    assert all([await check_all_achievements(db_session, member) for member in (101, 105, 107)])
    assert [record.getMessage() for record in caplog.records if record.levelno >= logging.ERROR] == []
    assert {row["privacy"] for row in ROWS["user_lists"] if "privacy" in row} <= VALID_PRIVACY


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
