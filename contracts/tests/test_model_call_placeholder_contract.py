"""OPR-045: model-call 0.7.0 adds the `placeholder` transform (ADR-0160, Proposed). A placeholder item stays personal
data, and every conversation item of its call takes part.
Run: python3 -m pytest contracts/tests/test_model_call_placeholder_contract.py -q (needs jsonschema)."""
import copy
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

C = Path(__file__).resolve().parents[1]
V = Draft202012Validator(json.loads((C / "model-call.schema.json").read_text(encoding="utf-8")))
EX = {n: json.loads((C / f"examples/model-call-request-{n}.json").read_text(encoding="utf-8"))
      for n in ("agent", "redacted", "placeholder")}


def ok(doc):
    return not list(V.iter_errors(doc))


def changed(i, **kw):
    """The placeholder example with item `i` changed; a value of None removes the key."""
    r = copy.deepcopy(EX["placeholder"])
    r["blocks"][i].update(kw)
    r["blocks"][i] = {k: v for k, v in r["blocks"][i].items() if v is not None}
    return r


def test_the_transform_is_valid_only_under_0_7_0_and_older_requests_stay_valid():
    assert EX["placeholder"]["contract_version"] == "0.7.0" and all(ok(r) for r in EX.values())
    for version in ("0.3.0", "0.4.0", "0.5.0", "0.6.0", "0.6.1"):
        assert not ok(dict(EX["placeholder"], contract_version=version)), version
    for name in ("agent", "redacted"):
        assert ok(dict(EX[name], contract_version="0.7.0")), name


@pytest.mark.parametrize("i", [1, 2])                       # the user's own turn and a tool result
@pytest.mark.parametrize("change", [
    {"flags": None}, {"flags": []}, {"flags": ["pd_none"]}, {"flags": ["pd", "pd_none"]}, {"flags": ["late"]},
    {"parents": None}, {"parents": []}, {"source": None}, {"source": "tool:employee.get audit:aud_1"},
    {"source": "placeholder:highly_sensitive.v1 tool:employee.get"}, {"source": "xplaceholder:highly_sensitive.v1"},
    # 0.7.0 knows one step id, spelled exactly: another step, version, dot, case or ending is refused
    {"source": "placeholder:none"}, {"source": "placeholder:highly_sensitive.v2"}, {"source": "placeholder:highly_sensitive.v10"},
    {"source": "placeholder:highly_sensitive_v1"}, {"source": "placeholder:Highly_sensitive.v1"},
    {"source": "placeholder:highly_sensitive.v1\n"}, {"source": "placeholder:highly_sensitive.v1 placeholder:none"}])
def test_a_placeholder_item_is_personal_data_with_a_parent_and_the_step_in_its_source(i, change):
    assert ok(changed(i, flags=["late", "pd"]))
    assert not ok(changed(i, **change))


@pytest.mark.parametrize("i", [1, 2])
@pytest.mark.parametrize("transform", [None, "parse", "model_output", "memory_read"])
def test_an_item_that_skipped_the_step_is_refused_beside_a_placeholder_item(i, transform):
    skipped = changed(i, transform=transform, text="Pay [[ID_1]]")
    assert not ok(skipped)
    skipped["blocks"] = [b for b in skipped["blocks"] if b.get("transform") != "placeholder"]
    assert ok(skipped)                                       # without a placeholder item the rule does not apply


def test_redacted_items_and_blocks_by_reference_may_stand_beside_a_placeholder_item():
    r = copy.deepcopy(EX["placeholder"])
    platform, tenant_config, _, redacted = EX["redacted"]["blocks"]
    r["blocks"] = [platform, tenant_config, *r["blocks"][1:], redacted]
    assert ok(r)


@pytest.mark.parametrize("text", ["Pay [[SALARY_1]] to Mona Adel", '{"status":"[[ID_1]]"}', "one line\n[[ID_1]]"])
def test_a_redacted_item_beside_a_placeholder_item_holds_no_placeholder(text):
    r = copy.deepcopy(EX["placeholder"])
    r["blocks"].append(dict(EX["redacted"]["blocks"][3], text=text))
    assert not ok(r)
    assert ok(dict(r, blocks=[r["blocks"][0], r["blocks"][3]]))           # alone: the gateway's own check decides
