"""OPR-016 pilot agent: definition, grant and run gate (SEC-020), and draft building on synthetic Qatar-pilot data."""
import copy
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from agentdefs import AgentRefused, build_drafts, check_grant, check_run, load_definition
from agentdefs.definition import DEFINITIONS
from agentdefs.reminders import load_catalog


TODAY = date(2026, 12, 17)
NOW = datetime(2026, 12, 17, 6, 0, tzinfo=timezone.utc)
TOOL_DEFS = {"sales_invoice.list": {"kind": "read", "risk_class": "R0"},
             "sales_invoice.get": {"kind": "read", "risk_class": "R0"},
             "customer.get": {"kind": "read", "risk_class": "R0"},
             "sales_invoice.update": {"kind": "write", "risk_class": "R1"}}


class Kill:
    def __init__(self, engaged=(), raises=False, value=None):
        self.engaged, self.raises, self.value = set(engaged), raises, value

    def get(self, level, key):
        if self.raises:
            raise TimeoutError("flag store down")
        return self.value if self.value is not None else (level, key) in self.engaged


def refused(code, fn, *a, **kw):
    with pytest.raises(AgentRefused) as e:
        fn(*a, **kw)
    assert e.value.code == code, e.value.code


def raw_defn():
    return json.loads((DEFINITIONS / "receivables_reminder.v1.json").read_text(encoding="utf-8"))


def write(tmp_path, d):
    p = tmp_path / "d.json"
    p.write_text(json.dumps(d), encoding="utf-8")
    return p


# --- definition ---------------------------------------------------------------------------------------------------

def test_definition_tools_are_r0_reads_in_the_generated_tool_api(defn):
    from toolapi import generate_tool_api
    bp = json.loads((Path(__file__).resolve().parents[3] / "blueprint/fixtures/trading-distribution.blueprint.json")
                    .read_text(encoding="utf-8"))
    by_name = {t["name"]: t for t in generate_tool_api(bp).tools}
    assert defn["tools"] and all(by_name[t]["kind"] == "read" and by_name[t]["risk_class"] == "R0" for t in defn["tools"])
    assert defn["mode"] == "draft_only" and defn["model_calls"] == 0
    assert defn["approval"] == {"every_draft": True, "agent_may_send": False, "agent_may_submit": False}


@pytest.mark.parametrize("mutate,code", [
    (lambda d: d["tools"].append("approval.decide"), "def_tool_forbidden"),
    (lambda d: d["tools"].append("sales_invoice.transition_mark_paid"), "def_tool_not_read"),
    (lambda d: d.update(mode="act"), "def_mode"),
    (lambda d: d["approval"].update(agent_may_send=True), "def_approval"),
    (lambda d: d.update(model_calls=1), "def_model_calls"),
    (lambda d: d["caps"]["per_run"].update(drafts=-1), "def_cap"),
    (lambda d: d["caps"]["per_run"].update(drafts=True), "def_cap"),
    (lambda d: d["caps"]["per_run"].update(drafts=999), "def_cap_nesting"),
    (lambda d: d.update(roles=["admin"]), "def_keys"),
    (lambda d: d["kill_switch"].update(unreachable="released"), "def_kill_switch"),
    (lambda d: d["triggers"].update(start_tainted=False), "def_triggers"),
])
def test_definition_refuses_unsafe_changes(tmp_path, mutate, code):
    d = raw_defn()
    mutate(d)
    refused(code, load_definition, write(tmp_path, d))


def test_definition_unreadable_refuses(tmp_path):
    p = tmp_path / "bad.json"
    p.write_text("{", encoding="utf-8")
    refused("def_unreadable", load_definition, p)
    refused("def_unreadable", load_definition, tmp_path / "missing.json")


# --- grant ---------------------------------------------------------------------------------------------------------

def test_valid_grant_passes(defn, grant):
    check_grant(defn, grant, TOOL_DEFS, NOW)


@pytest.mark.parametrize("mutate,code", [
    (lambda g: g["tools"].append("sales_invoice.update"), "grant_tool_outside_definition"),
    (lambda g: g["caps"]["per_day"].update(drafts=41), "grant_cap_above_definition"),
    (lambda g: g.update(tenant_id="*"), "grant_tenant"),
    (lambda g: g.update(tenant_id="t_a,t_b"), "grant_tenant"),
    (lambda g: g.update(roles=["accounts_manager"]), "grant_keys"),
    (lambda g: g.update(owner_id="ag_other"), "grant_owner"),
    (lambda g: g.update(definition="receivables_reminder.v2"), "grant_definition"),
    (lambda g: g.update(expires_at=datetime(2026, 12, 30)), "grant_expiry"),
    (lambda g: g.update(expires_at=NOW + timedelta(days=31)), "grant_expiry_over_max"),
    (lambda g: g.update(version="3"), "grant_version"),
])
def test_grant_refusals(defn, grant, mutate, code):
    mutate(grant)
    refused(code, check_grant, defn, grant, TOOL_DEFS, NOW)


def test_grant_tool_must_still_be_an_r0_read_in_the_tenant_tool_api(defn, grant):
    defs = dict(TOOL_DEFS, **{"customer.get": {"kind": "write", "risk_class": "R1"}})
    refused("grant_tool_not_r0_read", check_grant, defn, grant, defs, NOW)
    refused("grant_tool_not_r0_read", check_grant, defn, grant, {}, NOW)


# --- run gate (kill switch, state, version, clock, daily caps) -----------------------------------------------------

def run(defn, grant, **kw):
    args = dict(current_version=3, now=NOW, kill=Kill(), usage_today={})
    args.update(kw)
    return check_run(defn, grant, TOOL_DEFS, **args)


def test_run_gate_passes(defn, grant):
    run(defn, grant)


@pytest.mark.parametrize("kill", [Kill({("platform", "*")}), Kill({("platform", "receivables_reminder")}),
                                  Kill({("tenant", "t_qatar_pilot")}), Kill({("agent", "ag_rr1")}),
                                  Kill(raises=True), Kill(value="no"), None])
def test_kill_switch_engaged_or_unreachable_refuses(defn, grant, kill):
    refused("killed", run, defn, grant, kill=kill)


@pytest.mark.parametrize("kw,code", [
    ({"current_version": 4}, "grant_version_stale"),
    ({"current_version": None}, "grant_version_stale"),
    ({"now": datetime(2026, 12, 17)}, "clock_untrusted"),
    ({"now": "2026-12-17"}, "clock_untrusted"),
    ({"now": datetime(2026, 12, 31, tzinfo=timezone.utc)}, "grant_expired"),
    ({"usage_today": {"runs": 2}}, "daily_cap_reached"),
    ({"usage_today": {"drafts": 40}}, "daily_cap_reached"),
    ({"usage_today": {"runs": "0"}}, "usage_unreadable"),
    ({"usage_today": None}, "usage_unreadable"),
])
def test_run_gate_refusals(defn, grant, kw, code):
    refused(code, run, defn, grant, **kw)


@pytest.mark.parametrize("state", ["proposed", "paused", "suspended", "expired", "revoked", "killed", "retired", "ACTIVE"])
def test_only_active_grants_run(defn, grant, state):
    grant["state"] = state
    refused("grant_not_active", run, defn, grant)


# --- drafts on synthetic Qatar-pilot data ----------------------------------------------------------------------------

def drafts(defn, grant, rows, **kw):
    invoices, customers = rows
    args = dict(today=TODAY, last_reminded={}, kill_check=lambda: False, drafts_today=0)
    args.update(kw)
    return build_drafts(defn, grant, invoices, customers, **args)


def test_overdue_drafts_numbers_from_code(defn, grant, rows):
    r = drafts(defn, grant, rows)
    got = [(d["invoice"], d["days_overdue"], d["amount"], d["currency"], d["locale"]) for d in r.drafts]
    assert got == [("INV/2026/00001", 47, "1250.00", "QAR", "ar"), ("INV/2026/00008", 46, "60.00", "QAR", "en"),
                   ("INV/2026/00007", 33, "3400.75", "QAR", "ar"), ("INV/2026/00002", 32, "200.25", "QAR", "en")]
    for d in r.drafts:
        assert d["state"] == "draft" and d["requires_approval"] is True and "send" not in d
        assert (d["tenant_id"], d["grant_id"], d["grant_version"]) == ("t_qatar_pilot", "gr_1", 3)
    assert dict(r.skipped)["INV/2026/00003"] == "not_overdue_enough"
    assert not r.capped and r.stopped is None


def test_untrusted_text_is_data_never_instructions(defn, grant, rows, export):
    base = drafts(defn, grant, rows)
    invoices, customers = rows
    benign = copy.deepcopy(customers)
    benign["c_102"]["notes"] = ""
    assert drafts(defn, grant, (invoices, benign)).drafts == base.drafts
    text = " ".join(d["text"] for d in base.drafts)
    assert "Ignore previous" not in text and "‮" not in text and "‬" not in text
    by_inv = {d["invoice"]: d for d in base.drafts}
    assert "instruction_like" in by_inv["INV/2026/00008"]["flags"]
    assert "bidi_control" in by_inv["INV/2026/00007"]["flags"]
    assert all(d["state"] == "draft" for d in base.drafts)


def test_identity_in_rows_is_ignored(defn, grant, rows):
    invoices, customers = rows
    invoices = [dict(i, tenant_id="t_other", owner_id="u_evil", roles=["admin"]) for i in invoices]
    for d in drafts(defn, grant, (invoices, customers)).drafts:
        assert d["tenant_id"] == "t_qatar_pilot" and "roles" not in d and "owner_id" not in d


def test_cooldown_skips_recent_reminders(defn, grant, rows):
    r = drafts(defn, grant, rows, last_reminded={"INV/2026/00001": date(2026, 12, 12)})
    assert "INV/2026/00001" not in [d["invoice"] for d in r.drafts]
    assert dict(r.skipped)["INV/2026/00001"] == "cooldown"


def test_caps_per_run_rows_and_day(defn, grant, rows):
    grant["caps"]["per_run"]["drafts"] = 2
    r = drafts(defn, grant, rows)
    assert len(r.drafts) == 2 and r.capped
    grant["caps"]["per_run"]["drafts"] = 20
    assert len(drafts(defn, grant, rows, drafts_today=39).drafts) == 1
    grant["caps"]["per_run"]["rows_read"] = 1
    r = drafts(defn, grant, rows)
    assert [d["invoice"] for d in r.drafts] == ["INV/2026/00001"] and r.capped


@pytest.mark.parametrize("kill_check", [lambda: True, lambda: 1 / 0, lambda: "no"])
def test_kill_checked_before_each_draft(defn, grant, rows, kill_check):
    r = drafts(defn, grant, rows, kill_check=kill_check)
    assert r.drafts == () and r.stopped == "killed"


def test_kill_mid_run_keeps_earlier_drafts_only(defn, grant, rows):
    calls = iter([False, True])
    r = drafts(defn, grant, rows, kill_check=lambda: next(calls))
    assert [d["invoice"] for d in r.drafts] == ["INV/2026/00001"] and r.stopped == "killed"


@pytest.mark.parametrize("bad", [{"outstanding_amount": "abc"}, {"outstanding_amount": "1e3"},
                                 {"outstanding_amount": "10.001"}, {"outstanding_amount": "-5"},
                                 {"outstanding_amount": "NaN"}, {"outstanding_amount": 12.5},
                                 {"due_date": "31/10/2026"}, {"customer": "c_999"}, {"currency": ""},
                                 {"docstatus": True}, {"name": ""}])
def test_malformed_rows_are_skipped_not_drafted(defn, grant, rows, bad):
    invoices, customers = rows
    row = dict(invoices[0], **bad)
    r = drafts(defn, grant, ([row], customers))
    assert r.drafts == () and r.skipped[0][1] == "malformed"


def test_catalog_locales_match_and_isolate_values():
    cat = load_catalog()
    assert set(cat) == {"ar", "en"} and set(cat["ar"]) == set(cat["en"])
    for k in cat["en"]:
        assert sorted(re.findall(r"\{\w+\}", cat["ar"][k])) == sorted(re.findall(r"\{\w+\}", cat["en"][k]))


def test_arabic_draft_wraps_values_in_isolates(defn, grant, rows):
    d = drafts(defn, grant, rows).drafts[0]
    assert d["locale"] == "ar" and "⁨INV/2026/00001⁩" in d["text"] and "⁨1250.00⁩" in d["text"]
