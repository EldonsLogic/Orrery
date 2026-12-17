"""OPR-046: the lazily imported FastAPI app passes status, `{"code"}` body and headers through unchanged."""
import json

import pytest

from rr_support import HOST


def client(deps):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient
    from readroutes import create_app
    return TestClient(create_app(deps), base_url=f"https://{HOST}")


def test_http_run_and_refusals(make_deps):
    c = client(make_deps())
    c.cookies.set("__Host-session", "tok-owner")
    h = {"sec-fetch-site": "same-origin", "origin": f"https://{HOST}"}
    res = c.post("/v1/reports/run", headers=h, content=json.dumps(
        {"report_id": "monthly_sales", "period": "2026-11", "as_of": "2026-11-21"}),
        )
    assert res.status_code == 415 and res.json() == {"code": "bad_request"}
    res = c.post("/v1/reports/run", headers=dict(h, **{"content-type": "application/json"}), content=json.dumps(
        {"report_id": "monthly_sales", "period": "2026-11", "as_of": "2026-11-21"}))
    assert res.status_code == 200 and len(res.json()["rows"]) == 2
    assert res.headers["cache-control"] == "no-store"
    assert c.options("/v1/reports", headers=h).status_code == 404
    big = c.post("/v1/reports/run", headers=dict(h, **{"content-type": "application/json"}), content=b"{" + b" " * 5000)
    assert big.status_code == 400 and big.json() == {"code": "bad_request"}
    res = c.get("/v1/departments?x=1", headers=h)
    assert res.status_code == 400
