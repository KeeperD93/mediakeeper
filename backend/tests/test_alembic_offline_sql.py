"""Offline SQL (``alembic upgrade A:B --sql``) of the migrations that inspect
the schema or read rows, rendered for PostgreSQL.

Rendered in a child process: env.py registers an inspector for SQLAlchemy's
mock connection, which another test module already registers under its own
module name, and SQLAlchemy refuses a second owner.
"""
import os
import subprocess
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
# Offline mode never connects: only the dialect of this URL matters.
PG_URL = "postgresql://user:pass@localhost:5432/db"


def _render(revisions: str, *, way: str = "upgrade") -> str:
    result = subprocess.run(
        [sys.executable, "-m", "alembic", way, revisions, "--sql"],
        cwd=BACKEND_ROOT,
        env={**os.environ, "DATABASE_URL": PG_URL, "PYTHONIOENCODING": "utf-8"},
        capture_output=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    return result.stdout


def test_offline_sql_renders_the_058_check_constraints():
    sql = _render("057_request_quota_auto_mode:058_security_bool_check_constraints")
    assert "ADD CONSTRAINT ck_security_attempts_success_bool CHECK (success IN (0, 1))" in sql
    assert "ADD CONSTRAINT ck_security_blocks_permanent_bool CHECK (permanent IN (0, 1))" in sql


def test_offline_sql_renders_064():
    sql = _render("063_request_archiving:064_security_cleared_and_automatic")
    assert "ALTER TABLE security_attempts ADD COLUMN cleared_at" in sql
    assert "ALTER TABLE security_blocks ADD COLUMN automatic INTEGER DEFAULT '0' NOT NULL" in sql
    assert "ADD CONSTRAINT ck_security_blocks_automatic_bool CHECK (automatic IN (0, 1))" in sql
    assert "UPDATE security_blocks SET automatic = 1" in sql


def test_offline_sql_renders_067():
    sql = _render("066_last_login_from_sign_ins:067_drop_can_earn_xp_offline")
    assert "ALTER TABLE user_profiles DROP COLUMN can_earn_xp_offline" in sql


def test_offline_sql_renders_069():
    sql = _render("068_unlinked_profiles_local:069_profile_level_floor")
    assert "UPDATE user_profiles SET level = 1 WHERE level < 1" in sql


def test_offline_sql_renders_071_without_reading_the_articles():
    sql = _render("070_profile_onboarding:071_help_seed_rewrite")
    assert "SET version_num='071_help_seed_rewrite'" in sql
    assert "help_article_translations" not in sql


def test_offline_sql_renders_the_072_schema_steps():
    sql = _render("071_help_seed_rewrite:072_display_name_keys")
    assert "ALTER TABLE user_profiles ADD COLUMN display_name_key TEXT" in sql
    assert "ALTER TABLE user_profiles ADD COLUMN display_name_skeleton TEXT" in sql
    assert "DROP INDEX IF EXISTS ix_user_profiles_display_name_lower" in sql
    assert "CREATE UNIQUE INDEX uq_user_profiles_display_name_key ON user_profiles (display_name_key)" in sql
    assert "CREATE INDEX ix_user_profiles_display_name_skeleton ON user_profiles (display_name_skeleton)" in sql
    assert "FROM user_profiles" not in sql


def test_offline_sql_renders_073():
    sql = _render("072_display_name_keys:073_completion_exclusive_seconds")
    assert "ALTER TABLE playback_completions ADD COLUMN exclusive_seconds INTEGER DEFAULT '0' NOT NULL" in sql
    assert (
        "UPDATE playback_completions SET exclusive_seconds=playback_completions.watched_seconds "
        "WHERE playback_completions.source = 'history'"
    ) in sql
    assert "-- Offline SQL mode: the live completion backfill is online-only; live completions keep 0." in sql


def test_offline_sql_renders_074_without_reading_the_articles():
    sql = _render("073_completion_exclusive_seconds:074_help_xp_levels_rewrite")
    assert "SET version_num='074_help_xp_levels_rewrite'" in sql
    assert "help_article_translations" not in sql


def test_offline_sql_renders_080():
    sql = _render("079_help_notifications_rewrite:080_a_play_remembers_its_file")
    assert "ALTER TABLE playback_sessions ADD COLUMN file_name VARCHAR(500)" in sql


def test_offline_sql_renders_092_without_reading_the_names():
    sql = _render(
        "091_help_what_notifies_you:092_names_in_other_alphabets_stay_apart"
    )
    assert "SET version_num='092_names_in_other_alphabets_stay_apart'" in sql
    assert "user_profiles" not in sql


def test_offline_sql_renders_090():
    sql = _render(
        "089_an_account_remembers_how_it_signs_in:090_a_title_can_be_marked_adult_by_hand"
    )
    assert "CREATE TABLE adult_marks" in sql
    assert "status VARCHAR(20) DEFAULT 'pending' NOT NULL" in sql
    assert "CONSTRAINT uq_adult_marks_media UNIQUE (tmdb_id, media_type)" in sql
    assert "FOREIGN KEY(reviewer_user_id) REFERENCES users (id) ON DELETE SET NULL" in sql
    assert "CREATE INDEX ix_adult_marks_status ON adult_marks (status)" in sql
    assert "CREATE TABLE adult_mark_reports" in sql
    assert "CONSTRAINT uq_adult_mark_reports_member UNIQUE (mark_id, user_id)" in sql
    assert "FOREIGN KEY(mark_id) REFERENCES adult_marks (id) ON DELETE CASCADE" in sql
    assert "FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE" in sql
    assert "CREATE INDEX ix_adult_mark_reports_user_id ON adult_mark_reports (user_id)" in sql


def test_offline_sql_renders_the_failures_that_spare_their_address():
    sql = _render("096_a_watched_title_is_remembered:097_a_right_password_spares_the_address")
    assert "ALTER TABLE security_attempts ADD COLUMN on_address INTEGER DEFAULT '1' NOT NULL" in sql
    assert "ADD CONSTRAINT ck_security_attempts_on_address_bool CHECK (on_address IN (0, 1))" in sql


def test_offline_sql_renders_the_sign_ins_that_can_be_closed():
    sql = _render("098_a_name_reset_before_the_update_stays_refused:099_a_sign_in_can_be_closed_for_good")
    assert "CREATE TABLE closed_sessions" in sql
    assert "PRIMARY KEY (sid)" in sql
    assert "CREATE INDEX ix_closed_sessions_expires_at ON closed_sessions (expires_at)" in sql


def test_offline_sql_renders_what_each_library_holds():
    sql = _render("100_a_language_heard_for_certain:101_what_each_library_holds")
    assert "ALTER TABLE library_cache ADD COLUMN complete_readings INTEGER;" in sql
    assert "ALTER TABLE library_cache ADD COLUMN quiet_readings INTEGER DEFAULT '0' NOT NULL;" in sql
    assert "CREATE TABLE library_titles" in sql
    assert "CONSTRAINT uq_library_titles_library_item UNIQUE (library_id, item_id)" in sql
    assert "CREATE INDEX ix_library_titles_tmdb_id ON library_titles (tmdb_id)" in sql


def test_offline_sql_renders_102_without_reading_the_articles():
    sql = _render("101_what_each_library_holds:102_help_a_visit_is_what_counts")
    assert "SET version_num='102_help_a_visit_is_what_counts'" in sql
    assert "help_article_translations" not in sql


def test_offline_sql_renders_the_trophies_that_wait_for_their_window():
    sql = _render("102_help_a_visit_is_what_counts:103_a_trophy_waits_for_its_window")
    assert "ALTER TABLE user_achievements ADD COLUMN window_due BOOLEAN DEFAULT false NOT NULL;" in sql


def test_offline_sql_renders_what_a_title_knows_of_tmdb():
    sql = _render("103_a_trophy_waits_for_its_window:104_a_title_knows_its_genres")
    for table in ("emby_tmdb_index", "removed_titles"):
        assert f"ALTER TABLE {table} ADD COLUMN genre_ids JSON;" in sql
        assert f"ALTER TABLE {table} ADD COLUMN christmas BOOLEAN;" in sql


def test_offline_sql_renders_the_series_a_member_follows():
    sql = _render("104_a_title_knows_its_genres:105_a_member_follows_a_series")
    assert "ALTER TABLE release_reminders ADD COLUMN checked_on DATE;" in sql
    assert "CREATE TABLE series_follows" in sql
    assert "CONSTRAINT uq_series_follow UNIQUE (user_id, tmdb_id)" in sql
    assert "FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE" in sql
    assert "CREATE INDEX ix_series_follows_tmdb_id ON series_follows (tmdb_id)" in sql
    # No sequence: the number is the one TMDB gives.
    assert "tmdb_id INTEGER NOT NULL, \n    known_episodes JSON, \n    PRIMARY KEY (tmdb_id)" in sql


def test_offline_sql_renders_the_finished_series_and_their_outlines():
    sql = _render("105_a_member_follows_a_series:106_a_finished_series_stays_finished")
    assert "CREATE TABLE finished_series" in sql
    assert "CREATE TABLE series_outlines" in sql
    assert "ALTER TABLE library_titles ADD COLUMN is_4k BOOLEAN" in sql
    assert "CONSTRAINT uq_finished_series_member UNIQUE (user_id, series_key, season_number)" in sql
    assert "FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE" in sql


def test_offline_sql_renders_what_undoes_a_recalculation():
    sql = _render("108_members_answer_polls:109_a_recalculation_can_be_undone")
    assert "CREATE TABLE full_recalc_undo" in sql
    assert "FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE" in sql
    # No sequence: a member has one line.
    assert "user_id INTEGER NOT NULL" in sql and "PRIMARY KEY (user_id)" in sql


def test_offline_sql_renders_107_without_reading_the_plays():
    sql = _render("106_a_finished_series_stays_finished:107_the_past_waits_to_be_recalculated")
    assert "SET version_num='107_the_past_waits_to_be_recalculated'" in sql
    assert "-- Offline SQL mode: what the installation already holds is only read online." in sql
    assert "playback_sessions" not in sql
    for table in ("emby_tmdb_index", "removed_titles"):
        assert f"ALTER TABLE {table} ADD COLUMN runtime_minutes INTEGER;" in sql


def test_offline_sql_renders_the_polls_and_their_answers():
    sql = _render("107_the_past_waits_to_be_recalculated:108_members_answer_polls")
    assert "CREATE TABLE polls" in sql
    assert "CONSTRAINT ck_poll_anonymous_hides_names CHECK (NOT (anonymous AND names_visible))" in sql
    assert "CREATE INDEX ix_polls_ends_at ON polls (ends_at)" in sql
    assert "CONSTRAINT uq_poll_answer_member UNIQUE (poll_id, user_id)" in sql
    assert "FOREIGN KEY(poll_id) REFERENCES polls (id) ON DELETE CASCADE" in sql
    assert "FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL" in sql


def test_offline_sql_renders_what_members_do_with_the_news():
    sql = _render("111_gestures_on_files:112_members_react_to_the_news")
    for column in ("reactions_enabled", "counted_from_start"):
        assert f"ALTER TABLE news ADD COLUMN {column} BOOLEAN DEFAULT true NOT NULL;" in sql
    assert "UPDATE news SET counted_from_start = false WHERE start_at IS NULL OR start_at <= CURRENT_TIMESTAMP OR id IN (SELECT news_id FROM news_reads);" in sql
    assert "CREATE TABLE news_activity" in sql
    assert "CONSTRAINT uq_news_activity_member UNIQUE (news_id, user_id)" in sql
    for owner in ("news", "users"):
        assert f"REFERENCES {owner} (id) ON DELETE CASCADE" in sql
    assert "CREATE INDEX ix_news_activity_user_id ON news_activity (user_id)" in sql
    assert "FROM news_reads" in sql
    assert "-- Offline SQL mode: the privacy text is only read, and completed, online." in sql
    assert "settings" not in sql


def test_offline_sql_renders_the_way_back_from_what_members_do_with_the_news():
    sql = _render("112_members_react_to_the_news:111_gestures_on_files", way="downgrade")
    assert "SET version_num='111_gestures_on_files'" in sql
    assert "settings" not in sql


def test_offline_sql_renders_113():
    sql = _render("112_members_react_to_the_news:113_one_row_for_each")
    assert "CREATE UNIQUE INDEX IF NOT EXISTS uq_chat_reports_waiting ON chat_reports (message_id, reporter_id) WHERE handled IS false;" in sql
    assert "CREATE INDEX IF NOT EXISTS ix_playback_sessions_live ON playback_sessions (id) WHERE is_active IS true;" in sql
    assert sql.count("DROP INDEX IF EXISTS") == 65
