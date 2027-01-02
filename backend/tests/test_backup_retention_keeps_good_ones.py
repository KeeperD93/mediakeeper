"""The clean-up never deletes the backups one would go back to.

"Keep the last N" counts the complete ones only, each kind apart: a part that fails for a few hours leaves
an incomplete archive per try, and they used to push every good backup out. Whatever the
setting, the last backup that holds the database stays, and so does one that cannot be read.
"""
import json
import zipfile
from pathlib import Path

import pytest

from services.backup import listing
from services.backup.listing import apply_retention_for_setting
from tests._backup_archives import aged, remaining, write_archive

KEEP_3 = -3
THIRTY_DAYS = 30


def test_incomplete_backups_do_not_push_the_good_ones_out(tmp_path):
    for day in (3, 2, 1):
        write_archive(tmp_path, f"good{day}", age_days=day)
    for attempt in range(5, 0, -1):
        write_archive(tmp_path, f"partial{attempt}", age_days=attempt / 48, failed=["preferences"])
    write_archive(tmp_path, "recovered")

    removed = apply_retention_for_setting(KEEP_3, tmp_path)

    assert removed == 1
    assert {n for n in remaining(tmp_path) if not n.startswith("partial")} == {"recovered", "good1", "good2"}


@pytest.mark.parametrize("setting", [-1, -2, THIRTY_DAYS])
def test_the_one_just_made_is_the_newest_whatever_the_dates_say(tmp_path, setting):
    """The clock was ahead when the others were made, or they come from a machine that is."""
    for days in (400, 401):
        write_archive(tmp_path, f"ahead{days}", age_days=-days)
    made = write_archive(tmp_path, "made")

    apply_retention_for_setting(setting, tmp_path, made)

    assert "made" in remaining(tmp_path)


def test_the_backup_another_program_makes_meanwhile_is_left_to_it(tmp_path):
    """The screen and the scheduler can end one together: each took the other's for an older one, and
    neither was left."""
    ours = write_archive(tmp_path, "by_hand", age_days=1 / 86400)
    write_archive(tmp_path, "scheduled")

    apply_retention_for_setting(-1, tmp_path, ours)

    assert remaining(tmp_path) == {"by_hand", "scheduled"}


def test_nothing_goes_once_the_other_program_took_ours(tmp_path):
    write_archive(tmp_path, "ahead", age_days=-400)
    write_archive(tmp_path, "scheduled")

    assert apply_retention_for_setting(-1, tmp_path, tmp_path / "mediakeeper_backup_by_hand.zip") == 0


def test_files_dated_in_the_future_push_no_good_backup_out(tmp_path):
    for days in (400, 401, 402):
        write_archive(tmp_path, f"ahead{days}", age_days=-days)
    for day in (3, 2, 1):
        write_archive(tmp_path, f"good{day}", age_days=day)
    made = write_archive(tmp_path, "made")

    apply_retention_for_setting(KEEP_3, tmp_path, made)

    assert {n for n in remaining(tmp_path) if not n.startswith("ahead")} == {"made", "good1", "good2"}


@pytest.mark.parametrize("setting", [-1, THIRTY_DAYS])
def test_a_link_to_the_last_backup_is_not_a_backup(tmp_path, setting):
    last = write_archive(tmp_path, "20260101_120000", age_days=40)
    try:
        (tmp_path / "mediakeeper_backup_latest.zip").symlink_to(last)
    except OSError:
        pytest.skip("this system does not let a program make a link")

    apply_retention_for_setting(setting, tmp_path)

    assert last.exists()
    # Deleted from the screen, a link would take the real one with it.
    assert [one["filename"] for one in listing.list_backups(tmp_path)] == [last.name]


def test_a_folder_that_cannot_be_read_is_not_taken_for_an_empty_one(tmp_path):
    """The clean-up would do nothing, and the log would not say so."""
    with pytest.raises(OSError):
        apply_retention_for_setting(KEEP_3, tmp_path / "gone")


def test_an_incomplete_backup_older_than_the_ones_kept_goes(tmp_path):
    write_archive(tmp_path, "partial_old", age_days=5, failed=["watchlist"])
    for day in (3, 2, 1):
        write_archive(tmp_path, f"good{day}", age_days=day)

    assert apply_retention_for_setting(KEEP_3, tmp_path) == 1
    assert remaining(tmp_path) == {"good1", "good2", "good3"}


def test_a_backup_missing_only_its_log_files_counts(tmp_path):
    write_archive(tmp_path, "older", age_days=2)
    write_archive(tmp_path, "newer", age_days=1, failed=["logs"])

    assert apply_retention_for_setting(-1, tmp_path) == 1
    assert remaining(tmp_path) == {"newer"}


def test_a_backup_without_the_list_of_failures_counts_when_it_holds_the_database(tmp_path):
    """Its manifest said the database was in, even when its export had failed."""
    write_archive(tmp_path, "oldest", age_days=6, failed=None)
    write_archive(tmp_path, "good", age_days=5)
    write_archive(tmp_path, "old_with", age_days=4, failed=None)
    write_archive(tmp_path, "old_without", age_days=3, failed=None, database=False)

    assert apply_retention_for_setting(-2, tmp_path) == 1
    assert remaining(tmp_path) == {"good", "old_with", "old_without"}


@pytest.mark.parametrize(("setting", "gone"), [
    (-1, {"settings_old"}), (THIRTY_DAYS, {"settings_old", "database_older"}),
])
def test_the_last_backup_holding_the_database_stays(tmp_path, setting, gone):
    """Even once the database is no longer among the parts asked for. By count, the last complete
    one that holds it stays too."""
    write_archive(tmp_path, "database_older", age_days=90)
    write_archive(tmp_path, "database_last", age_days=80, failed=["watchlist"])
    write_archive(tmp_path, "settings_old", age_days=70, database=False)
    write_archive(tmp_path, "settings_only", age_days=1, database=False)

    assert apply_retention_for_setting(setting, tmp_path) == len(gone)
    assert remaining(tmp_path) == {"database_older", "database_last", "settings_old", "settings_only"} - gone


@pytest.mark.parametrize("setting", [-1, THIRTY_DAYS])
def test_a_database_backup_goes_once_a_newer_one_holds_it(tmp_path, setting):
    write_archive(tmp_path, "older", age_days=90)
    write_archive(tmp_path, "newer", age_days=1)

    assert apply_retention_for_setting(setting, tmp_path) == 1
    assert remaining(tmp_path) == {"newer"}


@pytest.mark.parametrize("setting", [-1, THIRTY_DAYS])
def test_the_last_backup_that_holds_the_key_stays(tmp_path, setting):
    """MediaKeeper can no longer read the file of its key: nothing it saves since then holds it, and
    the secrets of the database could not be read on another machine."""
    write_archive(tmp_path, "older_with_key", age_days=50, key=True)
    write_archive(tmp_path, "with_key", age_days=40, key=True)
    for day in (3, 2, 1):
        write_archive(tmp_path, f"without{day}", age_days=day)

    apply_retention_for_setting(setting, tmp_path)

    assert {name for name in remaining(tmp_path) if "key" in name} == {"with_key"}


def test_an_empty_dump_is_not_the_database(tmp_path):
    write_archive(tmp_path, "good", age_days=60)
    with zipfile.ZipFile(tmp_path / "mediakeeper_backup_empty.zip", "w") as zf:
        zf.writestr("pg_dump.sql", "")
        zf.writestr("manifest.json", "{}")

    assert apply_retention_for_setting(THIRTY_DAYS, tmp_path) == 0


def test_a_backup_that_cannot_be_deleted_does_not_hold_the_others(tmp_path, monkeypatch, caplog):
    for day in (4, 3, 2, 1):
        write_archive(tmp_path, f"good{day}", age_days=day)
    real_unlink = Path.unlink

    def unlink(self, missing_ok=False):
        if self.name == "mediakeeper_backup_good3.zip":
            raise PermissionError(self)
        real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", unlink)

    assert apply_retention_for_setting(-1, tmp_path) == 2
    assert remaining(tmp_path) == {"good1", "good3"}
    assert "good3.zip could not be removed" in caplog.text


def _cut_short(path):
    path.write_bytes(path.read_bytes()[:40])


def _no_manifest(path):
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("pg_dump.sql", "SELECT 1;")


def _manifest(content):
    def rewrite(path):
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr("manifest.json", content)
    return rewrite


UNREADABLE = {
    "cut short": _cut_short,
    "no manifest": _no_manifest,
    "manifest that is not JSON": _manifest("{"),
    "manifest that is a list": _manifest("[]"),
    "failures that are not a list": _manifest(json.dumps({"failed": "logs"})),
    "failures that are not names": _manifest(json.dumps({"failed": [{"part": "logs"}]})),
}


@pytest.mark.parametrize("damage", UNREADABLE)
@pytest.mark.parametrize("setting", [-1, THIRTY_DAYS])
def test_a_backup_that_cannot_be_read_stays_and_counts_for_nothing(tmp_path, setting, damage):
    write_archive(tmp_path, "older", age_days=60)
    write_archive(tmp_path, "good", age_days=50)
    unreadable = write_archive(tmp_path, "unreadable", age_days=40)
    UNREADABLE[damage](unreadable)
    aged(unreadable, 40)

    assert apply_retention_for_setting(setting, tmp_path) == 1
    assert remaining(tmp_path) == {"good", "unreadable"}


def test_backups_with_an_unreadable_one_are_still_listed(tmp_path):
    _manifest("[]")(write_archive(tmp_path, "unreadable"))
    write_archive(tmp_path, "good")

    assert {b["filename"] for b in listing.list_backups(tmp_path)} == {
        "mediakeeper_backup_good.zip", "mediakeeper_backup_unreadable.zip",
    }
    assert [b["components"] for b in listing.list_backups(tmp_path)] == [{}, {"pg_dump": True}]


def test_the_database_stays_when_an_administrator_deletes_the_newer_one_meanwhile(tmp_path, monkeypatch):
    """The pages and the tasks may be two programs: no lock is shared between them."""
    older = write_archive(tmp_path, "older", age_days=60)
    newer = write_archive(tmp_path, "newer", age_days=1)
    real_read = listing._read_archive

    def read(path):
        archive = real_read(path)
        if path == older:
            newer.unlink()
        return archive

    monkeypatch.setattr(listing, "_read_archive", read)

    assert apply_retention_for_setting(THIRTY_DAYS, tmp_path) == 0
    assert remaining(tmp_path) == {"older"}
