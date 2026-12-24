"""OPR-045: the placeholder step and the `placeholder` item of model-call 0.7.0 belong together, and the port refuses
such an item wherever personal data may not leave (ADR-0160, Proposed). Synthetic data only."""
import copy
import json

import pytest

from privacy.placeholder import PlaceholderMap, restore, swap, swap_value
from test_model_call_fake import CONTRACTS, PRINCIPAL, port, refused, registry, valid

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


def test_a_placeholder_item_is_refused_where_personal_data_may_not_leave():
    assert refused(employee_port(pd_may_leave=False), EXAMPLE) == ("region_policy_refused", "pd_not_allowed")
    assert valid(employee_port().complete(copy.deepcopy(EXAMPLE)))["kind"] == "reply"       # a policy that admits any PD


@pytest.mark.parametrize("flags", [["pd_none"], ["pd", "pd_none"]])
def test_the_swap_never_clears_the_personal_data_tag(flags):
    forged = copy.deepcopy(EXAMPLE)
    for b in forged["blocks"][1:]:
        b["flags"] = flags
    assert refused(employee_port(pd_may_leave=False), forged) == ("invalid_request", "schema")
