"""What a column of the database can hold."""
from typing import Final

# Upper bound of an INTEGER column, every id among them: past it, PostgreSQL refuses the query.
MAX_DB_INT: Final[int] = 2_147_483_647
