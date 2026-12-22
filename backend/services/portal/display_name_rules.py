"""Rules a display name must pass when a member picks one.

The live check, the profile update and the first-login wizard all ask
``judge_display_name``: a name the check accepts is a name the save accepts.
"""
import re
import unicodedata
from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants import display_name as dn
from models.portal.profile import UserProfile
from services.portal import strip_tags_and_trim
from services.portal._pseudo_words import generate_pseudo, pseudo_word_pairs
from services.portal.admin_users_constants import ROLE_ADMIN
from services.portal.display_name_text import (
    display_name_key,
    display_name_readings,
    display_name_skeleton,
    has_ink,
    hides_text,
    is_emoji,
    latin_reading,
    min_length,
    plain_letters,
    visible_length,
)
from services.portal.profile_serializers import display_name_locked_until

# Only the admin role may wear these, or anything that reads like them.
RESERVED_DISPLAY_NAMES = frozenset({
    "admin", "administrator", "administrateur", "root",
})

# Names that pass for the team: no member may pick one, alone. Who has one already keeps it.
TEAM_DISPLAY_NAMES = frozenset({"MediaKeeper", "Mod\u00e9rateur", "Moderator", "Support", "Staff"})

_TEAM_SKELETONS = frozenset(display_name_skeleton(n) for n in TEAM_DISPLAY_NAMES)
_RESERVED_SKELETONS = frozenset(display_name_skeleton(n) for n in RESERVED_DISPLAY_NAMES)
_DIGITS = "0123456789"


def _spelled(word: str) -> str:
    """Pattern of ``word`` in plain letters cut into pieces by bars: a cut may fall
    anywhere, and the shapes ``display_name_skeleton`` makes one are the same letter."""
    shapes = {"m": r"(?:m|r\|?n)", "i": "[il1]", "o": "[o0]"}
    return r"\|?".join(shapes.get(letter, letter) for letter in word)


# « admin » opens every admin title and closes their compounds (sysadmin, SUPERADMIN):
# it is reserved where a piece starts or ends, not inside one (« Badminton »), where only
# « administr » is (« Superadministratrice »). « root » only between two cuts, so
# « Groot » and « Rootkit » stay free. One pattern, one scan: a name can read much longer
# than it is.
_RESERVED_RUN = re.compile("|".join((
    rf"\|{_spelled('admin')}", rf"{_spelled('admin')}\|",
    _spelled("administr"), rf"\|{_spelled('root')}\|",
)))
# Spaces narrower than the one between two words: six-per-em, punctuation, thin, hair,
# narrow no-break and mathematical.
_THIN_SPACES = str.maketrans("", "", "\u2006\u2008\u2009\u200a\u202f\u205f")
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


def _kind(ch: str) -> str:
    """Letter (marks included), digit, or neither."""
    category = unicodedata.category(ch)[0]
    return "L" if category in "LM" else "N" if category == "N" else ""


def _words(name: str) -> list[str]:
    """Runs of letters, digits and marks."""
    words: list[str] = []
    current = ""
    for ch in name:
        if _kind(ch):
            current += ch
        elif current:
            words.append(current)
            current = ""
    return [*words, current] if current else words


def _pieces(word: str) -> list[str]:
    """A word cut where letters meet digits, where a small letter meets a capital
    (letters without case between them aside), and before the last capital of a
    run of capitals followed by a small letter (« ITAdmin »: « IT », « Admin »)."""
    pieces: list[str] = []
    current, kind, after_small = "", "", False
    for ch in word:
        if current and (_kind(ch) != kind or (ch.isupper() and after_small)):
            pieces.append(current)
            current, after_small = "", False
        elif ch.islower() and len(current) >= 2 and current[-1].isupper() and current[-2].isupper():
            pieces.append(current[:-1])
            current = current[-1]
        current += ch
        kind = _kind(ch)
        if ch.islower() or ch.isupper():
            after_small = ch.islower()
    return [*pieces, current] if current else pieces


def _holds_reserved(name: str) -> bool:
    # Digits only pad a word: dropped before 0 and 1 could read as o and i.
    if display_name_skeleton(name.strip(_DIGITS)) in _RESERVED_SKELETONS:
        return True
    for chunk in name.split():
        pieces = [plain_letters(piece) for word in _words(chunk) for piece in _pieces(word)]
        if _RESERVED_RUN.search("|".join(["", *filter(None, pieces), ""])):
            return True
    return False


def is_reserved_display_name(name: str) -> bool:
    """A reserved name or a look-alike of one, alone or inside the name: any run of
    neighbouring pieces between two spaces, as a sign or an emoji does not part
    words (« Admin MediaKeeper », « ITAdmin », « Root1 », « AdMinistratrice »,
    « SUPERADMIN », « Bob Ad-min »), in Latin letters or in any drawn like them. A space
    too thin to be seen parts nothing either."""
    return any(
        _holds_reserved(text) or _holds_reserved(latin_reading(text))
        for text in {name, name.translate(_THIN_SPACES)}
    )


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
    return any(len({_alphabet(ch) for ch in word} - {None}) > 1 for word in _words(name))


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


def _refused_even_if_stored(profile: UserProfile, name: str, *, must_set: bool, is_admin: bool) -> str | None:
    """The refusals that hold before « same as now »: a name still owed cannot be
    the placeholder or the name an admin reset, nor look like them; a reserved
    name or anyone's provisional pseudo cannot be kept from an older path."""
    if must_set:
        if same_name(name, profile.display_name or ""):
            return dn.PREVIOUS if profile.display_name_changed_at else dn.GENERATED
        if any(same_name(name, generate_pseudo(profile.user_id, lang)) for lang in ("fr", "en")):
            return dn.GENERATED
    if not is_admin and is_reserved_display_name(name):
        return dn.RESERVED
    if looks_provisional(name):
        return dn.GENERATED
    return None


async def judge_display_name(db: AsyncSession, profile: UserProfile, name: str) -> str:
    """Verdict on ``name`` (as ``clean_display_name`` returns it) for ``profile``:
    ``current`` or ``free`` when it may be kept or taken, else the refusal.
    The refusals of ``_refused_even_if_stored`` run before « same as now »."""
    if not name or hides_text(name) or not has_ink(name):
        return dn.INVALID
    is_admin = profile.role == ROLE_ADMIN
    # Staff carry the flag like anyone else, and every surface renders the
    # generated pseudo while it is set. Only this verdict masks it: the names
    # reserved for the role stay theirs to pick.
    must_set = bool(profile.display_name_must_set) and not is_admin
    refusal = _refused_even_if_stored(profile, name, must_set=must_set, is_admin=is_admin)
    if refusal:
        return refusal
    if display_name_key(name) == display_name_key(profile.display_name or ""):
        return dn.CURRENT
    if not is_admin and is_team_display_name(name):
        return dn.RESERVED
    if mixes_scripts(name):
        return dn.MIXED_SCRIPTS
    if visible_length(name) < min_length(name):
        return dn.TOO_SHORT
    if not must_set and is_display_name_locked(profile) and not stored_name_refused(profile):
        return dn.LOCKED
    if await is_display_name_taken(db, name, exclude_user_id=profile.user_id):
        return dn.TAKEN
    return dn.FREE
