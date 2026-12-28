"""OPR-016: the person who set the agent up reads, in their language, why it stopped or was refused, and what to do."""
import json
import re
from pathlib import Path

import pytest

from agentdefs import messages as M
from runtime.schedule import CODES

HERE = Path(M.__file__).resolve().parent
ENGINE = re.compile(r"frappe|erpnext|doctype|sqlite|_", re.I)


def words_in(name):
    """Every word a module of the pilot refuses with, read from its source."""
    source = (HERE / name).read_text(encoding="utf-8")
    ways = (r'(?:_need|[a-z]Refused)\(.*"([a-z_]+)"\)(?: from \w+)?$', r'^\s+"([a-z_]+)"\)$', r'code = "([a-z_]+)"$',
            r'ModelCallRefused\(None, "([a-z_]+)"')
    return {w for way in ways for w in re.findall(way, source, re.M)}


def test_every_reason_has_a_text_of_its_own_kind():
    known = {w for n in ("definition.py", "reminders.py", "usage.py", "desk.py", "host.py") for w in words_in(n)}
    assert {"killed", "daily_cap_reached", "run_claimed", "bad_answer", "not_practice_company", "draft_not_from_run",
            "no_model", "usage_unrecordable", "grant_cap_above_definition"} <= known
    known = {w for w in known if not w.startswith("def_")}                 # our own file: refused when we load it
    assert not (known | set(CODES)) - set(M.WHY), "a reason without a text"


def test_both_languages_hold_every_text_with_the_same_places():
    texts = json.loads((HERE / "i18n/pilot.json").read_text(encoding="utf-8"))
    keys = {k for k in texts["en"]}
    assert keys == set(texts["ar"]) == set(M.WHY.values()) | set(M.UNREAD.values()) | set(M.RESULTS)
    for k in keys:
        en, ar = texts["en"][k], texts["ar"][k]
        assert sorted(re.findall(r"\{\w+\}", en)) == sorted(re.findall(r"\{\w+\}", ar)), k
        assert re.search(r"[؀-ۿ]", ar) and not re.search(r"[A-Za-z]", re.sub(r"\{\w+\}", "", ar)), k
        assert not ENGINE.search(re.sub(r"\{\w+\}", "", en)) and en.count(".") >= 2, f"{k}: and what to do"


@pytest.mark.parametrize("code,detail,has", [
    ("kill_switch_engaged", "engaged", "stopped"), ("kill_switch_engaged", "unreachable", "could not"),
    ("grant_not_active", "unreachable", "could not check it"), ("grant_not_active", "revoked", "no valid permission"),
    ("grant_not_active", "missing", "no valid permission"),
    ("port_refused", "daily_cap_reached", "today"), ("port_refused", "permission_denied", "right"),
    ("port_refused", "", "our side"), ("draft_not_from_run", "", "our side"), ("something_new", "", "our side"), ("owner_permission_lost", "", "role")])
def test_the_text_names_the_problem(code, detail, has):
    assert has in M.explain(code, detail, "en")
    assert M.explain(code, detail, "ar") != M.explain(code, detail, "en") == M.explain(code, detail, "fr")
