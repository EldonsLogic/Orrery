"""End to end: every component request that analyse() emits goes through the component request pipeline (DSC-020, Q-403).

The pipeline's `KINDS` must cover every kind analyse() can emit. BPL-071 (#505) adds integration, platform, vat, payroll
and wps, and this branch carries #505: every kind must be known (no xfail, no skip). Each kind's disposition is pinned: vat, payroll and wps
are refused as forbidden scope (rigid zone), integration and platform are refused as unclassified (human-built). It
must not be deleted: it is the check that the two services agree (#464 partner review round 4, finding 4).
"""
import copy
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from gap_analysis import analyse

import component_request.policy  # noqa: F401  (puts the operate and events paths on sys.path)
from agui.ports import Principal
from component_request import pipeline
from component_request import codes
from component_request.pipeline import ComponentRequests

ROOT = Path(__file__).resolve().parents[4]
BP = json.loads((ROOT / "contracts" / "examples" / "blueprint-trading-minimal.json").read_text(encoding="utf-8"))


class _Drafter:
    def draft(self, brief):  # intake never drafts; drafting is a later, human-started step
        raise AssertionError("intake must not call the drafter")


class _Library:
    def list_components(self): return []
    def versions(self, cid): return []
    def get(self, cid, v): return None


def _blueprint():
    b = copy.deepcopy(BP)
    b["meta"]["engineTarget"] = {"adapter": "change_engine", "versionSet": "set-example"}
    b["integrations"] = [{"connector": "bank_feed"}]
    b.setdefault("compliance", {}).update({
        "country": "SA", "vat": {"registered": True},
        "payroll": {"socialInsurance": "gosi", "wpsEnabled": True}})
    b["roles"] = b.get("roles") or [{"id": "clerk"}]
    b["approvals"] = b.get("approvals") or [{"id": "a1"}]
    return b


def _requests():
    return analyse(_blueprint(), [])["component_requests"]


def test_analyse_emits_every_new_kind():
    kinds = {r["kind"] for r in _requests()}
    assert {"integration", "vat", "payroll", "wps", "platform"} <= kinds


EXPECTED = {"vat": ("refused", codes.FORBIDDEN_SCOPE), "payroll": ("refused", codes.FORBIDDEN_SCOPE),
            "wps": ("refused", codes.FORBIDDEN_SCOPE), "integration": ("refused", codes.UNCLASSIFIED),
            "platform": ("refused", codes.UNCLASSIFIED)}


@pytest.mark.parametrize("kind", ["entity", "integration", "vat", "payroll", "wps", "platform"])
def test_each_emitted_kind_is_accepted_by_the_pipeline(kind):
    reqs = [r for r in _requests() if r["kind"] == kind]
    assert reqs, f"analyse() emitted no {kind} request"
    assert kind in pipeline.KINDS, f"the pipeline does not accept '{kind}'"
    system = ComponentRequests(_Drafter(), _Library(), owner_github="example-owner", min_tenants=1,
                               integrity_key=b"test-integrity-key-of-32-bytes-or-more", host_now=lambda: "2026-11-20T12:30:00Z")
    for n, g in enumerate(reqs):
        out = system.intake(g, Principal("tenant-aaa1", "discovery-agent", (), f"sess-{n}"), "2026-11-20T10:00:00Z")
        if kind in EXPECTED:
            outcome, code = EXPECTED[kind]
            assert out["outcome"] == outcome and out["request"]["refusal"]["code"] == code, (g["requirement_id"], out)
        else:
            assert out["outcome"] in ("created", "refused", "needs_classification"), (g["requirement_id"], out)
        assert system.invalid() == []


def test_a_quote_over_the_emitted_gap_report_never_claims_production_eligibility():
    """#464 Medium 1 (founder decision, recommended option applied): the quote consumes the production block of the real
    gap report. The report has uncovered statutory rows, so the quote blocks production and is not production eligible,
    even on a production gap report."""
    from quote import default_price_book, generate_quote
    bp = _blueprint()
    gap = analyse(bp, [])
    assert gap["summary"]["blocks_production"] is True
    for env in ("sandbox", "production"):
        q = generate_quote(bp, {**gap, "environment": env}, default_price_book(), now=datetime(2026, 11, 20, tzinfo=timezone.utc))
        assert q["blocks_production"] is True and q["production_eligible"] is False, env
        assert "quote.warning.blocks_production" in {w["key"] for w in q["warnings"]}
