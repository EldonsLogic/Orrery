"""BPL-075 (was BPL-083, folded): the draft's id, snake_case and i18n-key checks use `re.fullmatch`. With `.match` and a `$` anchor a value
ending in one newline passed (`$` also matches before a final newline). Today the hostile-text filter refuses any newline
first; these checks must hold on their own too (defence in depth), so each one is also tested with that filter bypassed."""
import pytest
from cr_support import good_draft

from component_request import RequestError, codes, draft, validate_draft
from component_request.draft import _ID, _KEY, _SNAKE

FIX = {"owner": {"github": "example-owner"}, "licence": {"spdx": "LicenseRef-Proprietary"}}


@pytest.mark.parametrize("pattern,value", [(_ID, "sales.visit_checklist.manage"), (_SNAKE, "sales_clerk"),
                                           (_KEY, "sales.visit_checklist.title")])
def test_each_pattern_refuses_a_trailing_newline(pattern, value):
    assert pattern.fullmatch(value)
    assert not pattern.fullmatch(value + "\n")


def _field(d, i):
    return d["spec"]["fields"][i]


def _select(d):
    d["spec"]["fields"].append({"entity": "visit_checklist", "name": "status", "type": "select", "required": True,
                                "options": ["open", "done\n"]})


CASES = {
    "capability id": (lambda d: [d["manifest"]["provides"][0].update(capability="sales.visit_checklist.manage\n"),
                                 d["spec"]["capabilities"][0].update(id="sales.visit_checklist.manage\n")]),
    "field name": lambda d: _field(d, 0).update(name="result\n"),
    "select option": _select,
    "link target": lambda d: _field(d, 1).update(target="customer\n"),
    "permission role": lambda d: d["spec"]["permissions"][0].update(role="sales_clerk\n"),
    "i18n key": lambda d: d["spec"]["i18n_keys"].__setitem__(0, "sales.visit_checklist.title\n"),
}


def test_the_good_draft_passes():
    validate_draft(good_draft(), "CR-1", FIX)


@pytest.mark.parametrize("check", sorted(CASES))
def test_a_trailing_newline_is_refused(check):
    d = good_draft()
    CASES[check](d)
    with pytest.raises(RequestError):
        validate_draft(d, "CR-1", FIX)


@pytest.mark.parametrize("check", sorted(CASES))
def test_each_check_refuses_a_trailing_newline_on_its_own(check, monkeypatch):
    monkeypatch.setattr(draft, "clean", lambda s: s)   # bypass the hostile-text filter to reach this check
    d = good_draft()
    CASES[check](d)
    with pytest.raises(RequestError) as e:
        validate_draft(d, "CR-1", FIX)
    assert e.value.code == codes.MALFORMED_DRAFT
