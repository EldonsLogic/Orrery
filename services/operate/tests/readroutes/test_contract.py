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
EXAMPLES = {"reports-list": "reportsList", "run-request": "runRequest", "run-result": "runResult",
            "departments-list": "departmentsList", "department-home": "departmentHome", "error": "error"}


def check(doc, name):
    sub = dict(SCHEMA["$defs"][name], **{"$defs": SCHEMA["$defs"]})
    jsonschema.validate(doc, sub, cls=jsonschema.Draft202012Validator)


def test_schema_is_valid():
    jsonschema.Draft202012Validator.check_schema(SCHEMA)


@pytest.mark.parametrize("example,name", sorted(EXAMPLES.items()))
def test_examples_match_the_schema(example, name):
    check(json.loads((CONTRACTS / "examples" / f"report-routes-{example}.json").read_text(encoding="utf-8")), name)


def test_schema_refuses_extra_keys_and_bad_units():
    with pytest.raises(jsonschema.ValidationError):
        check({"report_id": "x", "period": "2026-11", "as_of": "2026-11-21", "currency": "SAR"}, "runRequest")
    with pytest.raises(jsonschema.ValidationError):
        check({"metric_id": "sales.order_count", "label_key": "metrics.sales.order_count", "unit": "count",
               "display": "table", "params": {}, "currency": "SAR", "value": 2, "watermark": 1}, "resultRow")


@pytest.mark.parametrize("vec", VECTORS["vectors"], ids=[v["name"] for v in VECTORS["vectors"]])
def test_conformance_vector(make_deps, vec):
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
