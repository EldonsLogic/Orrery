"""Helpers for the document template routes and the print gate (WEB-009). Made-up companies and numbers only."""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

OPERATE = Path(__file__).resolve().parents[2]
REPO = OPERATE.parents[1]
for p in (REPO, REPO / "services/blueprint/events", OPERATE):
    sys.path.insert(0, str(p))

from doctemplates import Dependencies, TemplateStore, default_limiter, handle_request  # noqa: E402
from readroutes import SecurityCounter, Session, SlotPool  # noqa: E402

HOST, OTHER_HOST = "acme.example.test", "globex.example.test"
PATH, CHECK = "/v1/settings/document-templates", "/v1/documents/print-check"
SESSIONS = {
    "tok-owner": Session("t_acme", "u_owner", frozenset({"owner"}), "s1"),
    "tok-admin": Session("t_acme", "u_admin", frozenset({"office_admin"}), "s2"),
    "tok-clerk": Session("t_acme", "u_clerk", frozenset({"accountant"}), "s3"),
    "tok-globex": Session("t_globex", "u_g", frozenset({"owner"}), "s4"),
}
FOOTER = {"ar": "شكراً لتعاملكم معنا", "en": "Thank you for your business"}
BLUEPRINT = {
    "roles": [{"id": "owner", "function": "owner", "isAdmin": True},
              {"id": "office_admin", "function": "operations", "isAdmin": True},
              {"id": "accountant", "function": "finance"}],
    "branding": {"documentHeader": {"showLogo": False, "logoPosition": "start", "showAddress": True,
                                    "footerText": FOOTER, "accentOnDocuments": False}}}
HEADER = {"showLogo": True, "logoPosition": "end", "showAddress": True, "accentOnDocuments": True}
LOGO = {"assetId": "logo-acme-0001", "mediaType": "image/png", "bytes": 20_480, "sha256": "a" * 64, "widthPx": 640,
        "heightPx": 320, "sanitised": True}
PACK = {"countryCode": "SA", "tax": {"vatNumberPattern": "^3[0-9]{13}3$"}}


def invoice(number="399999628999993", kind="standard", country="SA", **more):
    """An invoice in the shape the renderers read (only what the gate looks at, and the words it must not look at)."""
    return {"invoice_id": "INV-1", "invoice_type": kind, "invoice_type_source": "stated",
            "seller": {"name": "Acme", "address": {"country_code": country}},
            "buyer": {"name": "VAT number الرقم الضريبي 399999628999993", "vat_number": number}, **more}


@pytest.fixture
def deps(tmp_path):
    def make(**over):
        invoices = {"INV-1": invoice(), "INV-2": invoice(number=None)}
        kw = dict(
            enabled=True, verifier=type("V", (), {"verify": staticmethod(lambda t: SESSIONS[t])})(),
            resolve_tenant={HOST: "t_acme", OTHER_HOST: "t_globex"}.get, blueprint=lambda tenant: BLUEPRINT,
            store=TemplateStore(tmp_path / "templates.db"), limiter=default_limiter(clock=lambda: 1000.0),
            counter=SecurityCounter(clock=lambda: 1000.0), slots=SlotPool(per_tenant=4, process=16),
            assets=lambda tenant, asset: LOGO if (tenant, asset) == ("t_acme", LOGO["assetId"]) else None,
            invoices=lambda session, i: invoices.get(i) if session.tenant_id == "t_acme" else None,
            packs={"SA": PACK}.__getitem__,
            now=lambda: datetime(2026, 12, 25, 9, 0, tzinfo=timezone.utc), time_limit_s=2.0)
        kw.update(over)
        return Dependencies(**kw)
    return make


def call(d, method="GET", path=PATH, who="tok-owner", host=HOST, body=None, query="", headers=None):
    h = {"sec-fetch-site": "same-origin", "cookie": f"__Host-session={who}"}
    if method == "POST":
        h.update({"content-type": "application/json", "origin": f"https://{host}"})
    h.update(headers or {})
    raw = body if isinstance(body, bytes) else b"" if body is None else json.dumps(body).encode()
    res = handle_request(d, method=method, path=path, query=query, headers={k: v for k, v in h.items() if v is not None},
                         host=host, body=raw)
    return res.status, json.loads(res.body) if res.body else None


def save(d, expected=0, header=None, logo=None, **kw):
    return call(d, "POST", body={"expectedVersion": expected,
                                 "settings": {"documentHeader": header or HEADER, "logoAssetId": logo}}, **kw)


def events(d, tenant="t_acme"):
    return [row["event"] for row in d.store.outbox(tenant).pending()]
