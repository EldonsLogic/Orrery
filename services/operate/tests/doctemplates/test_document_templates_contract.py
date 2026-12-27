"""WEB-009: contracts/document-templates.schema.json, its examples and tables against the real routes."""
import json
import re

import pytest

from dt_support import CHECK, FOOTER, HEADER, LOGO, REPO, call, save
from doctemplates import RULES, print_gate

jsonschema = pytest.importorskip("jsonschema")
CONTRACTS = REPO / "contracts"
SCHEMA = json.loads((CONTRACTS / "document-templates.schema.json").read_text(encoding="utf-8"))
TEXT = (CONTRACTS / "document-templates.md").read_text(encoding="utf-8")
EXAMPLES = {p.stem.removeprefix("document-templates-"): json.loads(p.read_text(encoding="utf-8"))
            for p in sorted((CONTRACTS / "examples").glob("document-templates-*.json"))}
DEFS = {"state": "state", "save": "save", "check-request": "checkRequest", "check-answer": "checkAnswer", "error": "error"}


def check(doc, name):
    jsonschema.validate(doc, {**SCHEMA["$defs"][name], "$defs": SCHEMA["$defs"]}, cls=jsonschema.Draft202012Validator)


def test_the_schema_and_every_example_are_valid():
    jsonschema.Draft202012Validator.check_schema(SCHEMA)
    assert set(EXAMPLES) == set(DEFS)
    for name, doc in EXAMPLES.items():
        check(doc, DEFS[name])
        jsonschema.validate(doc, SCHEMA, cls=jsonschema.Draft202012Validator)  # and it is one body only


def test_the_routes_take_and_give_what_the_contract_says(deps):
    d = deps(assets=lambda tenant, asset: {**LOGO, "assetId": asset})
    check(call(d)[1], "state")
    status, body = call(d, "POST", body={**EXAMPLES["save"], "expectedVersion": 0})
    assert status == 200 and body == {"version": 1, "mayChange": True, "settings": EXAMPLES["save"]["settings"]}
    status, body = save(d, expected=1, header={**HEADER, "footerText": FOOTER})
    assert status == 200
    check(body, "state")
    for answer in (save(d)[1], call(d, "POST", path=CHECK, body={"invoiceId": "INV-9"})[1]):
        check(answer, "error")
    check(call(d, "POST", path=CHECK, body={"invoiceId": "INV-2"})[1], "checkAnswer")


def test_the_schema_does_not_let_a_refusal_say_allowed():
    for code, allowed in (("missing", True), ("ok", False)):
        with pytest.raises(jsonschema.ValidationError):
            check({"invoiceId": "INV-1", "allowed": allowed, "code": code}, "checkAnswer")


def test_the_tables_list_every_code():
    codes = SCHEMA["$defs"]["error"]["properties"]["code"]["enum"]
    assert set(re.findall(r"\| `(\w+|DTP-\d{3})` \|", TEXT.split("## 2.")[0])) == set(codes)
    verdicts = SCHEMA["$defs"]["checkAnswer"]["properties"]["code"]["enum"]
    listed = re.findall(r"^\| `(\w+)` \| (true|false) \|", TEXT.split("## 4.")[1], re.M)
    assert tuple(verdicts) == print_gate.CODES == tuple(code for code, _ in listed)
    assert {code for code, allowed in listed if allowed == "true"} == print_gate.PRINTABLE
    limits = {(r.kind, r.scope): r.limit for r in RULES}
    assert limits == {("template_call", "tenant"): 600, ("template_read", "user"): 60, ("template_save", "user"): 10,
                      ("template_save", "tenant"): 60}
