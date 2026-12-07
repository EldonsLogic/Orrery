"""BPL-071: the quote accepts the statutory kinds `vat`, `payroll`, `wps` and the `not_analysed` status (Q-340), and an
uncovered or unanalysed item keeps the quote from being production eligible (`blocks_production`).

Shapes follow the gap analysis of DSC-020 (PR #464): requirement id `<kind>:<kind>.<cc>`, an unmappable area is
`<kind>.unmapped` with status `not_analysed` and no component request, and requests for these kinds are `rigid`."""
from datetime import datetime, timezone

import pytest

from quote import QuoteError, default_price_book, generate_quote

NOW = datetime(2026, 11, 20, 9, 30, tzinfo=timezone.utc)


def blueprint():
    return {"meta": {"id": "t-1", "revision": 3}, "company": {"country": "SA"}}


def req(kind, ref, status, comp=None):
    return {"id": f"{kind}:{ref}", "kind": kind, "ref": ref, "status": status,
            "match": {"component": comp, "version": "1.0.0"} if comp else None}


STATUTORY = ("vat", "payroll", "wps", "compliance")
STATUSES = ("covered", "partial", "uncovered", "not_analysed")


def gap(reqs, env="sandbox", blocks=None, hints=None):
    reqs = list(reqs)
    requests = [{"request_key": f"key-{r['id']}", "requirement_id": r["id"], "kind": r["kind"], "ref": r["ref"],
                 "kind_hint": (hints or {}).get(r["id"], "rigid")}
                for r in reqs if r["status"] == "uncovered" and r["kind"] != "component"]
    c = {k: sum(1 for r in reqs if r["status"] == k) for k in STATUSES}
    summary = {"total": len(reqs), **c, "malformed_blueprint_items": 0, "library_entries_rejected": 0}
    summary["blocks_production"] = (c["uncovered"] + c["not_analysed"] > 0) if blocks is None else blocks
    return {"schema": "1", "environment": env, "blueprint": {"id": "t-1", "revision": 3}, "summary": summary,
            "requirements": reqs, "component_requests": requests}


def eligible(kind, ref, comp):
    r = req(kind, ref, "covered", comp)
    r["match"]["production_eligible"] = True
    return r


def run(g):
    return generate_quote(blueprint(), g, default_price_book(), now=NOW)


@pytest.mark.parametrize("kind", STATUTORY)
def test_uncovered_statutory_kind_is_a_rigid_build_line(kind):
    r = run(gap([req(kind, f"{kind}.sa", "uncovered")]))
    one = {x["id"]: x for x in r["lines"]["one_off"]}
    assert one[f"build:key-{kind}:{kind}.sa"]["kind"] == "build_rigid"
    assert r["production_eligible"] is False and r["blocks_production"] is True


@pytest.mark.parametrize("kind", STATUTORY)
def test_not_analysed_statutory_area_is_accepted_unpriced_and_incomplete(kind):
    r = run(gap([req(kind, f"{kind}.unmapped", "not_analysed")]))
    assert [u["requirement"] for u in r["unpriced"]] == [f"{kind}:{kind}.unmapped"]
    assert r["complete"] is False and r["blocks_production"] is True and r["production_eligible"] is False


@pytest.mark.parametrize("kind", STATUTORY)
def test_covered_statutory_kind_is_a_module_line(kind):
    r = run(gap([eligible(kind, f"{kind}.sa", f"ksa.{kind}")], env="production"))
    assert f"module:ksa.{kind}" in {x["id"] for x in r["lines"]["recurring"]}
    assert r["production_eligible"] is True and r["blocks_production"] is False


@pytest.mark.parametrize("status", ["uncovered", "not_analysed"])
def test_a_blocked_item_keeps_a_production_run_from_being_production_eligible(status):
    """Before BPL-071 only covered matches counted: an uncovered item left the quote production eligible."""
    ref = "vat.sa" if status == "uncovered" else "vat.unmapped"
    r = run(gap([eligible("entity", "customer", "sales.core"), req("vat", ref, status)], env="production"))
    assert r["production_eligible"] is False and r["blocks_production"] is True
    keys = [w["key"] for w in r["warnings"]]
    assert "quote.warning.not_production_eligible" in keys and "quote.warning.blocks_production" in keys


@pytest.mark.parametrize("claimed", [False, None])
def test_a_summary_that_hides_a_blocked_item_is_refused(claimed):
    g = gap([eligible("entity", "customer", "sales.core"), req("wps", "wps.sa", "uncovered")], env="production", blocks=False)
    if claimed is None:
        g["summary"]["blocks_production"] = "no"
    with pytest.raises(QuoteError) as e:
        run(g)
    assert e.value.code == ("QTE-GAP-003" if claimed is False else "QTE-GAP-001")


def test_a_summary_that_claims_a_block_that_is_not_there_is_refused():
    g = gap([eligible("entity", "customer", "sales.core")], env="production", blocks=True)
    with pytest.raises(QuoteError) as e:
        run(g)
    assert e.value.code == "QTE-GAP-003"


def test_not_analysed_counts_must_match_the_summary():
    g = gap([req("payroll", "payroll.unmapped", "not_analysed")])
    g["summary"]["not_analysed"] = 0
    with pytest.raises(QuoteError) as e:
        run(g)
    assert e.value.code == "QTE-GAP-003"


@pytest.mark.parametrize("kind", STATUTORY)
def test_a_statutory_request_marked_configurable_is_refused(kind):
    """A tax or payroll build is rigid-zone (RULES 21, 30): a cheaper configurable build price is never applied."""
    rid = f"{kind}:{kind}.sa"
    with pytest.raises(QuoteError) as e:
        run(gap([req(kind, f"{kind}.sa", "uncovered")], hints={rid: "configurable"}))
    assert e.value.code == "QTE-GAP-001"


def test_a_component_request_for_a_not_analysed_area_is_refused():
    g = gap([req("vat", "vat.unmapped", "not_analysed")])
    g["component_requests"].append({"request_key": "key-x", "requirement_id": "vat:vat.unmapped", "kind": "vat",
                                    "ref": "vat.unmapped", "kind_hint": "rigid"})
    with pytest.raises(QuoteError) as e:
        run(g)
    assert e.value.code == "QTE-GAP-003"


def test_a_gap_report_without_blocks_production_is_still_judged():
    """Older gap reports (schema 1 before DSC-020) carry no flag: the quote derives it and still blocks."""
    g = gap([eligible("entity", "customer", "sales.core"), req("report", "aging", "uncovered")], env="production")
    del g["summary"]["blocks_production"], g["summary"]["not_analysed"]
    r = run(g)
    assert r["blocks_production"] is True and r["production_eligible"] is False


def test_a_request_for_a_missing_named_component_is_accepted_and_stays_unpriced():
    """DSC-020 (PR #464) emits a request for an uncovered named component too (Q-403, Q-423); without accepting it the
    quote refused every Blueprint with a missing component, statutory kinds included. Q-403: no build price is invented."""
    g = gap([req("component", "ksa.payroll_extra", "uncovered"), req("vat", "vat.sa", "uncovered")])
    g["component_requests"].append({"request_key": "key-c", "requirement_id": "component:ksa.payroll_extra",
                                    "kind": "component", "ref": "ksa.payroll_extra", "kind_hint": "configurable"})
    r = run(g)
    assert "build:key-c" not in {x["id"] for x in r["lines"]["one_off"]}
    assert "component:ksa.payroll_extra" in [u["requirement"] for u in r["unpriced"]] and r["complete"] is False
    g["component_requests"].append(dict(g["component_requests"][-1], request_key="key-d"))   # a second request: refused
    with pytest.raises(QuoteError) as e:
        run(g)
    assert e.value.code == "QTE-GAP-003"


# ----- review round 1 (PR #505): an unknown or case-variant kind fails closed, never priced as configurable -----
@pytest.mark.parametrize("kind", ("VAT", "Payroll", "zakat", "e_invoicing", "Integration", "PLATFORM", "", None, 7, ["vat"]))
@pytest.mark.parametrize("hint", ("configurable", "rigid"))
def test_unknown_or_case_variant_kind_is_refused(kind, hint):
    r = {"id": f"{kind}:x.sa", "kind": kind, "ref": "x.sa", "status": "uncovered", "match": None}
    with pytest.raises(QuoteError) as e:
        run(gap([r], hints={r["id"]: hint}))
    assert e.value.code == "QTE-GAP-001"


@pytest.mark.parametrize("status", ("covered", "partial", "not_analysed"))
def test_unknown_kind_is_refused_whatever_the_status(status):
    r = req("zakat", "zakat.sa", status, "comp.zakat" if status in ("covered", "partial") else None)
    with pytest.raises(QuoteError) as e:
        run(gap([r]))
    assert e.value.code == "QTE-GAP-001"


def test_kind_sets_agree_across_quote_owner_approval_and_component_request():
    """The statutory (rigid) kinds and the known kinds are written in three modules; if they drift a statutory kind could
    be priced as configurable or drafted by the model. Read the literals from source (no cross-service import)."""
    import ast
    from pathlib import Path

    from quote import generate

    root = Path(generate.__file__).resolve().parents[3]

    def literal(path, name):
        for node in ast.parse((root / path).read_text(encoding="utf-8")).body:
            if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == name for t in node.targets):
                v = node.value
                if isinstance(v, ast.Call):          # frozenset({...})
                    v = v.args[0]
                if isinstance(v, ast.BinOp):         # {...} | RIGID_KINDS
                    return literal(path, v.right.id) | set(ast.literal_eval(v.left))
                return set(ast.literal_eval(v))
        raise AssertionError(f"{name} not found in {path}")

    cr = "services/blueprint/component_request/pipeline.py"
    oa = "services/discovery/owner_approval/sections.py"
    assert set(generate.RIGID_KINDS) == literal(cr, "RIGID_KINDS") == literal(oa, "RIGID_KINDS")
    assert set(generate.KINDS) == literal(cr, "KINDS") == literal(oa, "GAP_KINDS")


@pytest.mark.parametrize("kind,ref", [("integration", "integration.stripe"), ("platform", "platform.roles")])
def test_integration_and_platform_kinds_are_accepted_and_priced_like_configurable(kind, ref):
    """DSC-020 emits these kinds (Eldon, 2026-12-04); they are not statutory, so a configurable request is accepted."""
    r = run(gap([req(kind, ref, "uncovered")], hints={f"{kind}:{ref}": "configurable"}))
    assert {x["id"]: x for x in r["lines"]["one_off"]}[f"build:key-{kind}:{ref}"]["kind"] == "build_configurable"
    assert r["blocks_production"] is True
    r = run(gap([req(kind, f"{kind}.unmapped", "not_analysed")]))
    assert r["complete"] is False and r["blocks_production"] is True
    r = run(gap([eligible(kind, ref, f"comp.{kind}")], env="production"))
    assert r["production_eligible"] is True


@pytest.mark.parametrize("kind", STATUTORY)
def test_partial_statutory_coverage_blocks_production(kind):
    """PR #505 finding 3 (Eldon: Recommended option, 2026-12-06): a partly covered VAT, payroll or WPS requirement is not
    covered. It fails closed for production, while the gap report's own summary flag keeps DSC-020's definition."""
    r = run(gap([req(kind, f"{kind}.sa", "partial", f"ksa.{kind}")], env="production"))
    assert r["blocks_production"] is True and r["production_eligible"] is False
    assert "quote.warning.blocks_production" in [w["key"] for w in r["warnings"]]


@pytest.mark.parametrize("kind", ("entity", "workflow", "report", "component", "integration", "platform"))
def test_partial_non_statutory_coverage_still_does_not_block(kind):
    r = run(gap([eligible(kind, f"{kind}.x", "c.x") | {"status": "partial"}], env="production"))
    assert r["blocks_production"] is False
