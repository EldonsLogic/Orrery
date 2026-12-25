"""OPR-046: contracts/report-routes.schema.json, its examples and conformance vectors against the real handler."""
import json
from pathlib import Path

import pytest

from rr_support import HOST, OTHER_HOST, call

jsonschema = pytest.importorskip("jsonschema")
CONTRACTS = Path(__file__).resolve().parents[4] / "contracts"
SCHEMA = json.loads((CONTRACTS / "report-routes.schema.json").read_text(encoding="utf-8"))
VECTORS = json.loads((CONTRACTS / "report-routes-conformance.json").read_text(encoding="utf-8"))
TOKENS = {"owner": "tok-owner", "accountant": "tok-acct", "clerk": "tok-clerk", "none": None}
EXAMPLES = sorted((CONTRACTS / "examples").glob("report-routes-*.json"))
# Told apart by the key only that body has, as in web/app/src/reports/contract.test.ts.
MARKS = {"reports": "reportsList", "rows": "runResult", "as_of": "runRequest", "departments": "departmentsList",
         "figures": "departmentHome", "code": "error"}


def check(doc, name):
    sub = dict(SCHEMA["$defs"][name], **{"$defs": SCHEMA["$defs"]})
    jsonschema.validate(doc, sub, cls=jsonschema.Draft202012Validator)


def test_schema_is_valid():
    jsonschema.Draft202012Validator.check_schema(SCHEMA)


def test_the_contract_has_one_version():
    version = SCHEMA["version"]
    assert SCHEMA["$id"].endswith(f":{version}") and VECTORS["contractVersion"] == version
    assert f"\nVersion: {version}\n" in (CONTRACTS / "report-routes.md").read_text(encoding="utf-8")
    assert f"[report-routes.md](report-routes.md) | {version} |" in (CONTRACTS / "README.md").read_text(encoding="utf-8")


def kind_of(doc):
    return next((kind for key, kind in MARKS.items() if key in doc), None)


def test_examples_cover_every_route_body():
    assert {kind_of(json.loads(p.read_text(encoding="utf-8"))) for p in EXAMPLES} == set(MARKS.values())


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_examples_match_the_schema(path):
    doc = json.loads(path.read_text(encoding="utf-8"))
    name = kind_of(doc)
    assert name, f"{path.name} matches no route body"
    check(doc, name)


def test_a_cut_list_matches_the_schema(make_deps, world):
    first = world.reports["t_acme"][0]
    world.reports["t_acme"] = [dict(first, id=f"r_{i:03d}") for i in range(101)]
    doc = json.loads(call(make_deps()).body)
    assert doc["more"] is True and len(doc["reports"]) == 100
    check(doc, "reportsList")
    with pytest.raises(jsonschema.ValidationError):
        check({**doc, "more": False}, "reportsList")  # said only when there are more


def test_schema_refuses_extra_keys_and_bad_units():
    with pytest.raises(jsonschema.ValidationError):
        check({"report_id": "x", "period": "2026-11", "as_of": "2026-11-21", "currency": "SAR"}, "runRequest")
    with pytest.raises(jsonschema.ValidationError):
        check({"metric_id": "sales.order_count", "label_key": "metrics.sales.order_count", "unit": "count",
               "display": "table", "params": {}, "currency": "SAR", "value": 2, "watermark": 1}, "resultRow")


@pytest.mark.parametrize("vec", VECTORS["vectors"], ids=[v["name"] for v in VECTORS["vectors"]])
def test_conformance_vector(make_deps, world, vec):
    given, first = vec.get("given", {}), world.reports["t_acme"][0]
    if "reports" in given:
        world.reports["t_acme"] = [dict(first, id=f"r_{i:03d}") for i in range(given["reports"])]
    if "branches" in given:
        world.setup["t_acme"]["locations"] = given["branches"]
    if "saved" in given:
        limited = [{"field": "branch_id", "type": "select", "default": given["saved"]["branch"]}]
        world.reports["t_acme"].append({**first, "id": given["saved"]["id"], "filters": limited})
    host = HOST if vec["host"] == "tenant" else OTHER_HOST
    raw = json.dumps(vec["body"]).encode() if "body" in vec else b""
    res = call(make_deps(), vec["method"], vec["path"], who=TOKENS[vec["caller"]], host=host, body=raw,
               query=vec.get("query", ""), headers=vec.get("headers"))
    exp = vec["expect"]
    assert res.status == exp["status"], res.body
    body = json.loads(res.body) if res.body else None
    if "code" in exp:
        assert body == {"code": exp["code"]}
        check(body, "error")
    if "schema" in exp:
        check(body, exp["schema"])
    if exp["status"] == 200 and vec["path"] == "/v1/reports/run":
        assert body.get("branch") == exp.get("branch")
    if "more" in exp:
        assert body.get("more", False) is exp["more"] and len(body["reports"]) == exp.get("count", len(body["reports"]))
