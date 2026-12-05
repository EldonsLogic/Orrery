"""BPL-071: the owner's gaps section accepts the statutory kinds `vat`, `payroll`, `wps` and the `not_analysed` status
(Q-340), names them, and shows `blocksProduction`. A gap summary or a quote that hides a blocked item is refused (OA-012).

Owner approval moves a draft to `owner_approved`, not to production (contracts/build-states.md): a blocked item does not
stop the owner from approving the draft, it is shown and a production-eligible claim over it is refused."""
import copy
from datetime import datetime, timezone

import pytest

from owner_approval import OwnerApprovalError, labels
from owner_approval.sections import check_quote, gaps_section
from quote import default_price_book, generate_quote

from support import BP, NOW, T, Claims, approve, build

STATUTORY = ("vat", "payroll", "wps")
STATUSES = ("covered", "partial", "uncovered", "not_analysed")


def statutory_gap(bp, reqs, blocks=None):
    requests = [{"request_key": f"k-{r['kind']}", "requirement_id": r["id"], "kind": r["kind"], "ref": r["ref"], "kind_hint": "rigid"}
                for r in reqs if r["status"] == "uncovered"]
    c = {k: sum(1 for r in reqs if r["status"] == k) for k in STATUSES}
    s = {"total": len(reqs), **c, "malformed_blueprint_items": 0, "library_entries_rejected": 0,
         "blocks_production": (c["uncovered"] + c["not_analysed"] > 0) if blocks is None else blocks}
    return {"schema": "1", "environment": "sandbox", "blueprint": {"id": BP, "revision": bp["meta"]["revision"]},
            "summary": s, "requirements": reqs, "component_requests": requests}


def r(kind, ref, status):
    m = {"component": f"ksa.{kind}", "version": "1.0.0"} if status == "covered" else None
    return {"id": f"{kind}:{ref}", "kind": kind, "ref": ref, "status": status, "match": m}


def mixed():
    return [r("vat", "vat.sa", "uncovered"), r("payroll", "payroll.unmapped", "not_analysed"), r("wps", "wps.sa", "covered")]


def world_with(reqs, blocks=None):
    svc, w, ident = build()
    w.gap = statutory_gap(w.bp, reqs, blocks)
    w.quote = generate_quote(w.bp, w.gap, default_price_book(), now=datetime.fromtimestamp(w.t, timezone.utc))
    return svc, w


def test_owner_screen_lists_statutory_kinds_and_not_analysed_and_the_owner_may_approve_the_draft():
    svc, w = world_with(mixed())
    v = svc.review(Claims(), tenant_id=T, blueprint_id=BP)
    gaps = next(s for s in v["sections"] if s["id"] == "gaps")
    assert gaps["counts"] == {"covered": 1, "partial": 0, "uncovered": 1, "not_analysed": 1}
    assert {(x["kindKey"], x["statusKey"]) for x in gaps["items"]} == {
        ("oa.gap.kind.vat", "oa.gap.status.uncovered"), ("oa.gap.kind.payroll", "oa.gap.status.not_analysed")}
    assert gaps["blocksProduction"] is True and gaps["blocksProductionKey"] == "oa.gaps.blocks_production"
    assert v["canDecide"] is True                      # approval of a draft is not production
    approve(svc)


@pytest.mark.parametrize("kind", STATUTORY)
def test_each_statutory_kind_has_its_own_label_in_both_languages(kind):
    g = gaps_section(statutory_gap({"meta": {"revision": 1}}, [r(kind, f"{kind}.sa", "uncovered")]))
    assert g["items"][0]["kindKey"] == f"oa.gap.kind.{kind}"
    assert f"oa.gap.kind.{kind}" in labels("en") and f"oa.gap.kind.{kind}" in labels("ar")


def test_new_keys_exist_in_both_languages():
    for k in ("oa.gap.status.not_analysed", "oa.gaps.blocks_production"):
        assert labels("en")[k] and labels("ar")[k]


def test_nothing_blocked_is_shown_as_not_blocking():
    g = gaps_section(statutory_gap({"meta": {"revision": 1}}, [r("vat", "vat.sa", "covered")]))
    assert g["blocksProduction"] is False and g["blocksProductionKey"] is None


@pytest.mark.parametrize("claimed", [False, True, "no"])
def test_a_gap_summary_whose_block_flag_does_not_match_its_items_is_refused(claimed):
    reqs = mixed() if claimed is not True else [r("vat", "vat.sa", "covered")]
    with pytest.raises(OwnerApprovalError) as e:
        gaps_section(statutory_gap({"meta": {"revision": 1}}, reqs, blocks=claimed))
    assert e.value.code == "OA-012"


def test_a_quote_that_claims_production_eligibility_over_a_blocked_item_is_refused():
    svc, w = world_with(mixed())
    q = copy.deepcopy(w.quote)
    q["production_eligible"] = True
    from test_owner_approval import _redigest
    q = _redigest(q)
    with pytest.raises(OwnerApprovalError) as e:
        check_quote(q, w.bp, w.gap, BP, datetime.fromtimestamp(NOW, timezone.utc))
    assert e.value.code == "OA-012"
    w.quote = q
    v = svc.review(Claims(), tenant_id=T, blueprint_id=BP)
    assert v["canDecide"] is False and "quote" in [b["key"] for b in v["blockers"]]


# ----- review round 1 (PR #505) -----
@pytest.mark.parametrize("kind", ("VAT", "zakat", "Integration", "PLATFORM", "", None))
def test_an_unknown_gap_kind_is_refused_not_relabelled(kind):
    bad = {"id": f"{kind}:x", "kind": kind, "ref": "x", "status": "uncovered", "match": None}
    with pytest.raises(OwnerApprovalError) as e:
        gaps_section(statutory_gap({"meta": {"revision": 1}}, [bad]))
    assert e.value.code == "OA-012"


def test_an_unknown_gap_kind_on_a_covered_row_is_refused_too():
    bad = r("vat", "vat.sa", "covered")
    bad["kind"] = "zakat"
    with pytest.raises(OwnerApprovalError) as e:
        gaps_section(statutory_gap({"meta": {"revision": 1}}, [bad]))
    assert e.value.code == "OA-012"


def _verify(svc, w):
    from support import cdigest
    return svc.verify(T, BP, cdigest(w.bp), w.quote["digest"], "owner-1")


def test_the_port_reports_blocks_production_for_the_go_live_gate():
    svc, w = world_with(mixed())
    assert _verify(svc, w)["blocksProduction"] is True


def test_the_port_reports_not_blocking_when_every_item_is_covered():
    svc, w = world_with([r("vat", "vat.sa", "covered"), r("wps", "wps.sa", "covered")])
    assert _verify(svc, w)["blocksProduction"] is False


def test_the_port_fails_closed_when_the_gap_report_cannot_be_read():
    svc, w = world_with([r("vat", "vat.sa", "covered")])
    w.gap = {"schema": "1", "requirements": "broken"}
    assert _verify(svc, w)["blocksProduction"] is True


@pytest.mark.parametrize("kind", ("integration", "platform"))
def test_integration_and_platform_kinds_are_accepted_and_labelled_in_both_languages(kind):
    """DSC-020 emits these kinds (Eldon, 2026-12-04)."""
    g = gaps_section(statutory_gap({"meta": {"revision": 1}}, [r(kind, f"{kind}.x", "uncovered")]))
    assert g["items"][0]["kindKey"] == f"oa.gap.kind.{kind}"
    assert f"oa.gap.kind.{kind}" in labels("en") and f"oa.gap.kind.{kind}" in labels("ar")


# ----- BPL-074: the port names the uncovered items for the go-live refusal (BS-018) -----------------------------------
def test_the_port_names_the_uncovered_and_not_analysed_items_in_order():
    svc, w = world_with(mixed())
    v = _verify(svc, w)
    assert v["blocksProduction"] is True and v["uncoveredItems"] == ["vat:vat.sa", "payroll:payroll.unmapped"]


def test_the_port_names_no_item_when_every_item_is_covered_or_partial():
    partial = {**r("wps", "wps.sa", "partial"), "match": {"component": "ksa.wps", "version": "1.0.0"}}
    svc, w = world_with([r("vat", "vat.sa", "covered"), partial])
    v = _verify(svc, w)
    assert v["blocksProduction"] is False and v["uncoveredItems"] == []


def test_the_port_names_no_item_when_the_gap_report_cannot_be_read():
    svc, w = world_with([r("vat", "vat.sa", "uncovered")])
    w.gap = {"schema": "1", "requirements": "broken"}
    v = _verify(svc, w)
    assert v["blocksProduction"] is True and v["uncoveredItems"] == []      # the machine refuses with BS-006
