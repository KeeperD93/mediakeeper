"""Which accounts count as live, wherever the question is asked.

Deactivating, expiring or deleting an account clears ``users.is_active``
(``admin_users_actions.set_account_active``, ``admin_users_expiration``,
``admin_users_lifecycle``), so a single flag answers for all three. An account the
collector provisioned and nobody activated yet does count: it earns XP and trophies
before its first sign-in (``stats_collector._closure``), so its plays are its own.
Select ``User``, or join it, before using the clause.
"""
from models.user import User

# ``user_profiles.account_active`` is deliberately not read here: a profile still
# waiting for its first activation earns from its plays, and dropping it would hand
# those plays to a profile sharing its media-server id, counting them twice.
ACTIVE_ACCOUNT = User.is_active.is_(True)
