"""The screen of the full recalculation has a sentence for all that the server can say of it, in both languages."""
import json
import re
from pathlib import Path

import pytest

from constants import full_recalc as told
from models.portal.profile import UserProfile
from services.portal.achievement_defs import ACHIEVEMENT_DEFS
from services.portal.full_recalc._apply import SIMULATION_LASTS
from services.portal.full_recalc._policy import TAKEN_BECAUSE
from services.portal.profile_decorations import stale_decoration_updates
from services.portal.trophy_how_to import how_to

_FRONT = Path(__file__).resolve().parents[2] / "frontend/src"
# A setting, or what names a line of the journal.
_NOT_SAID = re.compile("_KEY$|^LAST_TRACES$")
REFUSALS = {code for name, code in vars(told).items() if name.isupper() and isinstance(code, str) and not _NOT_SAID.search(name)}


@pytest.fixture(params=["fr", "en"])
def locale(request) -> dict:
    return json.loads((_FRONT / f"locales/{request.param}.json").read_text(encoding="utf-8"))


@pytest.fixture
def texts(locale) -> dict:
    return locale["portal"]["admin"]["debug"]["recalc"]


def test_every_refusal_has_its_sentence(locale, texts):
    assert told.PLAN_CHANGED in REFUSALS and told.RECALC_AWAITED_KEY not in REFUSALS
    said = texts["errors"].keys() | locale["common"]["apiError"].keys()
    assert REFUSALS <= said and texts["errors"].keys() <= REFUSALS


@pytest.mark.parametrize(("group", "codes"), [
    ("taken", told.TakenBecause), ("kept", told.KeptBecause), ("step", told.Step), ("running", told.Work),
])
def test_every_code_has_its_sentence(texts, group, codes):
    assert texts[group].keys() == set(codes)


def test_a_cut_work_is_told_of_whether_it_had_written_or_not(texts):
    writes = {told.Work.APPLY, told.Work.UNDO}
    assert texts["cut"].keys() == set(told.Work) | {f"{work}Written" for work in writes}


def test_a_sentence_only_asks_for_the_numbers_of_its_trophy(texts):
    """What was found, what is asked for, how it is earned, and the numbers of its rule."""
    for trophy in ACHIEVEMENT_DEFS:
        rule = how_to(trophy)
        if rule["rule"] in TAKEN_BECAUSE:
            asked = set(re.findall(r"{(\w+)}", texts["taken"][TAKEN_BECAUSE[rule["rule"]]]))
            assert asked <= {"n", "m", "condition", *rule["values"]}, trophy["id"]


def test_what_a_member_wears_no_more_has_a_name(texts):
    worn = UserProfile(selected_title="a.title", avatar_effect="an-effect", selected_badges=["movie_buff_1"])
    assert texts["decoration"].keys() == stale_decoration_updates(worn, set()).keys()


def test_it_promises_no_longer_than_it_lasts(texts):
    assert (told.UNDO_KEPT_FOR.days, SIMULATION_LASTS.total_seconds()) == (30, 6 * 3600)
    assert all("30" in texts[key] for key in ("applyHint", "confirmUndoable"))


@pytest.mark.parametrize(("name", "codes"), [("RECALC_WORK", told.Work), ("RECALC_STATE", told.WorkState)])
def test_the_page_knows_the_same_codes(name, codes):
    source = (_FRONT / "constants/fullRecalc.ts").read_text(encoding="utf-8")
    block = re.search(rf"{name} = Object\.freeze\(\{{(.+?)\}}\s*as const\)", source, re.S)
    assert block and set(re.findall(r": '(\w+)'", block[1])) == set(codes)
