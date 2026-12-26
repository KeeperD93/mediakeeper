"""The retention by count keeps N backups that hold the database, and N that do not.

Ten backups of the settings alone, made by hand, used to push out nine of the ten that held
the database.
"""
import pytest

from services.backup.listing import apply_retention_for_setting
from tests._backup_archives import remaining, write_archive

KEEP_2 = -2
KEEP_10 = -10


@pytest.mark.parametrize("newer_hold_it", [False, True])
def test_a_series_of_one_kind_costs_nothing_to_the_other(tmp_path, newer_hold_it):
    for day in range(1, 11):
        write_archive(tmp_path, f"newer{day}", age_days=day, database=newer_hold_it)
        write_archive(tmp_path, f"older{day}", age_days=day + 10, database=not newer_hold_it)

    assert apply_retention_for_setting(KEEP_10, tmp_path) == 0


def test_the_most_recent_of_each_kind_stay(tmp_path):
    for day in (1, 3, 5, 7):
        write_archive(tmp_path, f"database{day}", age_days=day)
        write_archive(tmp_path, f"settings{day}", age_days=day + 1, database=False)

    assert apply_retention_for_setting(KEEP_2, tmp_path) == 4
    assert remaining(tmp_path) == {"database1", "database3", "settings1", "settings3"}


def test_an_incomplete_backup_with_the_database_waits_for_newer_ones_that_hold_it(tmp_path):
    write_archive(tmp_path, "partial", age_days=9, failed=["watchlist"])
    write_archive(tmp_path, "database", age_days=8)
    for day in (3, 2, 1):
        write_archive(tmp_path, f"settings{day}", age_days=day, database=False)

    apply_retention_for_setting(KEEP_2, tmp_path)
    assert remaining(tmp_path) == {"partial", "database", "settings1", "settings2"}

    write_archive(tmp_path, "database_new")
    apply_retention_for_setting(KEEP_2, tmp_path)
    assert remaining(tmp_path) == {"database", "database_new", "settings1", "settings2"}


@pytest.mark.parametrize("newer_hold_it", [False, True])
def test_an_incomplete_backup_without_the_database_goes_whichever_kind_is_made(tmp_path, newer_hold_it):
    """It would stay for good on an installation that only makes the other kind."""
    write_archive(tmp_path, "no_dump", age_days=9, failed=["pg_dump"])
    write_archive(tmp_path, "no_list", age_days=8, failed=["watchlist"], database=False)
    write_archive(tmp_path, "says_it_does", age_days=7, failed=None, database=False)
    write_archive(tmp_path, "newer1", age_days=2, database=newer_hold_it)

    assert apply_retention_for_setting(KEEP_2, tmp_path) == 0

    write_archive(tmp_path, "other_kind", age_days=1.5, database=not newer_hold_it)
    assert apply_retention_for_setting(KEEP_2, tmp_path) == 0

    write_archive(tmp_path, "newer2", age_days=1, database=newer_hold_it)
    assert apply_retention_for_setting(KEEP_2, tmp_path) == 3
    assert remaining(tmp_path) == {"newer1", "newer2", "other_kind"}


@pytest.mark.parametrize("by_hand_ended_first", [False, True])
def test_the_screen_and_the_task_ending_together_keep_both_kinds(tmp_path, by_hand_ended_first):
    """Two programs, each cleaning up after the one it made: neither takes from the other kind."""
    second = 1 / 86400
    write_archive(tmp_path, "database_old", age_days=2)
    write_archive(tmp_path, "settings_old", age_days=1, database=False)
    by_hand = write_archive(tmp_path, "by_hand", age_days=(2 if by_hand_ended_first else 1) * second, database=False)
    scheduled = write_archive(tmp_path, "scheduled", age_days=(1 if by_hand_ended_first else 2) * second)

    for made in (by_hand, scheduled) if by_hand_ended_first else (scheduled, by_hand):
        apply_retention_for_setting(-1, tmp_path, made)

    assert remaining(tmp_path) == {"by_hand", "scheduled"}
