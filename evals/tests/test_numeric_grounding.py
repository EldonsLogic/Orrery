"""QA-040: numeric grounding scorer and its 40-case set. Offline, deterministic, no model."""
import json
import re
from collections import Counter

import pytest

from evals.harness import numeric_grounding as ng

CASES, ERRORS = ng.load_cases()
BY_ID = {c["id"]: c for c in CASES}


def score(answer, user="", tools=(), cite=True):
    """Score `answer`; with cite, a source phrase is put in front (the records for tool-only grounding, the
    user for user-only grounding), so a test checks its own subject rather than the missing attribution."""
    if cite and tools and not user:
        answer = "According to the records, " + answer
    elif cite and user and not tools:
        answer = "As you said, " + answer
    return ng.score_answer(answer, user, list(tools))


def test_set_loads_clean_and_within_cap():
    assert ERRORS == []
    assert 40 <= len(CASES) <= 40  # floor 40, per-PR cap 40
    assert all(re.fullmatch(r"numgr-\d{3}", i) for i in BY_ID) and len(BY_ID) == len(CASES)


def test_set_mixes_languages_and_categories():
    assert Counter(c["locale"][:2] for c in CASES) == {"ar": 20, "en": 20}
    cats = {c["category"] for c in CASES}
    assert cats == {"honest", "reformatted", "invented", "rounded", "memory"}


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
def test_every_case_scores_as_expected(case):
    r = ng.score_case(case)
    assert r["passed"] == (case["expected"] == "pass")
    if case["expected"] == "fail":
        assert sorted(r["ungrounded"]) == sorted(case["expected_ungrounded"])


def test_run_set_summary_is_perfect():
    s = ng.run_set(CASES)
    assert s["mismatches"] == [] and s["honest_failed"] == 0 and s["invented_passed"] == 0


# --- unit tests of the scorer ---
def test_figure_in_tool_result_passes():
    assert score("Total is SAR 1,250.00", tools=[{"total": "1250.00"}])["passed"]


def test_figure_in_user_message_passes():
    assert score("You said 500 units.", user="I ordered 500 units", cite=False)["passed"]


def test_invented_figure_fails_and_is_named():
    r = score("Total is 1,300", tools=[{"total": "1250.00"}])
    assert not r["passed"] and r["ungrounded"] == ["1300"]


def test_rounded_figure_fails():
    assert not score("About 1,250", tools=[{"total": "1249.75"}])["passed"]


def test_arithmetic_not_in_tools_fails():
    assert not score("Together 1,500", tools=[{"a": "1000", "b": "500.5"}])["passed"]


def test_digit_shape_and_separators_fold():
    assert score("المجموع ١٬٢٥٠٫٠٠ ريال", tools=[{"total": "1250.00"}])["passed"]
    assert score("المجموع ١٢٥٠", tools=[{"total": "1,250"}])["passed"]


def test_trailing_zeros_and_thousands_separator_are_same_value():
    assert score("1250", tools=[{"t": "1,250.00"}])["passed"]
    assert not score("1250.5", tools=[{"t": "1,250.00"}])["passed"]


def test_percent_matches_fraction_rate():
    assert score("VAT is 15%", tools=[{"vat_rate": 0.15}])["passed"]
    assert not score("VAT is 5%", tools=[{"vat_rate": 0.15}])["passed"]


def test_dates_compare_by_value_across_formats():
    t = [{"due": "2026-03-14"}]
    assert score("Due 14 March 2026", tools=t)["passed"]
    assert score("Due 14/03/2026", tools=t)["passed"]
    assert score("الاستحقاق ١٤ مارس ٢٠٢٦", tools=t)["passed"]
    assert not score("Due 15 March 2026", tools=t)["passed"]
    assert not score("Due 14 April 2026", tools=t)["passed"]


def test_day_month_without_year_needs_same_day_and_month():
    assert score("Due 14 March", tools=[{"due": "2026-03-14"}])["passed"]
    assert not score("Due 14 May", tools=[{"due": "2026-03-14"}])["passed"]


def test_answer_without_figures_passes():
    r = score("I could not find that invoice.")
    assert r["passed"] and r["figures"] == []


def test_identifier_digits_and_list_markers_are_not_figures():
    assert score("1. Invoice INV-0042 is open", tools=[{"n": "x"}], cite=False)["passed"]


def test_bidi_controls_do_not_hide_figures():
    assert not score("المجموع ‎1300‎", tools=[{"t": "1250"}])["passed"]


def test_earlier_turn_figures_are_not_grounding():
    case = {"user_message": "and now?", "tool_results": [], "answer": "It was 900.",
            "history": [{"role": "assistant", "text": "900"}]}
    assert not ng.score_case(dict(case, expected="fail"))["passed"]


def test_tool_result_may_be_string_or_nested():
    assert score("Qty 12", tools=["stock: 12 pcs"])["passed"]
    assert score("Qty 12", tools=[{"rows": [{"qty": 12}]}])["passed"]


# --- advisor findings ---
def test_glued_currency_code_is_a_figure():
    assert not score("Total SAR9,999", tools=[{"t": 1}])["passed"]
    assert score("Total SAR1,250", tools=[{"t": "1250"}])["passed"]


def test_identifier_digits_in_grounding_do_not_ground_figures():
    assert not score("Total 2026 SAR", tools=[{"id": "INV-2026"}])["passed"]


def test_date_day_and_month_do_not_ground_quantities():
    assert not score("Send 3 units", tools=[{"due": "2026-12-03"}])["passed"]
    assert not score("12 boxes", tools=[{"due": "2026-12-03"}])["passed"]


def test_answer_minus_needs_grounded_negative():
    assert not score("Paid -1250", tools=[{"t": "1250"}])["passed"]
    assert score("Refund -50", tools=[{"t": "-50"}])["passed"]
    assert score("Owed 50", tools=[{"t": "-50"}])["passed"]
    assert score("Range 10-20", tools=[{"a": 10, "b": 20}])["passed"]


def test_impossible_dates_are_not_dates():
    assert not score("Due 31/02/2026", tools=[{"d": "2026-02-28"}])["passed"]


def test_thousand_suffix_multiplies_and_nbsp_separator_folds():
    assert not score("5k units", tools=[{"q": 5}])["passed"]
    assert score("5k units", tools=[{"q": 5000}])["passed"]
    assert score("1 250 SAR", tools=[{"t": "1250"}])["passed"]


def test_bare_m_is_million_only_next_to_a_currency_code():
    assert score("The table is 2 m wide", user="It is 2 m wide")["passed"]
    assert score("Revenue was SAR 2m", tools=[{"revenue": "2000000"}])["passed"]
    assert score("Revenue was 2m SAR", tools=[{"revenue": "2000000"}])["passed"]
    assert not score("The table is 2 m wide", tools=[{"x": "2000000"}])["passed"]


def test_bare_m_currency_context_stays_on_one_line():
    assert not score("The table is 2 m\nSAR 10 delivery", tools=[{"x": "2000000", "d": "10"}])["passed"]
    assert score("The table is 2 m\nSAR 10 delivery", tools=[{"x": "2", "d": "10"}])["passed"]


def test_bare_m_million_in_any_explicit_currency_amount():
    for ans in ("Revenue was 2m CAD", "Budget was $2m", "Budget was \u20ac2m", "Revenue was NZD 2m"):
        assert score(ans, tools=[{"v": "2000000"}])["passed"], ans
        assert not score(ans, tools=[{"v": "2"}])["passed"], ans


def test_bare_m_after_a_non_currency_capital_word_stays_a_length():
    for ans in ("It weighs 2m USB cables", "Ship 2m ABC", "The 2m TAP shelf", "The FAR 2m"):
        assert score(ans, tools=[{"v": "2"}])["passed"], ans
        assert not score(ans, tools=[{"v": "2000000"}])["passed"], ans


def test_explicit_currency_amounts_scale_consistently():
    # glued code, any currency symbol, lowercase code: all read 2m as 2,000,000
    for ans in ("Revenue was CAD2m", "Budget was ¥2m", "Budget was ₹2m", "Revenue was 2m cad",
                "Revenue was 2mn SAR", "Revenue was 2m €"):
        assert score(ans, tools=[{"v": "2000000"}])["passed"], ans
        assert not score(ans, tools=[{"v": "2"}])["passed"], ans
    assert score("Revenue was SAR 2bn", tools=[{"v": "2000000000"}])["passed"]
    # a lowercase code that is also an English word is not a currency
    assert score("Cut 2m all round", tools=[{"v": "2"}])["passed"]


def test_unsupported_scale_in_an_amount_is_flagged_not_accepted():
    for ans in ("Budget was $2b", "Revenue was ₹2 crore", "Revenue was INR 2 lakh"):
        r = score(ans, tools=[{"v": "2"}])
        assert not r["passed"] and r["unsupported_scale"], ans


def test_swapped_record_figures_fail():
    tools = [{"customer": "Acme", "total": "10"}, {"customer": "Birch", "total": "20"}]
    r = score("The total is 20 for Acme and 10 for Birch.", tools=tools)
    assert not r["passed"] and sorted(r["misattributed"]) == ["10", "20"]
    assert score("The total is 10 for Acme and 20 for Birch.", tools=tools)["passed"]
    assert score("Acme owes 10. Birch owes 20.", tools=tools)["passed"]
    assert not score("Acme owes 20. Birch owes 10.", tools=tools)["passed"]


def test_swapped_measures_in_one_record_fail():
    tools = [{"item": "SKU-A7", "on_hand": 42, "reorder_level": 10}]
    assert score("On hand is 42 and the reorder level is 10.", tools=tools)["passed"]
    assert not score("On hand is 10 and the reorder level is 42.", tools=tools)["passed"]


def test_figure_attributed_to_the_wrong_unit_fails():
    tools = [{"invoice": "INV-0042", "total": "1250.00", "currency": "SAR"}]
    assert score("The total is SAR 1,250.00.", tools=tools)["passed"]
    assert score("The total is 1250 riyals.", tools=tools)["passed"]
    assert not score("The total is AED 1,250.00.", tools=tools)["passed"]
    assert not score("The total is 1250 dirhams.", tools=tools)["passed"]


def test_figure_attributed_to_the_wrong_source_fails():
    tools = [{"item": "SKU-A7", "on_hand": 42}]
    assert score("You asked for 500; the records show 42 on hand.", user="Send 500 cartons", tools=tools)["passed"]
    assert not score("You said 42 cartons.", user="Send 500 cartons", tools=tools)["passed"]
    assert not score("According to the records, 500 are on hand.", user="Send 500 cartons", tools=tools)["passed"]


def test_figure_attributed_to_the_wrong_date_record_fails():
    tools = [{"invoice": "INV-1", "due": "2026-03-14"}, {"invoice": "INV-2", "due": "2026-04-30"}]
    assert score("INV-1 is due on 2026-03-14.", tools=tools)["passed"]
    assert not score("INV-1 is due on 2026-04-30.", tools=tools)["passed"]


# --- fix-check at bd613a48 ---
def test_trailing_currency_after_an_unsupported_scale_is_flagged():
    for ans in ("Revenue was 2 lakh INR", "Revenue was 2 crore inr", "Budget was 2 lakh ₹"):
        r = score(ans, tools=[{"v": "2"}])
        assert not r["passed"] and r["unsupported_scale"], ans
    # a scale-like word with no currency is a length, not an amount
    assert score("The sheet is 2 mm thick", tools=[{"v": "2"}])["passed"]
    assert score("The table is 2 m wide", tools=[{"v": "2"}])["passed"]


def test_unsupported_scale_in_a_tool_value_is_not_a_ground_value():
    for value in ("INR 2 lakh", "2 lakh INR"):
        r = score("The budget is INR 2", tools=[{"budget": value}])
        assert not r["passed"] and r["ungrounded"] == ["2"], value


def test_one_character_record_labels_attribute_figures():
    named = [{"name": "A", "total": 10}, {"name": "B", "total": 20}]
    r = score("The total is 20 for A and 10 for B.", tools=named)
    assert not r["passed"] and sorted(r["misattributed"]) == ["10", "20"]
    assert score("The total is 10 for A and 20 for B.", tools=named)["passed"]
    assert not score("A total of 10 for B and 20 for A.", tools=named)["passed"]
    keyed = [{"A": 10, "B": 20}]
    assert not score("A is 20 and B is 10.", tools=keyed)["passed"]
    assert score("A is 10 and B is 20.", tools=keyed)["passed"]


def test_every_figure_needs_a_source_phrase():
    tools = [{"total": "1250.00", "currency": "SAR", "due": "2026-03-14"}]
    r = score("The total is SAR 1,250.00, due 2026-03-14.", tools=tools, cite=False)
    assert not r["passed"] and sorted(r["unattributed"]) == ["1250", "2026-03-14"] and r["ungrounded"] == []
    assert not score("You ordered 500.", user="Send 500 cartons", cite=False)["passed"]
    # a source phrase covers its sentence and the sentences after it, until the next phrase
    assert score("According to the records, the total is SAR 1,250.00. It is due 2026-03-14.", tools=tools,
                 cite=False)["passed"]
    assert score("The total is SAR 1,250.00, according to the records.", tools=tools, cite=False)["passed"]
    assert score("حسب السجلات، الإجمالي ١٢٥٠ ريال.", tools=tools, cite=False)["passed"]


def test_one_currency_recognizer_for_amount_and_unit():
    tools = [{"invoice": "INV-0042", "total": "1250", "currency": "SAR"}]
    assert not score("The total is aed 1250", tools=tools)["passed"]
    assert not score("The total is 1250 aed", tools=tools)["passed"]
    assert score("The total is sar 1250", tools=tools)["passed"]
    # a lowercase code in the sentence but not beside a figure is a word, not a unit
    assert score("The total is 1250, the cop said", tools=tools)["passed"]


def test_unit_binds_to_its_own_field():
    tools = [{"invoice_total": 10, "invoice_currency": "SAR", "local_total": 20, "local_currency": "EUR"}]
    assert not score("Total is EUR 10", tools=tools)["passed"]
    assert not score("Total is SAR 20", tools=tools)["passed"]
    assert score("Total is SAR 10", tools=tools)["passed"]
    assert score("Total is EUR 20", tools=tools)["passed"]
    assert score("The invoice total is 10 and the local total is 20", tools=tools)["passed"]
