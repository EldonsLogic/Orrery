"""OPR-008 (ADR-0112): class, `retryable`, owner action and text of the two report errors settled.

Since error catalog 0.4.1. In Operate `retryable` is advice to the agent model ("calling again in this run may work");
text and `owner_action` address the person. Run: python3 -m pytest contracts/tests -q
"""
import json
import re
from pathlib import Path

C = Path(__file__).resolve().parent.parent
CAT = json.loads((C / "tool-api-error-catalog.json").read_text(encoding="utf-8"))
README = (C / "README.md").read_text(encoding="utf-8")
E = {e["id"]: e for e in CAT["entries"]}
# a promise of an immediate retry, which only a retryable entry may make
TRY_AGAIN = re.compile(r"try again|retry", re.I)
TRY_AGAIN_AR = "مرة أخرى"  # shared stem of "يرجى المحاولة مرة أخرى" and "حاول مرة أخرى"


def test_the_catalog_version_is_listed():
    assert CAT["version"] == "0.8.1"  # 0.4.1 set the two entries below; 0.5.0 adds one report entry (ADR-0154), 0.6.0 two, 0.7.0 four, 0.8.0 one (ADR-0168), 0.8.1 the class of two state entries (ADR-0153)
    assert "| - | Tool API domain error catalog | [tool-api-error-catalog.json](tool-api-error-catalog.json), " \
           "[schema](tool-api-error-catalog.schema.json) | 0.8.1 |" in README


def test_draft_failed_is_a_hidden_cause_fault_not_retried_in_the_run():
    e = E["report_draft_failed"]
    assert (e["class"], e["retryable"], e["owner_action"]) == ("engine_error", False, "contact_support")
    # the text no longer says "try again" next to retryable false; it gives the person a next step instead
    assert not TRY_AGAIN.search(e["messages"]["en"]) and TRY_AGAIN_AR not in e["messages"]["ar"]
    assert "different words" in e["messages"]["en"] and "contact support" in e["messages"]["en"]


def test_unverified_figure_is_not_the_owners_input_to_fix():
    e = E["report_unverified_figure"]
    # the figure came from model-written text: the owner has nothing to fix, and the model gets no re-call
    assert (e["class"], e["retryable"], e["owner_action"]) == ("invalid_arguments", False, "contact_support")
    assert not TRY_AGAIN.search(e["messages"]["en"]) and TRY_AGAIN_AR not in e["messages"]["ar"]
    # the owner action is support, so the text names it as the next step (line-by-line item 2)
    assert "contact support" in e["messages"]["en"] and "تواصل مع الدعم" in e["messages"]["ar"]


def test_a_request_a_report_cannot_hold_names_the_part_and_the_way_out():
    e = E["report_option_not_supported"]
    assert (e["class"], e["retryable"], e["owner_action"]) == ("invalid_arguments", False, "fix_input")
    assert "without that part" in e["messages"]["en"] and "من دون هذا الجزء" in e["messages"]["ar"]


def test_the_refusals_of_a_run_name_the_way_out_and_no_report():
    period, part = E["report_period_not_valid"], E["report_not_for_role"]
    assert (period["class"], period["owner_action"]) == ("invalid_arguments", "fix_input")
    assert (part["class"], part["owner_action"]) == ("permission_denied", "ask_owner")
    for lang in ("en", "ar"):
        assert "2026-11" in period["messages"][lang] and "2026-11-30" in period["messages"][lang]
    # it speaks of the person's own role only: nothing says that a figure, a field or a report is kept from it
    assert "your role" in part["messages"]["en"] and "ask the owner" in part["messages"]["en"]
    assert "this report" not in part["messages"]["en"] and "هذا التقرير" not in part["messages"]["ar"]


def test_text_and_flags_agree():
    for cid in ("report_draft_failed", "report_unverified_figure", "report_option_not_supported",
                "report_period_not_valid", "report_not_for_role", "report_branch_not_valid"):
        e = E[cid]
        assert e["retryable"] == (e["owner_action"] in ("retry_later", "retry_after_refresh")), cid
        assert e["params"] == {}, cid  # no slot: no engine, tenant or model text reaches the message
