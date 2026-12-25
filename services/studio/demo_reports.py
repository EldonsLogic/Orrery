"""The report routes of the local demo (WEB-006): the real read-route and report service code (OPR-046, OPR-008) over
synthetic data. Events come from the DAT-002 Saudi dataset with its stored amounts; figures are computed by the metric
service. Everything is held in memory.

The demo host is not the gateway: it checks its own bearer token and the app's origin, then hands the call to the
service as the verified synthetic owner, under an internal session value that never leaves this process. The two report
definitions are demo data: the draft Blueprint's reports use metrics the service does not serve yet. So is the setup the
service reads the owner's rights from: one role that covers the whole company, reads invoices, credit notes and
payments, and from which nothing is hidden."""
from __future__ import annotations

import secrets
import sys

from . import _paths as P

sys.path.append(str(P.REPO / "services" / "blueprint" / "events"))

from evstream import MemoryStore  # noqa: E402
from services.datasets.loader import load_market  # noqa: E402


def _metrics_modules() -> list:
    return [name for name in sys.modules if name == "metrics" or name.startswith("metrics.")]


# services/blueprint has a `metrics` package too. The report service needs the operate one, so it is first on the path and
# in the module table for these imports only; both are put back afterwards.
_OPERATE = str(P.REPO / "services" / "operate")
_saved = {name: sys.modules.pop(name) for name in _metrics_modules()}
sys.path.insert(0, _OPERATE)
try:
    from metrics import MetricService, default_registry  # noqa: E402
    from readroutes import Dependencies, SecurityCounter, Session, SlotPool, default_limiter, handle_request  # noqa: E402
    from readroutes.core import COOKIE  # noqa: E402
finally:
    sys.path.remove(_OPERATE)
    sys.path.append(_OPERATE)
    for _name in _metrics_modules():
        del sys.modules[_name]
    sys.modules.update(_saved)

INNER_HOST = "demo.localhost"  # the tenant host the service sees; nothing listens on it
_METRICS = ("sales.revenue", "sales.order_count", "finance.receivables_outstanding")
_RECORDS = ("sales_invoice", "credit_note", "payment")  # what these figures count


def _report(rid: str, kind: str, ar: str, en: str, display: str) -> dict:
    return {"id": rid, "kind": kind, "labels": {"ar": ar, "en": en},
            "metrics": [{"ref": m, "display": display} for m in _METRICS], "visibleToRoles": ["owner"]}


REPORTS = (_report("monthly_sales", "report", "تقرير المبيعات الشهري", "Monthly sales report", "table"),
           _report("owner_dashboard", "dashboard", "لوحة المالك", "Owner dashboard", "kpi"))


def _events(tenant: str) -> list:
    data = load_market("SA")
    rows = []  # (day, type, data)
    for kind, day, docs in (("invoice", "invoice_date", data["sales_invoices"]),
                            ("credit_note", "credit_date", data["credit_notes"])):
        for d in docs:
            rows.append((d[day], "document.issued", {
                "document_id": d["id"], "document_type": kind, "posting_date": d[day], "currency": data["meta"]["currency"],
                "total": d["expected"]["total"], "tax_total": d["expected"]["vat_amount"],
                "customer_id": d["customer"]}))
    for p in data["payments"]:
        if p["payment_type"] == "receive":
            rows.append((p["posting_date"], "payment.created",
                         {"posting_date": p["posting_date"], "currency": data["meta"]["currency"], "amount": p["amount"]}))
    return [{"event_id": f"demo-{n}", "type": kind, "tenant_id": tenant, "sequence": n,
             "occurred_at": f"{day}T00:00:00Z", "data": body} for n, (day, kind, body) in enumerate(sorted(
                 rows, key=lambda r: r[0]), start=1)]


class DemoReports:
    def __init__(self, tenant: str, user: str, role: str):
        self._cookie = secrets.token_urlsafe(32)
        session = Session(tenant, user, frozenset({role}), "demo")
        events = _events(tenant)
        setup = {"entities": [{"id": e, "fields": []} for e in _RECORDS],
                 "roles": [{"id": role, "scope": {"type": "company"},
                            "permissions": [{"entity": e, "actions": ["read"]} for e in _RECORDS]}]}

        class _Sessions:
            def verify(_, token):
                if not secrets.compare_digest(token, self._cookie):
                    raise PermissionError("invalid session")
                return session

        self.audit = MemoryStore()
        self.deps = Dependencies(
            enabled=True, verifier=_Sessions(), resolve_tenant=lambda h: tenant if h == INNER_HOST else None,
            reports=lambda t: list(REPORTS) if t == tenant else [],
            blueprint=lambda t: setup if t == tenant else {},
            tenant_profile=lambda t: {"currency": "SAR", "timezone": "Asia/Riyadh"},
            metrics=MetricService(default_registry(), lambda t: events if t == tenant else []),
            limiter=default_limiter(), audit=self.audit, counter=SecurityCounter(),
            slots=SlotPool(per_tenant=4, process=16), watermark_secret=secrets.token_bytes(32))

    def handle(self, method: str, path: str, query: str, content_type: str, body: bytes):
        """Call only after the host's own token and origin checks."""
        headers = {"cookie": f"{COOKIE}={self._cookie}", "sec-fetch-site": "same-origin",
                   "origin": f"{self.deps.origin_scheme}://{INNER_HOST}", "content-type": content_type}
        return handle_request(self.deps, method=method, path=path, query=query, headers=headers, host=INNER_HOST,
                              body=body)
