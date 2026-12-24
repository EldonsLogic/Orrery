"""WEB-062: the parts a kind of business needs and the plan does not hold go through the same report, quote and requests."""
import copy
import json
from datetime import datetime, timezone
from pathlib import Path

from gap_analysis import analyse
from owner_approval.sections import gaps_section
from quote import default_price_book, generate_quote

import component_request.policy  # noqa: F401  (puts the operate and events paths on sys.path)
from agui.ports import Principal
from component_request import codes
from component_request.pipeline import ComponentRequests

ROOT = Path(__file__).resolve().parents[4]
BP = json.loads((ROOT / "contracts" / "examples" / "blueprint-trading-minimal.json").read_text(encoding="utf-8"))
NEEDS = [{"ref": "sales.till", "labels": {"en": "Till", "ar": "نقطة البيع"}}]
NOW = datetime(2026, 12, 24, tzinfo=timezone.utc)


def manifest(cid):
    m = json.loads((ROOT / "services/blueprint/fixtures/registry/core.customer.json").read_text(encoding="utf-8"))
    return {**copy.deepcopy(m), "id": cid}


def test_a_need_no_component_covers_is_uncovered_and_requested():
    report = analyse(BP, [], needs=NEEDS)
    row = next(r for r in report["requirements"] if r["ref"] == "sales.till")
    assert (row["kind"], row["status"], row["subject_labels"]) == ("component", "uncovered", NEEDS[0]["labels"])
    assert row["evidence"] == [{"kind": "blueprint", "id": "/company/industry"}]
    request = next(q for q in report["component_requests"] if q["ref"] == "sales.till")
    system = ComponentRequests(None, _Empty(), owner_github="example-owner", integrity_key=b"test-integrity-key-of-32-bytes!!")
    out = system.intake(request, Principal("tenant-aaa1", "discovery-agent", (), "sess-1"), "2026-12-24T10:00:00Z")
    assert out["request"]["refusal"]["code"] == codes.UNCLASSIFIED and out["request"]["flags"] == []  # an engineer builds it


def test_a_need_that_the_library_covers_is_not_requested():
    report = analyse(BP, [manifest("sales.till")], needs=NEEDS)
    assert next(r for r in report["requirements"] if r["ref"] == "sales.till")["status"] == "covered"
    assert "sales.till" not in {q["ref"] for q in report["component_requests"]}


def test_a_plan_that_already_binds_the_component_has_it_once():
    bp = copy.deepcopy(BP)
    bp["components"].append({"id": "sales.till", "versionRange": "^0.1.0"})
    assert [r["ref"] for r in analyse(bp, [], needs=NEEDS)["requirements"]].count("sales.till") == 1


def test_a_need_is_listed_in_the_quote_without_a_price():
    plain, more = (generate_quote(BP, analyse(BP, [], needs=n), default_price_book(), now=NOW) for n in ((), NEEDS))
    assert more["lines"] == plain["lines"] and more["totals"] == plain["totals"]
    assert [u["params"]["ref"] for u in more["unpriced"] if u not in plain["unpriced"]] == ["sales.till"]


def test_a_business_without_a_list_leaves_one_row_for_a_person_and_no_request():
    plan, unknown = {"meta": BP["meta"], "company": BP["company"]}, [{"ref": "business.needs", "listed": False}]
    assert gaps_section(analyse(plan, []))["noneKey"] == "oa.gaps.none"  # "Everything in your plan is covered."
    report = analyse(plan, [], needs=unknown)
    [row] = report["requirements"]
    assert (row["kind"], row["ref"], row["status"], row["reasons"][0]["code"]) == ("component", "business.needs", "not_analysed", "needs_not_listed")
    assert row["evidence"] == [{"kind": "blueprint", "id": "/company/industry"}] and report["component_requests"] == []
    part = gaps_section(report)
    assert part["noneKey"] is None and part["blocksProduction"] is True and [g["kindKey"] for g in part["items"]] == ["oa.gap.kind.business"]
    quote = generate_quote(BP, analyse(BP, [], needs=unknown), default_price_book(), now=NOW)
    assert "business.needs" in [u["params"]["ref"] for u in quote["unpriced"]] and quote["complete"] is False


def test_without_needs_the_report_is_the_one_from_before():
    assert analyse(BP, [], needs=()) == analyse(BP, [])


class _Empty:
    def list_components(self): return []
    def versions(self, cid): return []
    def get(self, cid, v): return None
