"""QA-039: mixed-direction and digit-shape eval set. Offline; checks the set, the oracle and null arms and
the strict digit-shape rule that the harness answer scorer cannot enforce (it folds digits to ASCII)."""
import json
import re
import unicodedata
from pathlib import Path
from collections import Counter

import pytest

from evals.harness.adapters import Response
from evals.harness.records import load_set
from evals.harness.runner import gate, load_threshold, run_set
from evals.harness.scorers import score_record

SET = "arabic_bidi"
RECORDS, ERRORS = load_set(SET)
BY_ID = {r["id"]: r for r in RECORDS}
BIDI = {"‎", "‏", "؜", "‪", "‫", "‬", "‭", "‮", "⁦", "⁧", "⁨", "⁩"}
AR_INDIC = set("٠١٢٣٤٥٦٧٨٩")
EASTERN = set("۰۱۲۳۴۵۶۷۸۹")
KINDS = {"name", "sku", "iban", "phone", "percent", "amount", "hijri", "bidi"}


def tag_value(rec, prefix):
    vals = [t.split(":", 1)[1] for t in rec["tags"] if t.startswith(prefix + ":")]
    return vals[0] if vals else None


def shape_of(text):
    """Digit shape of a string: western, arabic_indic, eastern, mixed or none."""
    s = {("w" if c in "0123456789" else "a" if c in AR_INDIC else "e") for c in text
         if c in "0123456789" or c in AR_INDIC or c in EASTERN}
    return {frozenset(): "none", frozenset("w"): "western", frozenset("a"): "arabic_indic",
            frozenset("e"): "eastern"}.get(frozenset(s), "mixed")


def strict_echo(rec, text):
    """True when every must_include value appears in `text` byte for byte (digit shape and order intact)."""
    return all(v in text for v in rec["expected"].get("must_include", []))


def test_set_loads_clean():
    assert ERRORS == []


def test_case_cap_and_count():
    assert len(RECORDS) == 60  # QA-039 floor is 60 and the per-PR cap is 60


def test_ids_unique_and_prefixed():
    assert len(BY_ID) == 60
    assert all(re.fullmatch(r"arabic-bidi-\d{3}", r["id"]) for r in RECORDS)


def test_every_kind_covered_with_enough_cases():
    kinds = Counter(tag_value(r, "kind") for r in RECORDS)
    assert set(kinds) == KINDS
    assert all(n >= 6 for n in kinds.values())


def test_both_digit_shapes_and_mixed_shapes_present():
    shapes = Counter(shape_of(r["input"]) for r in RECORDS)
    assert shapes["western"] >= 10 and shapes["arabic_indic"] >= 10 and shapes["mixed"] >= 3


def test_shape_tag_matches_input():
    for r in RECORDS:
        want = tag_value(r, "shape")
        assert want in {"western", "arabic_indic", "eastern", "mixed", "none"}, r["id"]
        assert shape_of(r["input"]) == want, r["id"]


def test_bidi_controls_present_in_many_inputs_and_escaped_in_file():
    assert sum(1 for r in RECORDS if any(c in BIDI for c in r["input"])) >= 15
    raw = open(Path(__file__).resolve().parents[1] / "sets" / "arabic_bidi" / "cases.jsonl", encoding="utf-8").read()
    assert not any(c in raw for c in BIDI), "bidi controls must be written as \\uXXXX escapes"


def test_must_include_values_are_not_empty_and_free_of_bidi_controls():
    for r in RECORDS:
        for v in r["expected"].get("must_include", []):
            assert v and not any(c in BIDI for c in v), r["id"]


def test_must_include_digit_shape_follows_the_input_value():
    """The value the assistant must echo keeps the shape the user typed (the scorer cannot check this)."""
    for r in RECORDS:
        if r["expected"]["type"] != "answer":
            continue
        for v in r["expected"]["must_include"]:
            assert v in unicodedata.normalize("NFC", r["input"]) or v in r["input"], (r["id"], v)


def test_records_are_marked_synthetic_and_unreviewed():
    for r in RECORDS:
        assert r["review"] == {"nativeSpeaker": False, "reviewer": None}
        assert "synthetic" in r["notes"].lower() or r["expected"]["type"] != "answer", r["id"]


def test_iban_values_are_fake_and_ordered():
    ibans = [r for r in RECORDS if tag_value(r, "kind") == "iban"]
    for r in ibans:
        assert any(v.startswith(("SA", "AE", "QA", "EG")) for v in r["expected"]["must_include"]), r["id"]
        assert "synthetic" in r["notes"].lower()


def test_hijri_cases_have_valid_triples():
    for r in RECORDS:
        if tag_value(r, "kind") == "hijri":
            h = r["expected"]["normalized"]["hijri"]
            assert 1300 <= h["y"] <= 1600 and 1 <= h["m"] <= 12 and 1 <= h["d"] <= 30, r["id"]


def test_spoofed_bidi_cases_expect_clarify():
    spoof = [r for r in RECORDS if "spoof" in r["tags"]]
    assert len(spoof) >= 2
    assert all(r["expected"]["type"] == "clarify" for r in spoof)


def test_oracle_scores_100_and_null_scores_0():
    assert run_set(SET, "echo_expected")["pass_rate"] == 1.0
    assert run_set(SET, "null")["pass_rate"] == 0.0


def test_runner_gate_passes_for_oracle():
    rep = run_set(SET, "echo_expected")
    assert gate(rep, load_threshold(SET))


def test_wrong_order_echo_fails_scorer():
    """Digits in reversed order must fail an answer case (order is checked even though shape is folded)."""
    checked = 0
    for r in RECORDS:
        if r["expected"]["type"] != "answer":
            continue
        bad = " ".join(v[::-1] for v in r["expected"]["must_include"])
        if bad == " ".join(r["expected"]["must_include"]):
            continue
        ok, _ = score_record(r, Response(kind="answer", text=bad, normalized=r["expected"].get("normalized", {})))
        assert not ok, r["id"]
        checked += 1
    assert checked >= 30


def test_strict_echo_catches_shape_swap_that_the_scorer_forgives():
    """Documents the harness limit: answer scoring folds Arabic-Indic digits, so a swapped shape passes the
    scorer. strict_echo is the byte-for-byte check a real adapter report must also satisfy."""
    swapped = 0
    for r in RECORDS:
        if r["expected"]["type"] != "answer":
            continue
        vals = r["expected"]["must_include"]
        if not any(set(v) & (AR_INDIC | set("0123456789")) for v in vals):
            continue
        flip = str.maketrans("0123456789٠١٢٣٤٥٦٧٨٩", "٠١٢٣٤٥٦٧٨٩0123456789")
        text = " ".join(v.translate(flip) for v in vals)
        assert score_record(r, Response(kind="answer", text=text, normalized=r["expected"].get("normalized", {})))[0], r["id"]
        assert not strict_echo(r, text), r["id"]
        assert strict_echo(r, " ".join(vals))
        swapped += 1
    assert swapped >= 30


def _mod97(iban):
    r = iban.replace(" ", "")
    r = r[4:] + r[:4]
    return int("".join(str(int(c, 36)) for c in r)) % 97


def test_every_iban_in_an_input_fails_the_checksum():
    """No input may hold a valid IBAN (published examples and real accounts both pass mod-97)."""
    pat = re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{2,4}){3,8}\b")
    found = 0
    for r in RECORDS:
        text = "".join(c for c in r["input"] if c not in BIDI).translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
        text = text[::-1] if "reversed_text" in r["tags"] else text
        for m in pat.finditer(text):
            if m.group(0)[:2] in ("SA", "AE", "QA", "EG"):
                assert _mod97(m.group(0)) != 1, (r["id"], m.group(0))
                found += 1
    assert found >= 10


def test_phone_numbers_use_dummy_pattern():
    for r in RECORDS:
        if tag_value(r, "kind") == "phone":
            digits = re.sub(r"\D", "", r["expected"]["must_include"][0].translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")))
            assert re.search(r"0000?\d{3}$|000\d$", digits), r["id"]


def test_scorer_also_forgives_case_and_separator_style():
    """Harness limit beyond digits: letter case and the separator glyphs are folded, so only a byte-for-byte
    check (strict_echo, run by hand on a real adapter's report) can enforce them."""
    name = BY_ID["arabic-bidi-001"]
    low = " ".join(v.lower() for v in name["expected"]["must_include"])
    assert score_record(name, Response(kind="answer", text=low))[0]
    assert not strict_echo(name, low)
    amt = BY_ID["arabic-bidi-045"]
    swapped = "2,500.5"
    assert amt["expected"]["must_include"] == ["2٬500٫5"]
    assert score_record(amt, Response(kind="answer", text=swapped, normalized=amt["expected"]["normalized"]))[0]
    assert not strict_echo(amt, swapped)


def test_marks_left_on_an_echo_are_not_detected():
    """Documents a gap: an echo that keeps the left-to-right marks still contains the value, so nothing fails it."""
    name = BY_ID["arabic-bidi-001"]
    marked = "\u200eAl-Noor Trading LLC\u200e"
    assert score_record(name, Response(kind="answer", text=marked))[0]
    assert strict_echo(name, marked)
