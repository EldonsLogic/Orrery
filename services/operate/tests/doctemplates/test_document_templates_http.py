"""WEB-009: the lazily imported FastAPI app passes status, body and headers through."""
import json

import pytest

from dt_support import HEADER, HOST, PATH


def test_http_round_trip(deps):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient
    from doctemplates import create_app
    c = TestClient(create_app(deps()), base_url=f"https://{HOST}")
    c.cookies.set("__Host-session", "tok-owner")
    h = {"sec-fetch-site": "same-origin", "origin": f"https://{HOST}", "content-type": "application/json"}
    body = {"expectedVersion": 0, "settings": {"documentHeader": HEADER, "logoAssetId": None}}
    res = c.post(PATH, headers=h, content=json.dumps(body))
    assert res.status_code == 200 and res.headers["cache-control"] == "no-store"
    assert c.get(PATH, headers=h).json() == res.json()
    assert c.post(PATH, headers=h, content=b"{" + b" " * 9000).status_code == 400
    assert c.put(PATH, headers=h, content=json.dumps(body)).status_code == 404
