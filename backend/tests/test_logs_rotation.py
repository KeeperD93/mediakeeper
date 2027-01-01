"""The logs of the application and those of the media server: a file a week, and the last ones kept."""
import logging
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

import pytest

from core import app_startup
from services.logs import _config, _files, _rotation, rotate_logs_if_needed

NOW = datetime(2026, 5, 20, 12, tzinfo=UTC)
OURS, EMBY = "mediakeeper.txt", "emby.txt"


@pytest.fixture
def folder(workspace_tmp_path, monkeypatch) -> Path:
    """Where they are, on 20 May 2026 at noon. It is not there yet."""
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW

    folder = workspace_tmp_path / "logs"
    for module in (_config, _files, _rotation):
        monkeypatch.setattr(module, "LOG_DIR", folder)
    monkeypatch.setattr(_rotation, "datetime", Clock)
    return folder


def _write(folder: Path, name: str, text: str = "one line\n", *, begun: timedelta | str | None = None, changed: timedelta = timedelta()) -> Path:
    """``begun``: how long ago, or what the file that says so holds. ``changed``: how long ago it was last written."""
    folder.mkdir(exist_ok=True)
    path = folder / name
    path.write_text(text, encoding="utf-8")
    at = (NOW - changed).timestamp()
    os.utime(path, (at, at))
    if begun is not None:
        (folder / f".{name}.start").write_text(begun if isinstance(begun, str) else (NOW - begun).isoformat())
    return path


def _held(folder: Path) -> dict[str, str]:
    return {path.name: path.read_text(encoding="utf-8") for path in folder.glob("*.txt")}


def test_a_week_old_file_is_put_away_and_another_begins(folder):
    _write(folder, OURS, "of the week\n", begun=timedelta(days=7))
    _write(folder, EMBY, "of the server\n", begun=timedelta(days=6, hours=23))
    for _ in range(2):  # the new one is not a week old
        rotate_logs_if_needed()
        assert _held(folder) == {"mediakeeper_2026-05-13_2026-05-20.txt": "of the week\n", OURS: "", EMBY: "of the server\n"}


def test_both_files_are_put_away_when_it_is_time(folder):
    for name in (OURS, EMBY):
        _write(folder, name, f"{name}\n", begun=timedelta(days=30))
    rotate_logs_if_needed()
    assert _held(folder) == {
        "mediakeeper_2026-04-20_2026-05-20.txt": f"{OURS}\n", "emby_2026-04-20_2026-05-20.txt": f"{EMBY}\n", OURS: "", EMBY: "",
    }


@pytest.mark.parametrize(("lines", "put_away"), [(9, False), (10, True)])
def test_a_file_too_long_does_not_wait_for_the_end_of_the_week(folder, monkeypatch, lines, put_away):
    monkeypatch.setattr(_rotation, "MAX_LOG_LINES", 10)
    path = _write(folder, OURS, "line\n" * lines, begun=timedelta(days=3))
    path.write_bytes(path.read_bytes().replace(b"line", b"li\xffe", 1))  # half a character stops no count
    rotate_logs_if_needed()
    assert (path.read_bytes() == b"") is put_away
    assert len(_files.get_log_files()) == 1 + put_away


@pytest.mark.parametrize(("size", "put_away"), [(99, False), (100, True)])
def test_a_file_too_big_does_not_wait_either(folder, monkeypatch, size, put_away):
    """Whatever the number of its lines, that are not even counted: that would read it all."""
    monkeypatch.setattr(_rotation, "MAX_LOG_BYTES", 100)
    counted = Mock(side_effect=open)
    monkeypatch.setattr(_rotation, "open", counted, raising=False)
    for name in (OURS, EMBY):
        _write(folder, name, "x" * size, begun=timedelta(days=3))
    rotate_logs_if_needed()
    assert [(folder / name).stat().st_size for name in (OURS, EMBY)] == [0 if put_away else size] * 2
    assert counted.call_count == (0 if put_away else 2)
    if put_away:
        assert _held(folder)["mediakeeper_2026-05-17_2026-05-20.txt"] == "x" * size


def test_a_file_nobody_dated_counts_from_its_last_line(folder):
    """As the first time the application starts with it. From then on its beginning is written down."""
    _write(folder, OURS, changed=timedelta(days=2))
    _write(folder, EMBY, changed=timedelta(days=9))
    rotate_logs_if_needed()
    assert _held(folder) == {OURS: "one line\n", "emby_2026-05-11_2026-05-20.txt": "one line\n", EMBY: ""}
    assert (folder / f".{OURS}.start").read_text() == (NOW - timedelta(days=2)).isoformat()


@pytest.mark.parametrize(("begun", "put_away"), [("2026-05-01T00:00:00", True), ("2026-05-19T00:00:00", False), ("nonsense", False), ("", False)])
def test_a_beginning_without_its_zone_or_that_nobody_can_read(folder, begun, put_away):
    _write(folder, OURS, begun=begun)
    rotate_logs_if_needed()
    assert (_held(folder)[OURS] == "") is put_away


def test_a_file_filled_the_day_it_began_bears_that_day(folder, monkeypatch):
    monkeypatch.setattr(_rotation, "MAX_LOG_LINES", 1)
    _write(folder, OURS, begun=timedelta(hours=1))
    rotate_logs_if_needed()
    assert _held(folder) == {"mediakeeper_2026-05-20_2026-05-20.txt": "one line\n", OURS: ""}


@pytest.fixture
def two_processes(folder, monkeypatch):
    """That of the pages and that of the tasks, writing in one file as they do."""
    monkeypatch.setattr(app_startup, "LOG_DIR", folder)
    monkeypatch.setattr(app_startup, "_file_handler", None)
    folder.mkdir()
    root, writers = logging.getLogger(), []
    others, level = list(root.handlers), root.level
    for _ in range(2):
        app_startup.setup_logging()
        writers.append(app_startup._file_handler)
    yield writers
    root.setLevel(level)
    for handler in writers:
        handler.close()
        if handler not in others:
            root.removeHandler(handler)


@pytest.mark.skipif(sys.platform == "win32", reason="Windows does not move a file a program holds open")
def test_what_is_written_after_a_rotation_is_in_the_new_file(folder, two_processes):
    """Not under the name of the one put away, by whichever process it was."""
    def say(text: str) -> None:
        for handler in two_processes:
            handler.handle(logging.LogRecord("mediakeeper", logging.INFO, "", 0, text, None, None))

    def lines(name: str) -> int:
        return (folder / name).read_text(encoding="utf-8").count("\n")

    (folder / f".{OURS}.start").write_text((NOW - timedelta(days=7)).isoformat())
    say("before")
    rotate_logs_if_needed()
    away = "mediakeeper_2026-05-13_2026-05-20.txt"
    put_away = lines(away)
    say("after")
    assert lines(away) == put_away
    assert (folder / OURS).read_text(encoding="utf-8").count('"after"') == 2


def test_a_new_file_that_cannot_be_opened_stops_nobody(folder, two_processes, monkeypatch, capsys):
    """The page that was writing a line goes on, and the next lines are written once it can be."""
    log = logging.getLogger("mediakeeper")
    with monkeypatch.context() as meanwhile:
        for handler in two_processes:
            handler.dev = None  # as after a rotation
            meanwhile.setattr(handler, "_open", Mock(side_effect=PermissionError("read only")))
        log.warning("lost")
    log.warning("written")
    assert "read only" in capsys.readouterr().err
    text = (folder / OURS).read_text(encoding="utf-8")
    assert (text.count('"lost"'), text.count('"written"')) == (0, 2)


def test_what_was_put_away_the_same_day_is_not_written_over(folder, monkeypatch):
    monkeypatch.setattr(_rotation, "MAX_LOG_LINES", 1)
    for text in ("first\n", "second\n", "third\n"):
        _write(folder, OURS, text, begun=timedelta(days=3))
        rotate_logs_if_needed()
    assert sorted(_held(folder).values()) == ["", "first\n", "second\n", "third\n"]


def test_the_oldest_files_are_let_go_of(folder):
    """Ten are kept with the one being written, by the date of their last line. Those of the media server and
    what is none of them stay."""
    for days in range(1, 13):
        _write(folder, f"mediakeeper_{days:02}.txt", changed=timedelta(days=days))
        _write(folder, f"emby_{days:02}.txt", changed=timedelta(days=days))
    kept_apart = {"mediakeeper_notes.md": "notes\n", "mediakeeper.txt.bak": "copy\n"}
    for name, text in kept_apart.items():
        _write(folder, name, text, changed=timedelta(days=99))
    _write(folder, OURS, begun=timedelta(days=7))

    rotate_logs_if_needed()
    ours = sorted(name for name in _held(folder) if name.startswith("mediakeeper"))
    assert ours == [OURS, *(f"mediakeeper_{days:02}.txt" for days in range(1, 9)), "mediakeeper_2026-05-13_2026-05-20.txt"]
    assert len([name for name in _held(folder) if name.startswith("emby")]) == 12
    assert all((folder / name).read_text() == text for name, text in kept_apart.items())


def test_a_file_that_cannot_be_moved_loses_nothing(folder, monkeypatch, caplog):
    """Another program holds it, or the disk is read only. The other one is put away all the same."""
    move = Path.rename

    def held(path: Path, target: Path) -> Path:
        if path.name == OURS:
            raise PermissionError("held by another program")
        return move(path, target)

    for name in (OURS, EMBY):
        _write(folder, name, f"{name}\n", begun=timedelta(days=7))
    with monkeypatch.context() as meanwhile:
        meanwhile.setattr(Path, "rename", held)
        rotate_logs_if_needed()
    assert _held(folder) == {OURS: f"{OURS}\n", "emby_2026-05-13_2026-05-20.txt": f"{EMBY}\n", EMBY: ""}
    assert "held by another program" in caplog.text

    rotate_logs_if_needed()  # its beginning was not forgotten: it goes as soon as it can
    assert _held(folder)[OURS] == ""


def test_an_old_file_that_cannot_be_deleted_leaves_the_others_go(folder, monkeypatch):
    delete = Path.unlink

    def held(path: Path, missing_ok: bool = False) -> None:
        if path.name == "mediakeeper_12.txt":
            raise PermissionError("held by another program")
        delete(path, missing_ok)

    monkeypatch.setattr(Path, "unlink", held)
    for days in range(1, 13):
        _write(folder, f"mediakeeper_{days:02}.txt", changed=timedelta(days=days))
    _write(folder, OURS, begun=timedelta(days=7))
    rotate_logs_if_needed()
    left = _held(folder)
    assert (len(left), "mediakeeper_12.txt" in left, "mediakeeper_11.txt" in left) == (11, True, False)


def test_nothing_was_ever_written(folder):
    rotate_logs_if_needed()
    assert list(folder.iterdir()) == []


async def test_the_page_offers_the_files_put_away_and_reads_them(folder, authed_client):
    """The one being written first."""
    _write(folder, OURS, "older\nnewer\n", begun=timedelta(days=7), changed=timedelta(hours=1))
    rotate_logs_if_needed()
    files = (await authed_client.get("/api/logs/files")).json()["files"]
    assert [one["filename"] for one in files] == [OURS, "mediakeeper_2026-05-13_2026-05-20.txt"]
    away = (await authed_client.get(f"/api/logs/read/{files[1]['filename']}")).json()
    assert (away["lines"], away["total_lines"]) == (["newer", "older"], 2)
