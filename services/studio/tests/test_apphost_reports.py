"""WEB-006: the report routes on the loopback demo host, served by the real read-route and report service code."""
from __future__ import annotations

import json
import subprocess
import sys
import threading
from decimal import Decimal

import pytest

from services.datasets.loader import load_market
from services.studio import apphost

from test_apphost import ORIGIN, TOKEN, call, host  # noqa: F401  (fixture)

RUN = {"report_id": "owner_dashboard", "period": "2026-10", "as_of": "2026-10-31"}


def run(srv, body=None, path="/v1/reports/run", **over):
    headers = {"Content-Type": "application/json", **over.pop("headers", {})}
    status, out, raw = call(srv, "POST", path, json.dumps(RUN if body is None else body), headers=headers, **over)
    return status, json.loads(raw)


def test_the_owner_lists_the_demo_reports(host):
    status, headers, raw = call(host, "GET", "/v1/reports")
    assert status == 200 and headers["Access-Control-Allow-Origin"] == ORIGIN
    reports = json.loads(raw)["reports"]
    assert [r["id"] for r in reports] == ["monthly_sales", "owner_dashboard"]
    assert all(r["visibleToRoles"] == ["owner"] and r["labels"]["ar"] and r["labels"]["en"] for r in reports)


def test_figures_are_computed_from_the_synthetic_dataset(host):
    data = load_market("SA")
    total = lambda docs: sum(Decimal(d["expected"]["total"]) for d in docs)
    status, body = run(host)
    assert status == 200 and body["report_id"] == "owner_dashboard"
    figures = {r["metric_id"]: (r["value"], r["currency"]) for r in body["rows"]}
    assert figures == {
        "sales.revenue": (str(total(data["sales_invoices"]) - total(data["credit_notes"])), "SAR"),
        "sales.order_count": (len(data["sales_invoices"]), None),
        "finance.receivables_outstanding": (data["expected"]["receivables_total"], "SAR"),
    }
    events = [e for e in host.reports.audit.read(apphost.TENANT, 0, 100) if e["type"] == "data.report_read"]
    assert [e["data"]["outcome"] for e in events] == ["served"]


@pytest.mark.parametrize("token", [None, "wrong" * 8])
def test_report_routes_fail_closed_without_the_token(host, token):
    denied = {"error": {"code": "permission_denied"}}
    status, _, raw = call(host, "GET", "/v1/reports", token=token)
    assert (status, json.loads(raw)) == (401, denied)
    assert run(host, token=token) == (401, denied)


def test_report_routes_keep_the_origin_check(host):
    assert call(host, "GET", "/v1/reports", headers={"Origin": "https://evil.example"})[0] == 403
    for origin in ("https://evil.example", ""):  # no body: refused unread, which can reset a client still holding one
        assert call(host, "POST", "/v1/reports/run", headers={"Origin": origin})[0] == 403


def test_the_service_refusals_pass_through(host):
    assert run(host, {**RUN, "report_id": "nope"}) == (403, {"code": "RPT-005"})
    assert run(host, {**RUN, "currency": "SAR"}) == (400, {"code": "bad_request"})
    assert run(host, path="/v1/reports/run?x=1") == (400, {"code": "bad_request"})


def test_a_rate_limit_tells_the_app_how_long_to_wait(host):
    for _ in range(20):
        assert run(host)[0] == 200
    status, headers, raw = call(host, "POST", "/v1/reports/run", json.dumps(RUN),
                                headers={"Content-Type": "application/json"})
    assert (status, json.loads(raw)) == (429, {"code": "rate_limited"})
    assert int(headers["Retry-After"]) >= 1 and headers["Access-Control-Expose-Headers"] == "Retry-After"


def test_the_report_service_leaves_the_blueprint_metrics_package_in_place():
    """Both services have a `metrics` package: the demo host must not change which one later imports get."""
    code = "from services.studio import apphost\nimport metrics\nprint(metrics.__file__)"
    out = subprocess.run([sys.executable, "-c", code], cwd=apphost.P.REPO, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == str(apphost.P.BLUEPRINT_DIR / "metrics" / "__init__.py")
