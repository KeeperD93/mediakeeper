"""Integration tests covering the upload-restore archive validators."""
import io
import zipfile
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from services.backup import create as backup_create
from tests._session_tokens import session_token


def _build_zip(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, payload in entries:
            zf.writestr(name, payload)
    buf.seek(0)
    return buf


def _build_legitimate_backup_zip():
    return _build_zip(
        [
            ("manifest.json", b'{"version":"1.1","components":{}}'),
            ("settings.json", b"{}"),
        ]
    )


def _auth_admin(client, admin_user):
    client.cookies.set(
        "mk_token",
        session_token(admin_user.username, "admin"),
    )


@pytest.mark.asyncio
async def test_upload_restore_rejects_non_zip_magic_bytes(client, admin_user):
    """A file whose extension is .zip but whose body is not a ZIP archive
    must be refused before the restore pipeline is invoked."""
    _auth_admin(client, admin_user)
    payload = b"this is plain text pretending to be a zip"
    resp = await client.post(
        "/api/backup/upload-restore",
        files={"file": ("backup.zip", payload, "application/zip")},
    )
    assert resp.status_code == 400
    assert resp.json()["detail"] == "invalid_archive_format"


@pytest.mark.asyncio
async def test_upload_restore_rejects_unknown_archive_entry(client, admin_user):
    """An archive that contains an entry outside the backup whitelist must
    be refused — no restore must happen."""
    _auth_admin(client, admin_user)
    buf = _build_zip(
        [
            ("manifest.json", b'{"version":"1.1"}'),
            ("malicious.bin", b"\x00\x01"),
        ]
    )
    with patch(
        "api.backup._restore.restore_backup", new=AsyncMock()
    ) as mock_restore:
        resp = await client.post(
            "/api/backup/upload-restore",
            files={"file": ("backup.zip", buf.getvalue(), "application/zip")},
        )
    assert resp.status_code == 400
    assert resp.json()["detail"] == "unknown_archive_entry"
    mock_restore.assert_not_called()


@pytest.mark.asyncio
async def test_upload_restore_rejects_path_traversal_namelist(
    client, admin_user
):
    """Traversal entries must trigger ``unsafe_archive_path`` regardless of
    whether the rest of the namelist is valid."""
    _auth_admin(client, admin_user)
    buf = _build_zip(
        [
            ("manifest.json", b'{"version":"1.1"}'),
            ("../escape.txt", b"x"),
        ]
    )
    with patch(
        "api.backup._restore.restore_backup", new=AsyncMock()
    ) as mock_restore:
        resp = await client.post(
            "/api/backup/upload-restore",
            files={"file": ("backup.zip", buf.getvalue(), "application/zip")},
        )
    assert resp.status_code == 400
    assert resp.json()["detail"] == "unsafe_archive_path"
    mock_restore.assert_not_called()


@pytest.mark.asyncio
async def test_upload_restore_rejects_empty_archive(client, admin_user):
    """A ZIP container with no entries cannot be a backup — refuse early."""
    _auth_admin(client, admin_user)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as _:
        pass
    buf.seek(0)
    resp = await client.post(
        "/api/backup/upload-restore",
        files={"file": ("backup.zip", buf.getvalue(), "application/zip")},
    )
    assert resp.status_code == 400
    assert resp.json()["detail"] == "archive_empty"


@pytest.mark.asyncio
async def test_upload_restore_rejects_extreme_compression_ratio(
    client, admin_user
):
    """Per-entry uncompressed/compressed ratio above the configured cap is
    a zip-bomb signal — refused before any payload is read."""
    _auth_admin(client, admin_user)
    big_payload = b"A" * (256 * 1024)  # ~256 KiB of 'A' compresses to a few hundred bytes.
    buf = _build_zip([("settings.json", big_payload)])
    with patch(
        "api.backup._restore.restore_backup", new=AsyncMock()
    ) as mock_restore:
        resp = await client.post(
            "/api/backup/upload-restore",
            files={"file": ("backup.zip", buf.getvalue(), "application/zip")},
        )
    assert resp.status_code == 400
    assert resp.json()["detail"] == "archive_compression_ratio_suspicious"
    mock_restore.assert_not_called()


@pytest.mark.asyncio
async def test_upload_restore_accepts_legitimate_backup(client, admin_user):
    """A whitelisted, well-formed archive must reach the restore pipeline."""
    _auth_admin(client, admin_user)
    buf = _build_legitimate_backup_zip()
    with patch(
        "api.backup._restore.restore_backup",
        new=AsyncMock(return_value={"settings": "ok"}),
    ) as mock_restore:
        resp = await client.post(
            "/api/backup/upload-restore",
            files={"file": ("backup.zip", buf.getvalue(), "application/zip")},
        )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["success"] is True
    assert body["results"] == {"settings": "ok"}
    mock_restore.assert_called_once()


@pytest.mark.asyncio
async def test_upload_restore_still_rejects_wrong_extension(
    client, admin_user
):
    """Existing extension guard must keep rejecting non-.zip filenames so
    the new validators do not accidentally widen the surface."""
    _auth_admin(client, admin_user)
    resp = await client.post(
        "/api/backup/upload-restore",
        files={"file": ("backup.tar", b"unused", "application/octet-stream")},
    )
    assert resp.status_code == 400
    assert resp.json()["detail"] == "file_must_be_zip"


async def _restore_settings(client, archive: Path, folder: Path, *, upload: bool):
    """Put the settings back, from the list of the screen or from a file of the computer."""
    if upload:
        return await client.post(
            "/api/backup/upload-restore",
            files={"file": (archive.name, archive.read_bytes(), "application/zip")},
            data={"components": '{"settings": true}'},
        )
    with patch("api.backup._restore.resolve_backup_dir", AsyncMock(return_value=folder)):
        return await client.post(
            "/api/backup/restore", json={"filename": archive.name, "components": {"settings": True}},
        )


@pytest.mark.parametrize("upload", [False, True])
@pytest.mark.asyncio
async def test_the_screen_takes_back_what_the_application_made(
    authed_client, db_session, workspace_tmp_path, monkeypatch, upload,
):
    """The database and the log files are not read there: neither their size nor how well they
    compress is a reason to refuse the settings beside them."""
    monkeypatch.setenv("BACKUP_PATH", str(workspace_tmp_path))
    logs = workspace_tmp_path / "logs"
    logs.mkdir()
    (logs / "mediakeeper.txt").write_text("the same line\n" * 60_000, encoding="utf-8")
    monkeypatch.setattr(backup_create, "LOG_DIR", logs)
    dump = b"1\t\\N\t\\N\tfalse\n" * 100_000
    monkeypatch.setattr(backup_create, "dump_database", AsyncMock(return_value=dump))
    monkeypatch.setattr("api.backup._restore.MAX_BACKUP_UNCOMPRESSED_BYTES", len(dump) // 2)
    made = await backup_create.create_backup(db_session, components={"logs": True})
    assert made.failed == ()

    resp = await _restore_settings(authed_client, made.path, workspace_tmp_path, upload=upload)

    assert resp.status_code == 200, resp.text
    assert resp.json()["results"]["settings"] == "ok"


@pytest.mark.parametrize("part", ["manifest", "settings", "preferences", "scheduler", "watchlist"])
@pytest.mark.asyncio
async def test_all_the_restore_reads_is_still_measured(authed_client, workspace_tmp_path, part):
    path = workspace_tmp_path / "mediakeeper_backup_20270101_000000.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{part}.json", b" " * (256 * 1024))

    resp = await _restore_settings(authed_client, path, workspace_tmp_path, upload=False)

    assert resp.status_code == 400
    assert resp.json()["detail"] == "archive_compression_ratio_suspicious"
