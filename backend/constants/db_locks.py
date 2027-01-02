"""What ``core.database.lock_until_commit`` makes wait: one number each, or two kinds of action
that have nothing to do with each other would wait for one another.

Requests also take one by kind of media, a checksum far above these.
"""

LOCK_MEMBER_REQUESTS = 401
LOCK_MEMBER_ADULT_REPORTS = 402
LOCK_EMBY_LINKS = 403
LOCK_LIBRARIES = 404
LOCK_FOLLOWED_SERIES = 405
# Held by a connection of its own, not until a commit: ``services/portal/recalc_lock.py``.
LOCK_RECALCULATION = 406
LOCK_OPEN_POLLS = 407
LOCK_PUSH_KEYS = 408
LOCK_DUPLICATE_TRASH = 409
LOCK_NAMING = 410
LOCK_DUPLICATE_RULES = 411
LOCK_PLACE_NUMBERS = 412
LOCK_HISTORY_IMPORT = 413
LOCK_SETTING = 414
LOCK_HELP_SLUG = 415
LOCK_LOUNGE = 416
