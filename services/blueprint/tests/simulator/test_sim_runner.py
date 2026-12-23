"""Runner: fail closed on every kind of port failure; parked calls; nothing compared after an abort."""
import pytest

import sim_helpers as h


@pytest.mark.parametrize("mode", ["raise", "error", "malformed"])
def test_port_failure_aborts_and_stops(mode):
    port = h.port(fail_on={"tool": "sales_invoice.create", "nth": 1, "mode": mode})
    report, _ = h.run(p=port)
    assert report["status"] == "aborted"
    outcomes = [s["outcome"] for s in report["steps"]]
    first_err = next(i for i, s in enumerate(report["steps"]) if s["tool"] == "sales_invoice.create")
    assert all(o == "not_run" for o in outcomes[first_err + 1:])
    assert outcomes[first_err] == ("in_doubt" if mode == "raise" else "error")
    if mode == "error":
        assert report["steps"][first_err]["errorCode"] == "engine_error"
    assert all(r["status"] == "not_compared" and r["reason"] == "run_aborted" for r in report["comparison"])
    assert "SIM-120" in h.codes(report)
    assert not any(c["tool"] == "sales_invoice.submit" for c in port.calls)


@pytest.mark.parametrize("mode", ["raise", "malformed"])
def test_totals_failure_aborts(mode):
    report, _ = h.run(p=h.port(fail_totals=mode))
    assert report["status"] == "aborted"
    assert all(r["status"] == "not_compared" for r in report["comparison"])
    assert next(a for a in report["anomalies"] if a["code"] == "SIM-120")["params"]["reason"].startswith("totals_")


def test_port_role_refusal_fails_closed():
    """The gateway is the guarantee: if it refuses a role the planner allowed, the run stops."""
    ts = h.tool_set()
    port = h.port(ts=h.tool_set())
    for t in port.tools.values():
        if t["name"] == "purchase_receipt.create":
            t["requires"] = {"roles": ["owner"]}
    report, _ = h.run(ts=ts, p=port)
    assert report["status"] == "aborted"
    assert report["steps"][0]["errorCode"] == "permission_denied"


def test_parked_by_approval_rule_is_not_an_error():
    class ParkingPort:
        def __init__(self, inner):
            self.inner = inner

        def execute(self, call):
            if call.tool == "sales_invoice.create":
                return {"status": "pending_approval", "approval": {"status": "pending"}}
            return self.inner.execute(call)

        def report_totals(self, *a):
            return self.inner.report_totals(*a)

    report, _ = h.run(p=ParkingPort(h.port()))
    assert report["status"] == "completed"
    si = [s for s in report["steps"] if s["kind"] == "sales_invoice"]
    assert [s["outcome"] for s in si if s["stage"] == "create"] == ["parked", "parked"]
    assert "SIM-118" in h.codes(report)
    assert h.metric(report, "sales_net")["status"] == "mismatch"  # the month's sales did not reach the tenant


def test_planner_never_marks_r3_execute_even_if_tool_set_says_r2_for_create():
    """Defence in depth: a step whose recorded risk is above R2 is never sent, even if marked execute."""
    from simulator.plan import plan_replay
    from simulator.runner import run_plan
    from simulator.anomalies import check_records
    from simulator.model import normalise
    import datetime as dt

    recs, _ = check_records(normalise(h.month_rows(), connector_id="intake").records,
                            period_start=dt.date(2026, 3, 1), period_end=dt.date(2026, 3, 31))
    plan = plan_replay(recs, tenant_id=h.TENANT, period=h.PERIOD, tool_set=h.tool_set(), mapping=h.MAPPING,
                       caller=h.CALLER)
    tampered = next(s for s in plan.steps if s.action == "needs_approval")
    tampered.action = "execute"
    port = h.port()
    result = run_plan(plan, port)
    assert result.status == "aborted"
    assert all(c["risk_class"] in ("R0", "R1", "R2") for c in port.calls)


def test_post_approved_posts_one_held_draft_and_refuses_everything_else():
    """A person released a posting the plan keeps for a person: exactly that draft posts, once."""
    port = h.port()
    report, _ = h.run(p=port)
    held = {s["sourceId"] for s in report["steps"] if s["outcome"] == "held"}
    drafts = [s["recordId"] for s in report["steps"] if s["stage"] == "create" and s["sourceId"] in held]
    before = list(port.post_order)
    assert len(drafts) > 1 and all(port.docs[d]["status"] == "draft" for d in drafts)
    assert port.post_approved(drafts[0]) == {"status": "ok", "result": {"id": drafts[0], "state": "posted"}}
    assert port.post_order == before + [drafts[0]] and [port.docs[d]["status"] for d in drafts[1:]] == ["draft"] * (len(drafts) - 1)
    for bad, code in ((drafts[0], "conflict"), ("SIM-NOPE-00001", "not_found"), (None, "not_found"), ([drafts[1]], "not_found")):
        assert port.post_approved(bad)["error"]["code"] == code
    assert port.post_order == before + [drafts[0]]


def test_the_stand_in_rounds_vat_once_per_document_and_tax_code():
    """The product's rule (ADR-0125, ERP-014 tests), worked out by hand. Net 751.50 + 199.90 = 951.40, x 15% = 142.71;
    line by line it is 112.725 -> 112.73 and 29.985 -> 29.99, together 142.72. A second code on the document is rounded
    by itself."""
    port = h.port(rounds_each_line=False)
    made = port._create("sales_invoice", port.mapping["sales_invoice"], {
        "posting_date": "2026-03-05", "customer": "C-1", "lines": [
            {"item": "A", "quantity": "3", "rate": {"currency": "SAR", "value": "250.50"}, "tax_code": "VAT15"},
            {"item": "B", "quantity": "1", "rate": {"currency": "SAR", "value": "10.00"}, "tax_code": "ZERO"},
            {"item": "C", "quantity": "2", "rate": {"currency": "SAR", "value": "99.95"}, "tax_code": "VAT15"}]})
    lines = port.docs[made["result"]["id"]]["lines"]
    assert [ln["tax_minor"] for ln in lines] == [11273, 0, 2998] and sum(ln["tax_minor"] for ln in lines) == 14271
    assert port.report_totals("t", {}, ("2026-03-01", "2026-03-31"))["vat_output"]["SAR"] == "142.71"


def test_a_correct_month_matches_to_the_last_minor_unit_without_any_tolerance():
    """SI-1 and SI-2 of the test month differ by a unit when each line is rounded; on the product's rule nothing differs."""
    report, _ = h.run(ts=h.tool_set(ledger_post="R2"), p=h.port(h.tool_set(ledger_post="R2"), rounds_each_line=False), tolerances={})
    assert {r["status"] for r in report["comparison"]} == {"match"} and report["summary"]["mismatched"] == 0
    faulty, _ = h.run(ts=h.tool_set(ledger_post="R2"), p=h.port(h.tool_set(ledger_post="R2")), tolerances={})
    assert h.metric(faulty, "vat_output")["status"] == "mismatch" and faulty["verdict"] == "blocked"
