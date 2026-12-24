"""Rules a display name must pass when a member picks one.

The live check, the profile update and the first-login wizard all ask
``judge_display_name``: a name the check accepts is a name the save accepts.
"""
import unicodedata
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.exc import InvalidRequestError
from sqlalchemy.ext.asyncio import AsyncSession

from constants import display_name as dn
from models.portal.account_sign_in import AccountSignIn
from models.portal.profile import UserProfile
from models.user import User
from services.portal import strip_tags_and_trim
from services.portal._pseudo_words import generate_pseudo, pseudo_word_pairs
from services.portal.admin_users_constants import ROLE_ADMIN
from services.portal.display_name_reserved import is_reserved_display_name, words_of
from services.portal.display_name_text import (
    display_name_key,
    display_name_readings,
    display_name_skeleton,
    has_ink,
    hides_text,
    is_emoji,
    latin_reading,
    min_length,
    visible_length,
)
from services.portal.profile_serializers import display_name_locked_until

# Names that pass for the team: no member may pick one, alone. Who has one already keeps it.
TEAM_DISPLAY_NAMES = frozenset({
    "MediaKeeper", "Mod\u00e9rateur", "Mod\u00e9ratrice", "Moderator", "Support", "Staff",
})

_TEAM_SKELETONS = frozenset(display_name_skeleton(n) for n in TEAM_DISPLAY_NAMES)
_DIGITS = "0123456789"
# Alphabets whose letters pass for one another: a word in two of them can wear a name it
# is not. A Chinese character or a Georgian heart beside a Latin name fools nobody.
_PASSING_FOR_LATIN = frozenset({"LATIN", "CYRILLIC", "GREEK", "COPTIC", "ARMENIAN", "CHEROKEE", "LISU"})
# Greek letters at home in a Latin word: gamma, epsilon and Sigma, which Kabyle writes
# with, and those that look like no Latin letter (Delta, Omega, pi, mu, koppa).
_GREEK_GUESTS = frozenset({
    0x0393, 0x03A3, 0x03B3, 0x03B5,
    0x0394, 0x039E, 0x03A0, 0x03A6, 0x03A8, 0x03A9, 0x03B4, 0x03BB, 0x03BC, 0x03BE,
    0x03C0, 0x03C6, 0x03C8, 0x03C9, 0x03DE, 0x03DF,
})
_PROVISIONAL_PAIRS = frozenset(display_name_skeleton(pair) for pair in pseudo_word_pairs())


def is_team_display_name(name: str) -> bool:
    """A team name or a look-alike of one, as the whole name: « Staffy » and « Support
    Lyon » stay free."""
    return not _TEAM_SKELETONS.isdisjoint(map(display_name_skeleton, (name, latin_reading(name))))


def _alphabet(ch: str) -> str | None:
    """Which alphabet that passes for Latin a letter belongs to, by the first word of its
    Unicode name, a full-width or styled one read as the plain letter."""
    if unicodedata.category(ch) not in ("Lu", "Ll", "Lt", "Lo") or is_emoji(ch):
        return None
    letter = unicodedata.normalize("NFKC", ch)[0]
    script = unicodedata.name(letter, "").split(" ")[0]
    return script if script in _PASSING_FOR_LATIN and ord(letter) not in _GREEK_GUESTS else None


def mixes_scripts(name: str) -> bool:
    """One word holds letters of two alphabets that pass for one another, as a Latin word
    with a Cyrillic letter in it. Two words may each have their own, and every other
    script, digits, signs and emoji go with any."""
    return any(len({_alphabet(ch) for ch in word} - {None}) > 1 for word in words_of(name))


def looks_provisional(name: str) -> bool:
    """Shaped like a provisional pseudo: one of its word pairs, in either language,
    then a number from 1 to 99, whatever the separators (« renard bleu 7 »)."""
    folded = display_name_key(name).strip()
    stem = folded.rstrip(_DIGITS)
    number = folded[len(stem):]
    return (
        0 < len(number) <= 2 and int(number) > 0
        and display_name_skeleton(stem) in _PROVISIONAL_PAIRS
    )


def _is_edge(ch: str) -> bool:
    """A space or a byte-order mark: str.strip() keeps the marks, the browser trims them."""
    return ch.isspace() or ch == "\ufeff"


def _trim_edges(text: str) -> str:
    """``text`` without the spaces and byte-order marks at its ends: one scan from
    each end stays linear, where a pattern anchored to the end can backtrack
    quadratically on a long run of spaces inside the text."""
    start, end = 0, len(text)
    while start < end and _is_edge(text[start]):
        start += 1
    while end > start and _is_edge(text[end - 1]):
        end -= 1
    return text[start:end]


def clean_display_name(raw: str | None) -> str:
    """A submitted name as it is judged and stored: tags stripped, clipped, and
    trimmed of spaces and byte-order marks at both ends."""
    return _trim_edges(strip_tags_and_trim(raw, max_len=dn.MAX_LENGTH))


def same_name(a: str, b: str) -> bool:
    """The same name to the eye: equal once folded, or read as the same skeleton."""
    return display_name_key(a) == display_name_key(b) or bool(display_name_readings(a) & display_name_readings(b))


async def is_own_sign_in_name(db: AsyncSession, user: User, name: str) -> bool:
    """``name`` reads as one ``user`` signs in with: the name of the account, or the one the
    media server knows them by since it renamed them. For the eyes of ``user`` alone."""
    typed = await db.scalars(
        select(AccountSignIn.name).where(AccountSignIn.user_id == user.id).distinct()
    )
    return any(same_name(name, known) for known in (user.username, *typed))


async def lock_name_state(db: AsyncSession, profile: UserProfile) -> None:
    """Lock the row and read again what a verdict on the name rests on. A name kept and a
    role lost at the same moment would each go by the state before the other, and leave a
    member under their sign-in name. The key and the skeleton too: only a value that
    differs from the one read is saved, and a stale empty one would leave the name held for
    nobody. Held until the commit or the rollback."""
    try:
        await db.refresh(
            profile,
            attribute_names=[
                "role", "display_name", "display_name_must_set", "display_name_changed_at",
                "display_name_key", "display_name_skeleton",
            ],
            with_for_update=True,
        )
    except InvalidRequestError as erased:  # the account went away since it was read
        raise HTTPException(status_code=404, detail="profile_not_found") from erased


def is_display_name_locked(profile: UserProfile) -> bool:
    until = display_name_locked_until(profile)
    return bool(until and until > datetime.now(UTC))


def stored_name_refused(profile: UserProfile) -> bool:
    """A member's stored name no longer passes the rules (it came from older rules
    or from an admin): they may pick another one at once, lock or not, or they
    could neither keep it nor leave it."""
    stored = profile.display_name or ""
    if profile.role == ROLE_ADMIN:
        return False
    return (
        not stored or hides_text(stored) or not has_ink(stored)
        or is_reserved_display_name(stored) or looks_provisional(stored)
    )


async def is_display_name_taken(
    db: AsyncSession, candidate: str, *, exclude_user_id: int | None = None,
) -> bool:
    """Another member shows this name, or one that reads the same: the same key,
    or a stored skeleton the candidate can be taken for. Staff hold the name they
    picked like anyone else; an account that still owes one holds none. An unlocked
    read: the unique key refuses the second of two saves."""
    key = display_name_key(candidate)
    if not key:
        return False
    same = or_(
        UserProfile.display_name_key == key,
        UserProfile.display_name_skeleton.in_(sorted(display_name_readings(candidate))),
    )
    stmt = select(UserProfile.user_id).where(same).limit(1)
    if exclude_user_id is not None:
        stmt = stmt.where(UserProfile.user_id != exclude_user_id)
    return (await db.execute(stmt)).first() is not None


def _refused_even_if_stored(profile: UserProfile, name: str, *, owed: bool, is_admin: bool) -> str | None:
    """The refusals that hold before « same as now »: a name still owed cannot be
    the placeholder or the name an admin reset, nor look like them; a reserved
    name or anyone's provisional pseudo cannot be kept from an older path. Staff may
    keep the name stored for them, their sign-in name: making it public is their choice.
    A member may not, nor a former administrator the name their role let them wear."""
    is_stored = owed and same_name(name, profile.display_name or "")
    if is_stored and profile.display_name_changed_at:
        return dn.PREVIOUS
    if owed and any(same_name(name, generate_pseudo(profile.user_id, lang)) for lang in ("fr", "en")):
        return dn.GENERATED
    if not is_admin and is_reserved_display_name(name):
        return dn.RESERVED
    if looks_provisional(name):
        return dn.GENERATED
    if is_stored and not is_admin:
        return dn.PREVIOUS
    return None


async def judge_display_name(db: AsyncSession, profile: UserProfile, name: str) -> str:
    """Verdict on ``name`` (as ``clean_display_name`` returns it) for ``profile``:
    ``current`` or ``free`` when it may be kept or taken, else the refusal.
    The refusals of ``_refused_even_if_stored`` run before « same as now »."""
    if not name or hides_text(name) or not has_ink(name):
        return dn.INVALID
    is_admin = profile.role == ROLE_ADMIN
    owed = bool(profile.display_name_must_set)
    refusal = _refused_even_if_stored(profile, name, owed=owed, is_admin=is_admin)
    if refusal:
        return refusal
    # A name still owed is nobody's yet, and every surface shows the provisional pseudo:
    # keeping it has to be saved.
    if not owed and display_name_key(name) == display_name_key(profile.display_name or ""):
        return dn.CURRENT
    if not is_admin and is_team_display_name(name):
        return dn.RESERVED
    if mixes_scripts(name):
        return dn.MIXED_SCRIPTS
    if visible_length(name) < min_length(name):
        return dn.TOO_SHORT
    if not owed and is_display_name_locked(profile) and not stored_name_refused(profile):
        return dn.LOCKED
    if await is_display_name_taken(db, name, exclude_user_id=profile.user_id):
        return dn.TAKEN
    return dn.FREE
