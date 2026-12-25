"""OPR-045: the placeholder step and the `placeholder` item of model-call 0.7.0 belong together, and the port refuses
every request of that version until both founders accept ADR-0160 (Proposed). Synthetic data only."""
import copy
import json

import pytest

from privacy.placeholder import PlaceholderMap, restore, swap, swap_value
from test_model_call_fake import CONTRACTS, PRINCIPAL, VALIDATOR, port, refused, registry, req, valid

EXAMPLE = json.loads((CONTRACTS / "examples/model-call-request-placeholder.json").read_text(encoding="utf-8"))
IBAN = "EG380019000500000000263180002"      # the published example IBAN shape, not a real account
RUN_2 = dict(PRINCIPAL, run_id="run_2", tool_grant=["employee.get"])


def employee_port(**kw):
    reg = registry()
    reg["tools"] = {(EXAMPLE["prompt_version"], "employee.get"): {"name": "employee.get", "description": "Read one employee",
                                                                 "input_schema": {"type": "object"}}}
    return port(RUN_2, registry=reg, **kw)


def test_the_example_is_what_the_step_makes():
    pmap, listed = PlaceholderMap(), {"salary": [12000], "bank_details": [IBAN]}
    question = swap("Is 12000 the right salary for Mona Adel?", listed, pmap)
    record = swap_value({"employee": "Mona Adel", "net_pay": 12000, "iban": IBAN}, listed, pmap)
    assert [b["text"] for b in EXAMPLE["blocks"][1:]] == [
        question, json.dumps(record, separators=(",", ":"), ensure_ascii=False)]
    assert restore(f"Yes: {question}", pmap) == "Yes: Is 12000 the right salary for Mona Adel?"


@pytest.mark.parametrize("pd_may_leave", [True, False])
def test_the_port_refuses_the_version_until_the_record_is_accepted(pd_may_leave):
    assert list(VALIDATOR.iter_errors(EXAMPLE)) == []                    # not for its shape
    assert refused(employee_port(pd_may_leave=pd_may_leave), EXAMPLE) == ("invalid_request", "schema")
    assert refused(port(pd_may_leave=pd_may_leave), req(contract_version="0.7.0")) == ("invalid_request", "schema")


def test_the_same_question_without_the_new_item_is_answered():
    plain = copy.deepcopy(EXAMPLE)
    plain["contract_version"] = "0.4.0"
    for b in plain["blocks"][1:]:
        del b["transform"]
    assert valid(employee_port().complete(plain))["kind"] == "reply"      # so only the version was refused above
    assert refused(employee_port(pd_may_leave=False), plain) == ("region_policy_refused", "pd_not_allowed")
