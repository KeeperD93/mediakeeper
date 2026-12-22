"""One spelling for one account name."""
import unicodedata


def fold_account_name(name: str) -> str:
    """``name`` as it is compared with another, so that twins meet.

    Folded in Python, not by the database: ``lower()`` may leave an accented capital
    as it is (PostgreSQL in the C locale). An accent also has two spellings a reader
    cannot tell apart, and a name that differs only by a surrounding space or by one
    of those spellings would otherwise read as another.
    """
    return unicodedata.normalize("NFC", name).strip().lower()
