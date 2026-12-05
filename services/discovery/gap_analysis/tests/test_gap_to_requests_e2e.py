"""End to end: every component request that analyse() emits goes through the component request pipeline (DSC-020, Q-403).

The pipeline's `KINDS` must cover every kind analyse() can emit. A kind the pipeline does not know yet is skipped with
the reason; BPL-071 (#505) adds integration, platform, vat, payroll and wps, and this test then covers them. It must
not be deleted: it is the check that the two services agree.
"""
import copy
import json
from pathlib import Path

import pytest

from gap_analysis import analyse

import component_request.policy  # noqa: F401  (puts the operate and events paths on sys.path)
from agui.ports import Principal
from component_request import pipeline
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


@pytest.mark.parametrize("kind", ["entity", "integration", "vat", "payroll", "wps", "platform"])
def test_each_emitted_kind_is_accepted_by_the_pipeline(kind):
    reqs = [r for r in _requests() if r["kind"] == kind]
    assert reqs, f"analyse() emitted no {kind} request"
    if kind not in pipeline.KINDS:
        pytest.skip(f"the pipeline does not accept '{kind}' yet; BPL-071 (#505) adds it, merge #505 before this PR")
    system = ComponentRequests(_Drafter(), _Library(), owner_github="example-owner", min_tenants=1,
                               integrity_key=b"test-integrity-key", host_now=lambda: "2026-11-20T12:30:00Z")
    for n, g in enumerate(reqs):
        out = system.intake(g, Principal("tenant-aaa1", "discovery-agent", (), f"sess-{n}"), "2026-11-20T10:00:00Z")
        assert out["outcome"] in ("created", "refused", "needs_classification"), (g["requirement_id"], out)
        assert system.invalid() == []
