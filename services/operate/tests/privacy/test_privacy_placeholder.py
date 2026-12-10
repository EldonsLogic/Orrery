"""OPR-045: swap highly sensitive values for placeholders and restore them. Synthetic data only."""
import copy
import pathlib
import pickle

import pytest

from privacy.gate import MarketRefused, check_market
from privacy.placeholder import PlaceholderMap, PlaceholderRefused, restore, restore_value, swap, swap_value

NID = "29001011234567"            # synthetic 14-digit Egyptian-style national id
IBAN = "EG380019000500000000263180002"  # the published example IBAN shape, not a real account
SENS = {"identity_document": [NID, "A1234567"], "bank_details": [IBAN], "salary": [12000],
        "sensitive_category": ["diabetes", "سكري"]}


def roundtrip(text, sensitive=SENS):
    m = PlaceholderMap()
    out = swap(text, sensitive, m)
    return out, m, restore(out, m)


@pytest.mark.parametrize("text", [
    f"Mona Adel, national id {NID}, salary 12,000.00 EGP, IBAN {IBAN}",
    "منى عادل، الرقم القومي ٢٩٠٠١٠١١٢٣٤٥٦٧، الراتب ١٢٠٠٠ جنيه",
    "id 2900 1011 2345 67 and 2900-1011-2345-67",
    "id 2900​10112345‌67",
    "passport a1234567, condition Diabetes",
    "تشخيص: السُّكَّري",
    "salary 12000 then 12000.0",
])
def test_sensitive_values_never_left_and_restore_is_exact(text):
    out, m, back = roundtrip(text)
    assert back == text
    for v in ("29001011234567", "2900", "1234567", "12000", "12,000", "١٢٠٠٠", "٢٩٠٠", "iabetes", "سكري", "السُّكَّري",
              "0019000500000000263180002"):
        assert v not in out
    assert "[[" in out and len(m) >= 1


def test_names_and_business_details_pass_through():
    text = "Mona Adel ordered 3 items, invoice SO-1042, total 1,250.00 EGP, due 2026-12-07, mona@example.com"
    out, m, _ = roundtrip(text)
    assert out == text and len(m) == 0


def test_unknown_long_numbers_and_ibans_are_swapped_too():
    out, _, back = roundtrip("other id 28512310123456 and SA0380000000608010167519", {})
    assert "28512310123456" not in out and "SA03" not in out and back.startswith("other id 2851")


def test_same_value_same_placeholder_and_tags():
    out, m, _ = roundtrip(f"{NID} / {NID} / 12000 / {IBAN}")
    assert out == "[[ID_1]] / [[ID_1]] / [[SALARY_2]] / [[BANK_3]]" and len(m) == 3


@pytest.mark.parametrize("reply", [
    "see [[ID_9]]", "see [ID_1]", "see [[ ID_1 ]]", "see [[id_1]]", "see [[ID_١]]", "see ⟦ID_1⟧", "see ID_1",
    "see [[ID-1]]", "see 【ID_1】",
])
def test_restore_refuses_invented_or_altered_placeholders(reply):
    _, m, _ = roundtrip(f"id {NID}")
    with pytest.raises(PlaceholderRefused) as e:
        restore(reply, m)
    assert e.value.reason == "unknown_placeholder" and NID not in str(e.value)


def test_restore_plain_reply_and_tool_arguments():
    out, m, _ = roundtrip(f"pay salary to {IBAN}")
    assert restore("Done.", m) == "Done."
    args = {"iban": "[[BANK_1]]", "lines": [{"note": "for [[BANK_1]]"}], "n": 2}
    assert restore_value(args, m) == {"iban": IBAN, "lines": [{"note": f"for {IBAN}"}], "n": 2}
    with pytest.raises(PlaceholderRefused):
        restore_value({"[[BANK_1]]": 1}, m)


def test_swap_value_tool_result():
    m = PlaceholderMap()
    res = swap_value({"employee": "Mona Adel", "salary": 12000, "nid": NID, "days": 22, "ok": True}, SENS, m)
    assert res == {"employee": "Mona Adel", "salary": "[[SALARY_1]]", "nid": "[[ID_2]]", "days": 22, "ok": True}
    with pytest.raises(PlaceholderRefused):
        swap_value({NID: 1}, SENS, PlaceholderMap())


@pytest.mark.parametrize("text, sensitive, reason", [
    ("already [[ID_1]] here", {}, "placeholder_in_input"),
    ("already [ num 4 ] here", {}, "placeholder_in_input"),
    ("x", {"name": ["Mona"]}, "unknown_class"),
    ("x", {"identity_document": ["12"]}, "bad_value"),
    ("x", {"identity_document": [1.5]}, "bad_value"),
    ("x", {"identity_document": "29001011234567"}, "bad_value"),
    ("x", {"salary": ["twelve"]}, "bad_value"),
    ("x", {"salary": [True]}, "bad_value"),
    (None, {}, "not_text"),
    ("x" * 100_001, {}, "too_large"),
])
def test_swap_refuses_when_unsure(text, sensitive, reason):
    with pytest.raises(PlaceholderRefused) as e:
        swap(text, sensitive, PlaceholderMap())
    assert e.value.reason == reason


def test_map_never_exposed_and_closed_after_call():
    out, m, _ = roundtrip(f"id {NID}")
    assert NID not in repr(m) and NID not in str(m) and NID not in repr(vars(type(m)))
    for f in (pickle.dumps, copy.copy, copy.deepcopy):
        with pytest.raises(TypeError):
            f(m)
    m.close()
    assert len(m) == 0
    with pytest.raises(PlaceholderRefused) as e:
        restore(out, m)
    assert e.value.reason == "map_closed"


def test_module_has_no_logging_network_or_wiring():
    src = (pathlib.Path(__file__).parents[2] / "privacy" / "placeholder.py").read_text()
    for bad in ("import logging", "print(", "socket", "requests", "urllib", "http", "open("):
        assert bad not in src
    root = pathlib.Path(__file__).parents[2]
    users = [p for p in root.rglob("*.py") if "tests" not in p.parts and p.name != "placeholder.py"
             and "placeholder import" in p.read_text()]
    assert users == []  # not wired to any model call until the partner agrees to amend Q-881


def test_egypt_market_gate_still_closed():
    with pytest.raises(MarketRefused):
        check_market("EG")
