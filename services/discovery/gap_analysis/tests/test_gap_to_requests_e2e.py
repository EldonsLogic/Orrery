"""End to end: every component request that analyse() emits goes through the component request pipeline (DSC-020, Q-403).

The pipeline's `KINDS` must cover every kind analyse() can emit. BPL-071 (#505) adds integration, platform, vat, payroll
and wps. Until #505 is merged those kinds are reported as expected failures (xfail, never a silent skip); once the
pipeline knows any of them, a kind it still does not know fails. Each kind's disposition is pinned: vat, payroll and wps
are refused as forbidden scope (rigid zone), integration and platform are refused as unclassified (human-built). It
must not be deleted: it is the check that the two services agree (#464 partner review round 4, finding 4).
"""
import copy
import json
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


NEW_KINDS = {"integration", "platform", "vat", "payroll", "wps"}  # added to the pipeline by BPL-071 (#505)
# once any of them is in pipeline.KINDS, #505 is on this head and every kind must be known
INTEGRATED = bool(NEW_KINDS & set(pipeline.KINDS))
EXPECTED = {"vat": ("refused", codes.FORBIDDEN_SCOPE), "payroll": ("refused", codes.FORBIDDEN_SCOPE),
            "wps": ("refused", codes.FORBIDDEN_SCOPE), "integration": ("refused", codes.UNCLASSIFIED),
            "platform": ("refused", codes.UNCLASSIFIED)}


@pytest.mark.parametrize("kind", ["entity", "integration", "vat", "payroll", "wps", "platform"])
def test_each_emitted_kind_is_accepted_by_the_pipeline(kind):
    reqs = [r for r in _requests() if r["kind"] == kind]
    assert reqs, f"analyse() emitted no {kind} request"
    if kind not in pipeline.KINDS:
        assert kind in NEW_KINDS and not INTEGRATED, f"the pipeline does not accept '{kind}'"
        pytest.xfail(f"the pipeline does not accept '{kind}' yet; BPL-071 (#505) adds it, merge #505 before this PR")
    system = ComponentRequests(_Drafter(), _Library(), owner_github="example-owner", min_tenants=1,
                               integrity_key=b"test-integrity-key", host_now=lambda: "2026-11-20T12:30:00Z")
    for n, g in enumerate(reqs):
        out = system.intake(g, Principal("tenant-aaa1", "discovery-agent", (), f"sess-{n}"), "2026-11-20T10:00:00Z")
        if kind in EXPECTED:
            outcome, code = EXPECTED[kind]
            assert out["outcome"] == outcome and out["request"]["refusal"]["code"] == code, (g["requirement_id"], out)
        else:
            assert out["outcome"] in ("created", "refused", "needs_classification"), (g["requirement_id"], out)
        assert system.invalid() == []
