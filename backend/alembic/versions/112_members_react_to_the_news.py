"""Members react to the news

``news_activity`` holds what each member did with a news item: seen, opened, reacted to. One row
each, gone with the account or with the news. ``news.reactions_enabled`` cuts the reactions of one.

The news already read were seen, on the day they were read. Who else saw them, and whether they were
opened, is not known: ``news.counted_from_start`` is false for those already out, or read once and put off since.

The privacy text the installation started with says so, what it is for, and that poll answers are
kept. One an administrator has rewritten is theirs, and left alone.

Revision ID: 112_members_react_to_the_news
Revises: 111_gestures_on_files
Create Date: 2027-01-02
"""
import hashlib

import sqlalchemy as sa
from alembic import context, op

revision = "112_members_react_to_the_news"
down_revision = "111_gestures_on_files"
branch_labels = None
depends_on = None

_NEWS, _ACTIVITY, _ENABLED, _COUNTED = "news", "news_activity", "reactions_enabled", "counted_from_start"

# For each text: its key, the fingerprint of the one migration 040 wrote, then what to add, each after what.
_PRIVACY_TEXTS = (
    (
        "gdpr.privacy_text_fr",
        "666ef047f83b40f77bc98eaadb7fc9b99d5a3867ac71a3554779c2111eaf47de",
        (
            ("  <li>Messages de chat</li>\n",
             "  <li>Actualités vues et ouvertes, avec les dates et le nombre d'ouvertures, et vos réactions : "
             "les administrateurs les voient avec votre nom</li>\n"
             "  <li>Réponses aux sondages, sans lien avec votre nom quand le sondage est anonyme</li>\n"),
            ("modération du chat, notifications", ", lecture des actualités"),
        ),
    ),
    (
        "gdpr.privacy_text_en",
        "e0713182f7ff1716cd839f8a1087cfa388deaa6c77445d42e7ee6aaa50bd61d0",
        (
            ("  <li>Chat messages</li>\n",
             "  <li>News you saw and opened, with the dates and how many times, and your reactions: "
             "the administrators see them with your name</li>\n"
             "  <li>Poll answers, with no link to your name when the poll is anonymous</li>\n"),
            ("chat moderation, notifications", ", readership of the news"),
        ),
    ),
)
_SETTINGS = sa.table("settings", sa.column("key", sa.String), sa.column("value", sa.Text))


def _has_activity() -> bool:
    return sa.inspect(op.get_bind()).has_table(_ACTIVITY)


def _news_has(name: str) -> bool:
    return name in {column["name"] for column in sa.inspect(op.get_bind()).get_columns(_NEWS)}


def _privacy_text(key: str) -> str:
    return op.get_bind().scalar(sa.select(_SETTINGS.c.value).where(_SETTINGS.c.key == key)) or ""


def _store(key: str, text: str) -> None:
    op.get_bind().execute(sa.update(_SETTINGS).where(_SETTINGS.c.key == key).values(value=text))


def _is_the_first(text: str, fingerprint: str) -> bool:
    return hashlib.sha256(text.encode()).hexdigest() == fingerprint


def upgrade() -> None:
    # The test database is built from the models, which already hold all of it.
    if not _news_has(_ENABLED):
        op.add_column(_NEWS, sa.Column(_ENABLED, sa.Boolean(), nullable=False, server_default=sa.true()))
    if not _news_has(_COUNTED):
        op.add_column(_NEWS, sa.Column(_COUNTED, sa.Boolean(), nullable=False, server_default=sa.true()))
        op.execute(
            "UPDATE news SET counted_from_start = false WHERE start_at IS NULL OR start_at <= CURRENT_TIMESTAMP "
            "OR id IN (SELECT news_id FROM news_reads)"
        )
    if not _has_activity():
        op.create_table(
            _ACTIVITY,
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("news_id", sa.Integer(), sa.ForeignKey("news.id", ondelete="CASCADE"), nullable=False),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("seen_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("opens", sa.Integer(), nullable=False),
            sa.Column("first_opened_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_opened_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("reaction", sa.String(length=10), nullable=True),
            sa.Column("reacted_at", sa.DateTime(timezone=True), nullable=True),
            sa.UniqueConstraint("news_id", "user_id", name="uq_news_activity_member"),
        )
        op.create_index("ix_news_activity_user_id", _ACTIVITY, ["user_id"])
        op.execute(
            "INSERT INTO news_activity (news_id, user_id, seen_at, opens) "
            "SELECT news_id, user_id, COALESCE(read_at, CURRENT_TIMESTAMP), 0 FROM news_reads"
        )
    if context.is_offline_mode():
        op.execute("-- Offline SQL mode: the privacy text is only read, and completed, online.")
        return
    for key, fingerprint, additions in _PRIVACY_TEXTS:
        text = _privacy_text(key)
        if _is_the_first(text, fingerprint):
            for after, added in additions:
                text = text.replace(after, after + added, 1)
            _store(key, text)


def downgrade() -> None:
    if not context.is_offline_mode():
        for key, fingerprint, additions in _PRIVACY_TEXTS:
            first = _privacy_text(key)
            for after, added in additions:
                first = first.replace(after + added, after)
            if _is_the_first(first, fingerprint):
                _store(key, first)
    if _has_activity():
        op.drop_table(_ACTIVITY)
    for name in (_COUNTED, _ENABLED):
        if _news_has(name):
            op.drop_column(_NEWS, name)
