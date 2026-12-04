"""PLT-041: the model-call schema 0.4.0 adds the `redact` transform; 0.3.0 requests still validate and reject it.
Run: python3 -m pytest contracts/tests/test_model_call_redact_contract.py -q (needs jsonschema)."""
import copy
import json
from pathlib import Path

from jsonschema import Draft202012Validator

C = Path(__file__).resolve().parents[1]
V = Draft202012Validator(json.loads((C / "model-call.schema.json").read_text(encoding="utf-8")))
NEW = json.loads((C / "examples/model-call-request-redacted.json").read_text(encoding="utf-8"))
OLD = json.loads((C / "examples/model-call-request-agent.json").read_text(encoding="utf-8"))


def errs(doc):
    return [e.message for e in V.iter_errors(doc)]


def test_redacted_example_is_valid_0_4_0_and_0_3_0_example_still_valid():
    assert NEW["contract_version"] == "0.4.0" and errs(NEW) == [] and OLD["contract_version"] == "0.3.0"
    assert errs(OLD) == []


def test_redact_transform_is_refused_under_0_3_0():
    r = copy.deepcopy(NEW)
    r["contract_version"] = "0.3.0"
    assert errs(r)


def test_redact_item_needs_parents_and_pd_none_and_unknown_versions_fail():
    for key in ("parents", "flags"):
        r = copy.deepcopy(NEW)
        del r["blocks"][3][key]
        assert errs(r), key
    r = copy.deepcopy(NEW)
    r["blocks"][3]["parents"] = []
    assert errs(r)
    r = copy.deepcopy(NEW)
    r["blocks"][3]["flags"] = ["pd"]
    assert errs(r), "a redact item must carry pd_none"
    r = copy.deepcopy(NEW)
    r["contract_version"] = "0.2.1"
    assert errs(r)
    r = copy.deepcopy(NEW)
    r["blocks"][3]["transform"] = "anonymise"
    assert errs(r)


def test_parents_with_pd_none_and_no_redact_is_refused_under_0_3_0_and_0_4_0():
    for version in ("0.3.0", "0.4.0"):
        r = copy.deepcopy(NEW)
        r["contract_version"] = version
        b = r["blocks"][3]
        b["transform"] = "parse"            # parents + pd_none without redact (the 0.4.0 tightening)
        assert errs(r), version
        del b["transform"]
        assert errs(r), version


def test_redact_item_with_both_pd_and_pd_none_is_refused():
    r = copy.deepcopy(NEW)
    r["blocks"][3]["flags"] = ["pd", "pd_none"]
    assert errs(r)
    r["blocks"][3]["flags"] = ["pd_none", "pd"]
    assert errs(r)


def test_0_3_0_request_with_parents_and_pd_none_and_no_redact_is_refused():
    r = copy.deepcopy(OLD)
    conv = next(b for b in r["blocks"] if b["trust"] in ("user", "untrusted"))
    assert errs(r) == []
    conv["parents"], conv["flags"] = ["d_src"], ["pd_none"]
    assert errs(r)
