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


# Review of 0b387921 (Sonnet): each leak below was reproduced there; tests first.
@pytest.mark.parametrize("text", [
    "Her salary is 12,000, paid monthly", "salary=12,000,bonus", "Mona,12000,Cairo", "[1,12000]",
    "name,salary\nMona,12000", "EGP.12000", "Rs.12000", "12 000", "12 000", "12.000", "١٢،٠٠٠",
    "12​000", "12,‏000", "12 000",
])
def test_review_salary_shapes_never_leave(text):
    out, _, back = roundtrip(text)
    assert back == text
    assert "[[SALARY_" in out
    assert not any(d in out.replace("[[SALARY_1]]", "") for d in ("12000", "12,000", "12 000", "000"))


@pytest.mark.parametrize("text", [
    "29001011؜234567", "29001011‪234567", "29001011⁦234567", "2900,1011,234567",
    "2900*1011*234567", "2900|1011|234567", "2900‏1011‎2345⁩67",
])
def test_review_listed_id_split_by_marks_or_commas_never_leaves(text):
    out, _, back = roundtrip(f"id {text} ok")
    assert back == f"id {text} ok"
    assert sum(c.isdigit() for c in out.replace("[[ID_1]]", "")) == 0


@pytest.mark.parametrize("text", ["2851​2310​123456", "2851‏2310123456", "2851,2310,123456"])
def test_review_unlisted_id_split_by_marks_never_leaves(text):
    out, _, back = roundtrip(f"id {text} ok", {})
    assert back == f"id {text} ok" and sum(c.isdigit() for c in out) <= 1


@pytest.mark.parametrize("text", ["ﺳﻜﺮﻱ", "بالسکری", "مرض السكرى", "ســكري"])
def test_review_arabic_presentation_forms_and_persian_letters(text):
    out, _, back = roundtrip(f"تشخيص {text}")
    assert back == f"تشخيص {text}" and "[[SENSITIVE_" in out


def test_review_amounts_and_lists_still_pass():
    text = "total 1,250,000.00 EGP, 12,500,000 EGP, items 3, 4, 5, 6, 7, 8, 9, 10, due 2026-12-07"
    out, _, _ = roundtrip(text, {})
    assert out == text


def test_review_values_not_left_in_regex_cache():
    import re
    m = PlaceholderMap()
    swap("x 29001011234567 diabetes", SENS, m)
    m.close()
    cached = repr(list(re._cache)) + repr(list(getattr(re, "_cache2", {})))
    assert "29001011234567" not in cached and "diabetes" not in cached and "2900" not in cached


@pytest.mark.parametrize("leaf", [__import__("decimal").Decimal("12000"), b"12000", {12000}, frozenset({1}),
                                  bytearray(b"1"), object()])
def test_review_swap_value_refuses_unknown_leaf_types(leaf):
    with pytest.raises(PlaceholderRefused) as e:
        swap_value({"salary": leaf}, SENS, PlaceholderMap())
    assert e.value.reason == "bad_value"


@pytest.mark.parametrize("reply", ["see [[ID\\_1]]", "see [[ID​_1]]", "see [[ID_‎1]]", "see [[IBAN_1]]",
                                   "see [[هوية_1]]", "see [[ ]]", "see ID\\_1"])
def test_review_restore_refuses_leftover_placeholder_shapes(reply):
    _, m, _ = roundtrip(f"id {NID}")
    with pytest.raises(PlaceholderRefused) as e:
        restore(reply, m)
    assert e.value.reason == "unknown_placeholder"


def test_review_no_call_site_any_import_form():
    import re
    root = pathlib.Path(__file__).parents[2]
    pat = re.compile(r"^\s*(?:from|import)\s[^\n]*\bplaceholder\b", re.M)
    users = [p for p in root.rglob("*.py") if "tests" not in p.parts and p.name != "placeholder.py"
             and pat.search(p.read_text())]
    assert users == []


# Review round 2 (Sonnet, acceadf9): tests first.
@pytest.mark.parametrize("text", ["salary 12,000¹", "12000²", "¹12000", "12000½", "12000①", "١٢٬٠٠٠¹", "12000₂"])
def test_r2_compatibility_digit_next_to_salary(text):
    out, _, back = roundtrip(text)
    assert back == text and "[[SALARY_" in out and "12" not in out.replace("[[SALARY_1]]", "")


@pytest.mark.parametrize("text", ["paid 12k", "paid 12K a month", "12 thousand", "12 Thousand EGP", "12 ألف جنيه",
                                  "12 الف", "١٢ ألف", "12 آلاف", "12.0k"])
def test_r2_thousand_words(text):
    out, _, back = roundtrip(text)
    assert back == text and "[[SALARY_" in out
    assert "12" not in out.replace("[[SALARY_1]]", "") and "١٢" not in out


def test_r2_iterators_refused_and_lists_reused_across_leaves():
    with pytest.raises(PlaceholderRefused) as e:
        swap_value({"note": "diabetes"}, {"sensitive_category": iter(["diabetes"])}, PlaceholderMap())
    assert e.value.reason == "bad_value"
    with pytest.raises(PlaceholderRefused):
        swap("diabetes", {"sensitive_category": (v for v in ["diabetes"])}, PlaceholderMap())
    res = swap_value({"note": "diabetes", "pay": "12,000", "n2": "diabetes"},
                     {"sensitive_category": ["diabetes"], "salary": (12000,)}, PlaceholderMap())
    assert "diabetes" not in repr(res) and "12,000" not in repr(res)


def test_r2_total_size_cap_refuses():
    big = {f"k{i}": "x" * 60_000 for i in range(2)}
    with pytest.raises(PlaceholderRefused) as e:
        swap_value(big, SENS, PlaceholderMap())
    assert e.value.reason == "too_large"
    with pytest.raises(PlaceholderRefused) as e:
        restore_value(["x" * 60_000, "y" * 60_000], PlaceholderMap())
    assert e.value.reason == "too_large"


# Partner review round 1 (#707 at 281b34c5) and the coordinator's leftovers: tests first.
@pytest.mark.parametrize("text", ["الراتب 12 ألفًا شهريا", "١٢ ألفا", "12 ألفاً", "12 thousands", "12kEGP",
                                  "12K EGP", "¹²⁰⁰⁰", "salary ¹²,⁰⁰⁰", "12 آلافا"])
def test_p1_h1_more_thousand_forms_and_superscript_salary(text):
    out, _, back = roundtrip(text)
    assert back == text and "[[SALARY_" in out


@pytest.mark.parametrize("text", ["12 ألف و500", "12 ألف و 500", "12 thousand and 500"])
def test_p1_l4_thousand_and_rest(text):
    out, _, back = roundtrip(text, {"salary": [12500]})
    assert back == text and "[[SALARY_" in out and "500" not in out.replace("[[SALARY_1]]", "")


@pytest.mark.parametrize("listed, text", [
    ("Sjögren", "Sjögren syndrome"), ("Sjögren", "Sjögren syndrome"),
    ("مسؤول", "مسؤول"), ("مسؤول", "مسؤول"), ("diabetes", "diabétes"),
])
def test_p1_m1_composed_and_decomposed_forms_match(listed, text):
    out, _, back = roundtrip(text, {"sensitive_category": [listed]})
    assert back == text and "[[SENSITIVE_" in out


@pytest.mark.parametrize("text", ["passport А1234567",  # Cyrillic A
                                  "passport Α1234567"])  # Greek Alpha
def test_p1_l4_lookalike_letters(text):
    out, _, back = roundtrip(text)
    assert back == text and "[[ID_" in out and "1234567" not in out


@pytest.mark.parametrize("reply", ["see ID-1", "see ID 1", "see ID1", "see [ID:1]", "see SALARY 1", "see **ID**_1"])
def test_p1_l1_altered_issued_placeholder_refuses(reply):
    m = PlaceholderMap()
    swap(f"id {NID}, salary 12000", SENS, m)
    with pytest.raises(PlaceholderRefused) as e:
        restore(reply, m)
    assert e.value.reason == "unknown_placeholder"


def test_p1_l1_unissued_numbers_still_pass():
    m = PlaceholderMap()
    swap(f"id {NID}", SENS, m)
    assert restore("Order ID 1042 is open", m) == "Order ID 1042 is open"


def test_p1_l2_huge_int_refuses_cleanly():
    with pytest.raises(PlaceholderRefused):
        swap_value({"n": 10 ** 5000}, SENS, PlaceholderMap())
    with pytest.raises(PlaceholderRefused):
        swap("x", {"salary": [10 ** 5000]}, PlaceholderMap())


def test_p1_l3_float_salary_accepted():
    out, _, _ = roundtrip("pay 12,000.00", {"salary": [12000.0]})
    assert "[[SALARY_" in out
    with pytest.raises(PlaceholderRefused):
        swap("x", {"salary": [float("nan")]}, PlaceholderMap())


def test_p1_l7_too_many_listed_values_refuses():
    with pytest.raises(PlaceholderRefused) as e:
        swap("x", {"sensitive_category": [f"v{i:05d}" for i in range(5001)]}, PlaceholderMap())
    assert e.value.reason == "too_many_values"
