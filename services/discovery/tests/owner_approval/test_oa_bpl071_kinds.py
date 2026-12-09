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

STATUTORY = ("vat", "payroll", "wps", "compliance")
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
    assert v["canDecide"] is False and "requote" in [b["key"] for b in v["blockers"]]   # same check_quote path as an old-rule quote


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


def eligible_world(env="production", eligible=True, reqs=None):
    reqs = reqs or [r("vat", "vat.sa", "covered"), r("wps", "wps.sa", "covered")]
    for x in reqs:
        if x["match"]:
            x["match"]["production_eligible"] = eligible
    svc, w = world_with(reqs)
    w.gap["environment"] = env
    w.quote = generate_quote(w.bp, w.gap, default_price_book(), now=datetime.fromtimestamp(w.t, timezone.utc))
    return svc, w


def test_the_port_reports_not_blocking_when_every_item_is_covered_and_eligible_in_production():
    svc, w = eligible_world()
    assert w.quote["production_eligible"] is True
    assert _verify(svc, w)["blocksProduction"] is False


@pytest.mark.parametrize("env,eligible", (("sandbox", True), ("production", False), ("sandbox", False)))
def test_the_port_blocks_production_when_the_quote_is_not_production_eligible(env, eligible):
    """PR #505 finding 4 (Eldon: Recommended option, 2026-12-06): a covered statutory row over a component that is not
    production eligible (or a gap report made for the sandbox) never reaches live: the port reports blocksProduction and
    the build state machine's go-live refuses (machine.py `_owner_approval`, the single enforcement point)."""
    svc, w = eligible_world(env, eligible)
    assert w.quote["blocks_production"] is False and w.quote["production_eligible"] is False
    assert _verify(svc, w)["blocksProduction"] is True


def test_the_port_blocks_production_when_the_quote_does_not_check_out():
    svc, w = eligible_world()
    w.quote = {**w.quote, "totals": {}}   # digest no longer matches: the quote is unreadable, fail closed
    assert _verify(svc, w)["blocksProduction"] is True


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


def test_the_port_names_no_item_when_every_item_is_covered_or_partial_non_statutory():
    svc, w = eligible_world(reqs=[r("vat", "vat.sa", "covered"), r("entity", "customer", "covered") | {"status": "partial"}])
    v = _verify(svc, w)
    assert v["blocksProduction"] is False and v["uncoveredItems"] == []


def test_the_port_names_no_item_when_the_gap_report_cannot_be_read():
    svc, w = world_with([r("vat", "vat.sa", "uncovered")])
    w.gap = {"schema": "1", "requirements": "broken"}
    v = _verify(svc, w)
    assert v["blocksProduction"] is True and v["uncoveredItems"] == []      # the machine refuses with BS-006


@pytest.mark.parametrize("kind", STATUTORY)
def test_partial_statutory_coverage_blocks_production_on_the_owner_screen(kind):
    """PR #505 finding 3: partial vat, payroll or wps blocks production (fail closed); the summary flag stays as DSC-020 sets it."""
    g = statutory_gap(build()[1].bp, [r(kind, f"{kind}.sa", "partial")])
    assert g["summary"]["blocks_production"] is False
    assert gaps_section(g)["blocksProduction"] is True


def test_partial_non_statutory_coverage_does_not_block_on_the_owner_screen():
    g = statutory_gap(build()[1].bp, [r("entity", "customer", "partial")])
    assert gaps_section(g)["blocksProduction"] is False


@pytest.mark.parametrize("env,eligible", (("sandbox", True), ("production", False)))
def test_a_quote_that_claims_production_eligibility_the_gap_report_does_not_support_is_refused(env, eligible):
    """Review of the PR #505 delta: the quote's own `production_eligible` is re-derived from the gap report (environment
    and every match), never trusted. A flipped flag with a recomputed digest is refused (OA-012) and blocks the owner."""
    from test_owner_approval import _redigest
    svc, w = eligible_world(env, eligible)
    q = copy.deepcopy(w.quote)
    assert q["production_eligible"] is False
    q["production_eligible"] = True
    w.quote = _redigest(q)
    with pytest.raises(OwnerApprovalError) as e:
        check_quote(w.quote, w.bp, w.gap, BP, datetime.fromtimestamp(NOW, timezone.utc))
    assert e.value.code == "OA-012"
    assert _verify(svc, w)["blocksProduction"] is True


def test_a_partial_statutory_row_blocks_production_at_the_port_even_when_everything_else_is_eligible():
    partial = r("vat", "vat.sa", "covered") | {"status": "partial"}
    svc, w = eligible_world(reqs=[partial, r("wps", "wps.sa", "covered")])
    assert w.quote["production_eligible"] is False and w.quote["blocks_production"] is True
    assert _verify(svc, w)["blocksProduction"] is True


def test_a_partial_non_statutory_row_on_an_ineligible_component_cannot_be_claimed_eligible():
    """Review of #505 commit 80743b19 (D3): `production_eligible` treats a partial row like a covered one."""
    from test_owner_approval import _redigest
    partial = r("entity", "customer", "covered") | {"status": "partial"}
    partial["match"] = {"component": "ksa.customer", "version": "1.0.0"}
    svc, w = eligible_world(reqs=[partial, r("wps", "wps.sa", "covered")])
    assert w.quote["production_eligible"] is True
    next(x for x in w.gap["requirements"] if x["kind"] == "entity")["match"]["production_eligible"] = False
    w.quote = generate_quote(w.bp, w.gap, default_price_book(), now=datetime.fromtimestamp(w.t, timezone.utc))
    q = copy.deepcopy(w.quote)
    assert q["production_eligible"] is False
    q["production_eligible"] = True
    w.quote = _redigest(q)
    with pytest.raises(OwnerApprovalError) as e:
        check_quote(w.quote, w.bp, w.gap, BP, datetime.fromtimestamp(NOW, timezone.utc))
    assert e.value.code == "OA-012"
    assert _verify(svc, w)["blocksProduction"] is True


@pytest.mark.parametrize("env,eligible", (("sandbox", True), ("production", False)))
def test_the_owner_is_told_before_approval_when_the_quote_is_not_production_eligible(env, eligible):
    """Review of #505 commit 80743b19 (D1): go-live refuses for these reasons, so the cost section says so first."""
    from owner_approval.sections import cost_section
    _, w = eligible_world(env, eligible)
    assert w.quote["production_eligible"] is False
    sec = cost_section(w.quote, "current")
    assert "oa.cost.not_production_eligible" in sec["notes"]
    assert labels("en")["oa.cost.not_production_eligible"] and labels("ar")["oa.cost.not_production_eligible"]


def test_a_production_eligible_quote_carries_no_such_note():
    from owner_approval.sections import cost_section
    _, w = eligible_world()
    assert "oa.cost.not_production_eligible" not in cost_section(w.quote, "current")["notes"]


def test_the_block_labels_say_partly_covered_in_both_languages():
    assert "partly" in labels("en")["oa.gaps.blocks_production"]
    assert "جزئيً" in labels("ar")["oa.gaps.blocks_production"]


@pytest.mark.parametrize("kind", ("vat", "payroll", "wps"))
def test_the_port_names_a_partial_statutory_item(kind):
    """BPL-074 on top of #505: a partial statutory row blocks production, so go-live names it (BS-018)."""
    svc, w = eligible_world(reqs=[r(kind, f"{kind}.sa", "covered") | {"status": "partial"}])
    v = _verify(svc, w)
    assert v["blocksProduction"] is True and v["uncoveredItems"] == [f"{kind}:{kind}.sa"]


def test_the_port_does_not_name_a_partial_non_statutory_item():
    svc, w = eligible_world(reqs=[r("entity", "customer", "covered") | {"status": "partial"}, r("wps", "wps.sa", "covered")])
    assert _verify(svc, w)["uncoveredItems"] == []


def test_the_port_names_no_item_when_only_the_quote_is_not_production_eligible():
    svc, w = eligible_world("sandbox", True)
    v = _verify(svc, w)
    assert v["blocksProduction"] is True and v["uncoveredItems"] == []      # the machine refuses with BS-006


def old_rule_world():
    """A quote saved before BPL-071 over a partly covered statutory row: partial did not block, so it claims eligible."""
    from test_owner_approval import _redigest
    partial = r("vat", "vat.sa", "covered") | {"status": "partial"}
    svc, w = eligible_world(reqs=[partial, r("wps", "wps.sa", "covered")])
    q = copy.deepcopy(w.quote)
    q["production_eligible"] = True
    w.quote = _redigest(q)
    return svc, w


def test_a_quote_saved_under_the_old_rule_needs_a_new_quote_and_a_new_approval():
    """PR #505 Medium 2 (founder decision, recommended option applied): fail closed, no new data model. The old quote is
    refused with the re-quote reason, the owner cannot approve on it, and a freshly issued quote approves again."""
    svc, w = old_rule_world()
    with pytest.raises(OwnerApprovalError) as e:
        check_quote(w.quote, w.bp, w.gap, BP, datetime.fromtimestamp(NOW, timezone.utc))
    assert e.value.code == "OA-012" and e.value.detail == "requote"
    view = svc.review(Claims(), tenant_id=T, blueprint_id=BP)
    assert view["canDecide"] is False and _verify(svc, w)["blocksProduction"] is True
    with pytest.raises(OwnerApprovalError) as e2:
        approve(svc)
    assert e2.value.code == "OA-012"
    w.quote = generate_quote(w.bp, w.gap, default_price_book(), now=datetime.fromtimestamp(w.t, timezone.utc))
    assert w.quote["production_eligible"] is False and w.quote["blocks_production"] is True
    approve(svc)                                           # a draft approval, never go-live
    assert _verify(svc, w)["blocksProduction"] is True


def test_the_requote_reason_reaches_the_owner_review_and_the_decision_error():
    """PR #505 Medium 2 (fix-check e397a44e): the recovery reason is asserted at the owner-facing boundary, not only on
    the helper. The review lists the `requote` blocker with its own label, and every decision raises OA-012 `requote`."""
    svc, w = old_rule_world()
    view = svc.review(Claims(), tenant_id=T, blueprint_id=BP)
    keys = [b["key"] for b in view["blockers"]]
    assert "requote" in keys and "quote" not in keys
    assert {"key": "requote", "labelKey": "oa.blocker.requote"} in view["blockers"]
    for lang in ("en", "ar"):
        assert labels(lang)["oa.blocker.requote"]
    for decision, reason in (("approve", "agree"), ("reject", "not_for_us"), ("request_changes", "wrong_price")):
        with pytest.raises(OwnerApprovalError) as e:
            approve(svc, decision=decision, reason=reason)
        assert (decision, e.value.code, e.value.detail) == (decision, "OA-012", "requote")


def test_other_quote_faults_keep_the_generic_blocker_and_carry_their_reason():
    """Only `requote` changes the owner's label; other OA-012 faults keep the generic one and still carry their reason."""
    from test_owner_approval import _redigest
    svc, w = eligible_world()
    q = copy.deepcopy(w.quote)
    q["binding"] = True
    w.quote = _redigest(q)
    view = svc.review(Claims(), tenant_id=T, blueprint_id=BP)
    keys = [b["key"] for b in view["blockers"]]
    assert "quote" in keys and "requote" not in keys
    with pytest.raises(OwnerApprovalError) as e:
        approve(svc)
    assert e.value.code == "OA-012" and e.value.detail == "binding"
