"""Helpers and fixtures for the report and department read routes (OPR-046, ADR-0126). Synthetic data only."""
import copy
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path

import pytest

OPERATE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(OPERATE))
sys.path.insert(0, str(OPERATE.parents[1] / "services/blueprint/events"))

from evstream import MemoryStore  # noqa: E402
from metrics import MetricService, default_registry  # noqa: E402
from readroutes import Dependencies, SecurityCounter, Session, SlotPool, default_limiter  # noqa: E402

HOST = "acme.example.test"
OTHER_HOST = "globex.example.test"
NOW = datetime(2026, 11, 20, 21, 30, tzinfo=timezone.utc)  # 2026-11-21 00:30 in Riyadh (UTC+3)
SECRET = b"k" * 32
REPORT = {"id": "monthly_sales", "kind": "report", "labels": {"ar": "المبيعات الشهرية", "en": "Monthly sales"},
          "metrics": [{"ref": "sales.revenue", "display": "kpi"}, {"ref": "sales.order_count"}],
          "visibleToRoles": ["owner", "accountant"], "provenance": {"source": "interview"}}
AR_REPORT = {"id": "receivables", "kind": "dashboard", "labels": {"ar": "الذمم", "en": "Receivables"},
             "metrics": [{"ref": "finance.receivables_outstanding"}], "visibleToRoles": ["accountant"]}
READS = [{"entity": e, "actions": ["read"]} for e in ("sales_invoice", "credit_note", "payment")]  # what figures count
SCOPES = {"owner": {"type": "company"}, "accountant": {"type": "company"},
          "warehouse": {"type": "warehouse", "values": ["main"]}}
SETUP = {"roles": [{"id": r, "scope": scope, "permissions": READS} for r, scope in SCOPES.items()],
         "entities": [{"id": p["entity"], "fields": [{"id": "customer"}, {"id": "total"}]} for p in READS]}
SESSIONS = {
    "tok-owner": Session("t_acme", "u_owner", frozenset({"owner"}), "s1"),
    "tok-acct": Session("t_acme", "u_acct", frozenset({"accountant"}), "s2"),
    "tok-clerk": Session("t_acme", "u_clerk", frozenset({"warehouse"}), "s3"),
    "tok-globex": Session("t_globex", "u_g", frozenset({"owner"}), "s4"),
}


def inv(seq, tenant="t_acme", when="2026-11-02T10:00:00Z", total="100.00"):
    return {"event_id": f"{tenant}-E{seq}", "type": "document.issued", "tenant_id": tenant, "sequence": seq,
            "occurred_at": when, "data": {"document_id": f"INV-{seq}", "document_type": "invoice", "posting_date": when[:10],
                                          "currency": "SAR", "total": total, "tax_total": "13.04"}}


class FakeVerifier:
    def __init__(self):
        self.sessions = dict(SESSIONS)
        self.calls = 0

    def verify(self, token):
        self.calls += 1
        s = self.sessions.get(token)
        if s is None:
            raise PermissionError("bad session")
        return s


class World:
    """Everything the routes read, with switches for faults."""

    def __init__(self):
        self.events = {"t_acme": [inv(1), inv(2, total="50.55")], "t_globex": [inv(1, "t_globex")]}
        self.reports = {"t_acme": [REPORT, AR_REPORT], "t_globex": [REPORT]}
        self.setup = {"t_acme": copy.deepcopy(SETUP), "t_globex": copy.deepcopy(SETUP)}
        self.loads = 0
        self.gate = None  # a threading.Event the loader waits on
        self.loader_error = None

    def load(self, tenant):
        self.loads += 1
        if self.gate is not None:
            self.gate.wait(5)
        if self.loader_error:
            raise self.loader_error
        return list(self.events.get(tenant, []))


class FailingStore:
    def append(self, event):
        raise OSError("audit down")


@pytest.fixture
def world():
    return World()


@pytest.fixture
def make_deps(world):
    def make(**over):
        store = MemoryStore()
        kw = dict(
            enabled=True, verifier=FakeVerifier(),
            resolve_tenant={HOST: "t_acme", OTHER_HOST: "t_globex"}.get,
            reports=lambda t: list(world.reports.get(t, [])), blueprint=lambda t: world.setup[t],
            tenant_profile=lambda t: {"currency": "SAR", "timezone": "Asia/Riyadh"},
            metrics=MetricService(default_registry(), world.load),
            limiter=default_limiter(clock=lambda: 1000.0),
            audit=store, counter=SecurityCounter(clock=lambda: 1000.0),
            slots=SlotPool(per_tenant=4, process=16), watermark_secret=SECRET, now=lambda: NOW,
            time_limit_s=2.0)
        kw.update(over)
        return Dependencies(**kw)
    return make


def call(deps, method="GET", path="/v1/reports", who="tok-owner", host=HOST, body=b"", query="", headers=None):
    h = {"sec-fetch-site": "same-origin"}
    if who is not None:
        h["cookie"] = f"__Host-session={who}"
    if method == "POST":
        h.update({"content-type": "application/json", "origin": f"https://{host}"})
    h.update(headers or {})
    h = {k: v for k, v in h.items() if v is not None}
    from readroutes import handle_request
    return handle_request(deps, method=method, path=path, query=query, headers=h, host=host, body=body)


def audit_events(deps, tenant="t_acme"):
    return [e for e in deps.audit.read(tenant, 0, 1000) if e["type"] == "data.report_read"]
