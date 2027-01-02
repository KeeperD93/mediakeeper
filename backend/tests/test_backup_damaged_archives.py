"""An archive that cannot be read is refused as such, and nothing is written: the administrator
looks for another one, not for a fault of MediaKeeper."""
import json
import struct
import zipfile
from pathlib import Path

import pytest

from services.backup import restore
from services.settings import get_setting, set_setting

NAME = "mediakeeper_backup_20270101_000000.zip"
SETTINGS = json.dumps({"emby.url": "http://emby.test:8096", "notes": "a line of settings " * 40})


def _archive(method: int = zipfile.ZIP_DEFLATED, settings: str | bytes = SETTINGS) -> bytearray:
    path = Path(NAME)
    with zipfile.ZipFile(path, "w", method) as zf:
        zf.writestr("settings.json", settings)
    return bytearray(path.read_bytes())


def _damaged(method: int, at: int = 40) -> bytes:
    """One byte changed in the data, as on a disk that ages."""
    data = _archive(method)
    data[data.find(b"settings.json") + len("settings.json") + at] ^= 0xFF
    return bytes(data)


def _with_header(field: int, value: int) -> bytes:
    """Another value in both headers of the entry, ``field`` being its place in the first one."""
    data = _archive()
    for magic, at in ((b"PK\x03\x04", field), (b"PK\x01\x02", field + 2)):
        start = data.find(magic) + at
        data[start:start + 2] = struct.pack("<H", value)
    return bytes(data)


def _with_index_elsewhere() -> bytes:
    """The place of the index, told at the very end, sends the reading before the start of the file."""
    data = _archive()
    data[data.rfind(b"PK\x05\x06") + 19] ^= 0x80
    return bytes(data)


CANNOT_BE_READ = {
    "damaged": lambda: _damaged(zipfile.ZIP_DEFLATED),
    "damaged at the start of the data": lambda: _damaged(zipfile.ZIP_DEFLATED, at=0),
    "damaged, stored as it is": lambda: _damaged(zipfile.ZIP_STORED),
    "damaged, packed with bzip2": lambda: _damaged(zipfile.ZIP_BZIP2),
    "damaged, packed with lzma": lambda: _damaged(zipfile.ZIP_LZMA),
    "damaged in its index": _with_index_elsewhere,
    "cut short": lambda: bytes(_archive()[:-40]),
    "locked by a password": lambda: _with_header(6, 1),
    "packed with Deflate64": lambda: _with_header(8, 9),
    "of a later format": lambda: _with_header(4, 99),
    "settings cut short": lambda: bytes(_archive(settings='{"emby.url": ')),
}


def _in_the_folder(data: bytes) -> None:
    Path(NAME).write_bytes(data)


@pytest.fixture(autouse=True)
def backup_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("BACKUP_PATH", str(tmp_path))


async def _restore(client, data: bytes, *, upload: bool):
    if upload:
        return await client.post(
            "/api/backup/upload-restore",
            files={"file": ("backup.zip", data, "application/zip")},
            data={"components": '{"settings": true}'},
        )
    _in_the_folder(data)
    return await client.post("/api/backup/restore", json={"filename": NAME, "components": {"settings": True}})


@pytest.mark.parametrize("upload", [False, True])
@pytest.mark.parametrize("case", CANNOT_BE_READ)
async def test_it_is_refused_as_an_invalid_archive(authed_client, db_session, case, upload):
    await set_setting(db_session, "emby.url", "http://before.test:8096")

    resp = await _restore(authed_client, CANNOT_BE_READ[case](), upload=upload)

    assert (resp.status_code, resp.json()) == (400, {"detail": "invalid_archive_format"})
    db_session.expire_all()
    assert await get_setting(db_session, "emby.url") == "http://before.test:8096"


async def test_the_log_says_why_without_the_settings(authed_client, caplog):
    await _restore(authed_client, bytes(_archive(settings=b'{"note": "private \xff"}')), upload=False)

    assert "cannot be read: UnicodeDecodeError" in caplog.text
    assert "private" not in caplog.text


def test_a_disk_that_fails_is_not_blamed_on_the_archive(tmp_path, monkeypatch):
    _in_the_folder(_archive())

    def read(*_args):
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(zipfile.ZipFile, "read", read)

    with pytest.raises(OSError, match="Input/output"):
        restore._read_restore_plan(tmp_path / NAME, {"settings": True})
