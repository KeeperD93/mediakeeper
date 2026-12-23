import pytest

from services.logs import MAX_LOG_LINES
from tests._session_tokens import session_token


@pytest.mark.asyncio
async def test_logs_read_rejects_more_than_max_lines(client, admin_user):
    client.cookies.set("mk_token", session_token(admin_user.username, "admin"))

    resp = await client.get(f"/api/logs/read/mediakeeper.txt?lines={MAX_LOG_LINES + 1}")

    assert resp.status_code == 422
