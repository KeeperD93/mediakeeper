"""Look-alikes of the reserved names in every alphabet, words that mix alphabets, and
the names of real people that must stay free.

Look-alike letters are written with chr(), so the source shows each code point."""
from __future__ import annotations

import timeit

import pytest

from scripts.build_lookalike_table import render
from services.portal._display_name_lookalikes import LOOKALIKES
from services.portal.display_name_reserved import (
    RESERVED_DISPLAY_NAMES,
    is_reserved_display_name,
)
from services.portal.display_name_rules import mixes_scripts
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token

CHECK_URL = "/api/portal/profiles/me/check-username"
STATE_URL = "/api/portal/profiles/me/username-state"
ME_URL = "/api/portal/profiles/me"

LISU_ADMIN = "".join(map(chr, (0xA4EE, 0xA4D3, 0xA4DF, 0xA4F2, 0xA4E0)))
IVAN_PRO = "\u0418\u0432\u0430\u043dPRO"


async def _login(client, db_session, **kwargs):
    user, profile = await make_portal_user(db_session, **kwargs)
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))
    return user, profile


async def _verdict(client, name: str) -> str:
    return (await client.get(CHECK_URL, params={"name": name})).json()["reason"]


@pytest.mark.parametrize("name", [
    LISU_ADMIN,
    "Bob" + LISU_ADMIN,
    "".join(map(chr, (0xA4E3, 0xA4F3, 0xA4F3, 0xA4D4))),  # ROOT in Lisu
    "".join(map(chr, (0x1D00, 0x1D05, 0x1D0D, 0x026A, 0x0274))),  # small capitals
    chr(0x13AA) + chr(0x13A0) + chr(0x13B7) + "IN",  # Cherokee
    "Adm" + chr(0x13A5) + "n",  # Cherokee small i
    "Admi" + chr(0x0578),  # Armenian
    "r" + chr(0x0585) * 2 + "t",
    "A" + chr(0x0111) + "min",  # d with a stroke
    "Adm|n",  # vertical bar
    "r" + chr(0x221E) + "t",  # infinity sign
    "".join(map(chr, (0x1F170, 0x1F173, 0x1F17C, 0x1F178, 0x1F17D))),  # negative squares
    "Bob " + "".join(map(chr, (0x24D0, 0x24D3, 0x24DC, 0x24D8, 0x24DD))),  # circled letters
])
def test_look_alikes_of_any_alphabet_are_reserved(name):
    assert is_reserved_display_name(name)


@pytest.mark.parametrize("name", [
    chr(0x0394) + "DMIN", "a" + chr(0x03B4) + "min", "ad" + chr(0x03BC) + "in", "admi" + chr(0x03C0),  # Greek
    "a" + chr(0x03B4) + "mi" + chr(0x03C0),  # two of them, apart
    "R" + chr(0x03A6) * 2 + "T", "R" + chr(0x03A9) * 2 + "T",
    "Super" + chr(0x0394) + "dmin", "MediaKeeper " + chr(0x0394) + "dmin", chr(0x0394) + "dministrateur",
    chr(0x16B1) + "OOT", "AD" + chr(0x16D7) + "IN",  # runes
    "admi" + chr(0x0E01), "admi" + chr(0x05D7), "ad" + chr(0x1320) + "in",  # Thai, Hebrew, Ethiopic
    chr(0x5344) + "DMIN", chr(0x2D37) + "DMIN", chr(0x10300) + "DMIN",
])
def test_a_letter_nobody_reads_does_not_disguise_a_reserved_word(name):
    assert is_reserved_display_name(name)


@pytest.mark.parametrize("name", [
    "\u667a\u654fMin", "\uc9c0\ubbfcMin", "\u3055\u304f\u3089Min",  # a name, then « Min »
    "Adam\u674e", "\u5c0fAdmir", "\u10e6Admir\u10e6", "\u0394Amin", "Robot\u30c4", "\u674eRooth",
    "Ad\u02bcin", "\u0410\u0434\u043c\u0438\u0440",
])
def test_a_name_with_letters_of_another_script_is_no_disguise(name):
    assert not is_reserved_display_name(name)


def test_a_name_that_reads_much_longer_is_judged_as_fast():
    # Fifty squared units read as three hundred characters, in a hundred and fifty pieces.
    # The best of five runs: a busy machine slows one down, not all of them.
    name = chr(0x33AF) * 50
    assert min(timeit.repeat(lambda: is_reserved_display_name(name), number=1, repeat=5)) < 0.015


@pytest.mark.parametrize("word, letters", [
    ("admin", {"a": (0x20B3, 0x0245, 0x028C, 0x0252, 0x2C6F, 0x2206, 0x2227, 0x15E9, 0x40)}),
    ("admin", {"d": (0x00F0, 0x2202, 0x1D06)}),
    ("admin", {"i": (0x21, 0xA6, 0x01C3, 0x2758, 0x258F, 0x2336, 0x3163, 0x4E28, 0x30A8, 0xFF74, 0x30CE, 0x5DE5)}),
    ("admin", {"n": (0x014A, 0x20A6, 0x1D0E, 0x2229, 0x51E0, 0x144E, 0x13C1)}),
    ("root", {"r": (0xAE, 0x1D19, 0x211E)}),
    ("root", {"o": (0x25CB, 0x25EF, 0x2B55, 0x25CF, 0x2299, 0x53E3, 0x30ED, 0x3141)}),
    ("root", {"t": (0x2020, 0x252C, 0x20B8, 0x4E01, 0x315C)}),
])
def test_shapes_unicode_does_not_list_are_reserved_too(word, letters):
    [(latin, codes)] = letters.items()
    free = [
        f"{code:04X}" for code in codes for form in (word, word.upper())
        if not is_reserved_display_name(form.replace(latin, chr(code)).replace(latin.upper(), chr(code)))
    ]
    assert free == []


@pytest.mark.parametrize("space", [0x2006, 0x2008, 0x2009, 0x200A, 0x202F, 0x205F])
def test_a_space_too_thin_to_see_does_not_part_a_reserved_word(space):
    assert is_reserved_display_name("Super Ad" + chr(space) + "min")
    assert is_reserved_display_name("Ad" + chr(space) + "ministratrice")


@pytest.mark.parametrize("name", [
    "Superadministrateur", "leadministrateur", "theadministrator", "Superadministratrice",
    "webadministration",
])
def test_an_admin_title_inside_a_word_is_reserved(name):
    assert is_reserved_display_name(name)


@pytest.mark.parametrize("name", [
    "Bob!", "Alice@Lyon", "Zo\u00e9\u2020", "\u25cbZo\u00e9\u25cb", "\u00d3\u00f0inn", "Gu\u00f0mundur",
    "\u014ag\u0169g\u0129", "\u5de5\u85e4", "\u4e01\u4e00", "\u30ed\u30df\u30aa", "Ad\u200amiral", "Ad Astra", "Ministre",
    "VladMinistre", "Vlad-Ministre", "MadMinistry", "Conrad_Ministro",
])
def test_the_same_signs_and_letters_in_other_names_stay_free(name):
    assert not is_reserved_display_name(name)


def test_no_letter_of_the_table_disguises_a_reserved_name():
    missed = [
        (word, code)
        for latin, codes in LOOKALIKES.items() if len(latin) == 1
        for word in RESERVED_DISPLAY_NAMES if latin.lower() in word
        for code in codes.split()
        if not is_reserved_display_name(word.replace(latin.lower(), chr(int(code, 16)), 1))
    ]
    assert missed == []


@pytest.mark.parametrize("name", [
    "\u3055\u304f\u30892004",  # Sakura, in hiragana
    "\u5c71\u7530\u305f\u308d\u3046",  # Yamada Taro: ideographs and hiragana
    "\u30a2\u30ea\u30b9Alice",  # katakana and Latin letters
    "\uff7b\uff78\uff97\uff10\uff11",  # half-width katakana, full-width digits
    "\u3042\u308a\u303c",  # hiragana and the masu sign
    "\u3006\u6728",  # a surname that opens with the closing mark
    "\u738b\u4f1f88",  # Wang Wei and Latin digits
    "\u674e\u5a1cLina",
    "\u674e\u00b7\u5a1c",
    "\ubbfc\uc218TV",  # Minsu, in Korean
    "BTS\ud32c",
    "\u91d1\ubbfc\uc218",  # an ideograph and Korean syllables
    "\u0414\u0438\u043c\u0430777",  # Dima and digits
    "\u0418\u0432\u0430\u043d-007",
    "\u0410\u0434\u043c\u0438\u0440\u0430\u043b",  # Admiral, in Russian
    "\u0414\u0438\u043c\u0430\u2122",  # a sign made of Latin letters
    "\u0414\u0438\u043c\u0430\u2116" + "1",
    "\u0414\u0438\u043c\u0430" + chr(0x2139) + chr(0xFE0F),
    "DJ \u0421\u043b\u0430\u0432\u0430",  # two words, each in its own alphabet
    "DJ_\u0421\u043b\u0430\u0432\u0430",
    "\u0391\u03b4\u03ac\u03bc",  # Adam, in Greek
    "\u0534\u0561\u057e\u056b\u0569",  # Davit, in Armenian
    "\u0639\u0645\u0631123",  # Omar and digits
    "\u0930\u093e\u0939\u0941\u0932",  # Rahul, in Hindi
    "\u13e3\u13b3\u13a9",  # Tsalagi, in Cherokee
    "Sa\u03b5id", "Dda \u03a3mer", "Mez\u03b3an", "Ta\u03b5rabt",  # Kabyle, with Greek letters
    "\uc720\ub098\u3061\u3083\u3093",  # Yuna-chan: Korean and Japanese
    "\u0394elta", "\u03a9mega", "\u00b5seb",  # Greek letters like no Latin one, the micro sign
    "\u10e6Zo\u00e9\u10e6", "Zo\u00e9\u03df", "\u0950Zo\u00e9", "\u0b13Zo\u00e9\u0b13",  # signs of other scripts
    "Zo\u00e9" + chr(0x1065A), chr(0x131A9) + "Zo\u00e9" + chr(0x131AA),
    "\u0141ukasz", "\u0110\u1ee9cAnh", "\u00d8yvind", "Bob\u30c4",
])
def test_names_of_real_people_stay_free(name):
    assert not is_reserved_display_name(name)
    assert not mixes_scripts(name)


@pytest.mark.asyncio
@pytest.mark.parametrize("name", [
    chr(0x0410) + "lice",  # Cyrillic A, then Latin letters
    "Al" + chr(0x03B9) + "ce",  # Greek iota
    IVAN_PRO,
    "Bob " + chr(0x054D) + "arah",  # the second word alone
    chr(0xFF21) + chr(0x043B) + chr(0x0438),  # a full-width Latin A before Cyrillic
    chr(0x0410) + chr(0x03BB) + chr(0x03B9) + chr(0x03BA) + chr(0x03B7),  # Cyrillic A, then Greek
    chr(0xA4EE) + "lice",  # Lisu
    "Ali" + chr(0x13DF) + "e",  # Cherokee
])
async def test_a_word_in_two_alphabets_is_refused_by_the_check_and_the_save(client, db_session, name):
    await _login(client, db_session, username="carol", display_name="Carol")
    assert await _verdict(client, name) == "mixed_scripts"
    resp = await client.put(ME_URL, json={"display_name": name})
    assert (resp.status_code, resp.json()["detail"]) == (422, "display_name_mixed_scripts")


@pytest.mark.asyncio
async def test_a_member_keeps_the_mixed_name_they_already_have(client, db_session):
    await _login(client, db_session, username="ivan", display_name=IVAN_PRO, changed_days_ago=30)
    assert await _verdict(client, IVAN_PRO) == "current"
    assert (await client.get(STATE_URL)).json()["locked"] is True


@pytest.mark.asyncio
async def test_a_stored_look_alike_must_go_but_lifts_the_lock(client, db_session):
    await _login(client, db_session, username="mallory", display_name=LISU_ADMIN, changed_days_ago=30)
    assert await _verdict(client, LISU_ADMIN) == "reserved"
    assert (await client.get(STATE_URL)).json()["locked"] is False
    assert (await client.put(ME_URL, json={"display_name": "Mallory"})).status_code == 200


LISU_ALICE = "".join(map(chr, (0xA4EE, 0xA4E1, 0xA4F2, 0xA4DA, 0xA4F0)))
SMALL_CAPS_ALICE = "".join(map(chr, (0x1D00, 0x029F, 0x026A, 0x1D04, 0x1D07)))


@pytest.mark.asyncio
@pytest.mark.parametrize("copy", [
    LISU_ALICE,
    SMALL_CAPS_ALICE,
    "A" + chr(0x029F) + "ice",  # one small capital
    "A" + chr(0x0142) + "ice",  # l with a stroke
    "".join(map(chr, (0x1F150, 0x1F15B, 0x1F158, 0x1F152, 0x1F154))),  # negative circles
])
async def test_a_member_name_in_rare_letters_is_taken(client, db_session, copy):
    await make_portal_user(db_session, username="alice", display_name="Alice")
    await _login(client, db_session, username="carol", display_name="Carol")
    assert await _verdict(client, copy) == "taken"
    assert (await client.put(ME_URL, json={"display_name": copy})).status_code == 409


@pytest.mark.asyncio
@pytest.mark.parametrize("name", [
    "Alic\u0416",  # one letter reads as no Latin one: refused for its mix, not as a copy
    "Alice!",
    "\u0410\u043b\u0438\u0441\u0430",  # Alisa, in Cyrillic
])
async def test_a_name_with_another_letter_is_no_copy(client, db_session, name):
    await make_portal_user(db_session, username="alice", display_name="Alicei")
    await _login(client, db_session, username="carol", display_name="Carol")
    assert await _verdict(client, name) != "taken"


@pytest.mark.asyncio
async def test_a_reset_name_cannot_come_back_in_rare_letters(client, db_session):
    await _login(
        client, db_session, username="alice", display_name="Alice", must_set=True, changed_days_ago=30,
    )
    assert await _verdict(client, SMALL_CAPS_ALICE) == "previous"


@pytest.mark.asyncio
@pytest.mark.parametrize("name", [
    "MediaKeeper", "media keeper", "Mod\u00e9rateur", "MODERATEUR", "Moderator", "Support", "Staff",
    "S-t-a-f-f", "St@ff", "Supp\u25cbrt", "".join(map(chr, (0xA4E2, 0xA4D4, 0xA4EE, 0xA4DD, 0xA4DD))),
])
async def test_a_member_cannot_pick_a_team_name(client, db_session, name):
    await _login(client, db_session, username="carol", display_name="Carol")
    assert await _verdict(client, name) == "reserved"
    resp = await client.put(ME_URL, json={"display_name": name})
    assert (resp.status_code, resp.json()["detail"]) == (409, "display_name_reserved")


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["Staffy", "Support Lyon", "MediaKeeper Fan", "Moderato", "Support2"])
async def test_a_team_word_inside_a_longer_name_is_free(client, db_session, name):
    await _login(client, db_session, username="carol", display_name="Carol")
    assert await _verdict(client, name) == "free"


@pytest.mark.asyncio
async def test_a_member_keeps_the_team_name_they_already_have(client, db_session):
    await _login(client, db_session, username="dave", display_name="Support", changed_days_ago=30)
    assert await _verdict(client, "Support") == "current"
    assert (await client.get(STATE_URL)).json()["locked"] is True


@pytest.mark.asyncio
async def test_an_admin_may_wear_a_team_name(client, db_session):
    await _login(client, db_session, username="olivia", display_name="Olivia", role="admin")
    assert await _verdict(client, "MediaKeeper") == "free"


SAMPLE = """# confusables.txt
# Date: 2026-01-02, 00:00:00 GMT
# Version: 1.2.3
0430 ;\t0061 ;\tMA\t# Cyrillic small a
0432 ;\t0299 ;\tMA\t# Cyrillic small ve, a small capital B
0111 ;\t0064 0335 ;\tMA\t# d with a stroke
0416 ;\t0416 0301 ;\tMA\t# no Latin reading
FF41 ;\t0061 ;\tMA\t# full-width a, already folded by NFKD
007C ;\t006C ;\tMA\t# vertical bar
0031 ;\t006C ;\tMA\t# digit one, left alone
"""


def test_the_table_builder_keeps_what_reads_as_latin_letters():
    source = render(SAMPLE)
    built: dict = {}
    exec(source, built)  # noqa: S102 -- the module this script has just written
    codes = {code: latin for latin, row in built["LOOKALIKES"].items() for code in row.split()}

    assert "version 1.2.3, 2026-01-02" in source
    assert {k: codes.get(k) for k in ("0430", "0432", "0111", "007C")} == {
        "0430": "a", "0432": "b", "0111": "d", "007C": "l",
    }
    assert codes["1D00"] == "a"  # a small capital, by its name alone
    assert not {"0416", "FF41", "0031"} & codes.keys()


def test_the_table_builder_refuses_another_file():
    with pytest.raises(SystemExit):
        render("0430 ; 0061 ; MA")
