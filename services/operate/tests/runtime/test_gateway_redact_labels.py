"""The gateway's own check (`gateway.redact_check`), which loads the redaction step by file path, applies the step's rules
for labels, doubled labels and separators (contracts/model-call.md 0.6.1; PLT-041). Synthetic data."""
from types import SimpleNamespace

import pytest
from gateway import redact_check as rc

NUMBER = "0551234567"


class Log:
    def __init__(self):
        self.said = []

    def record_refusal(self, **kw):
        self.said.append(kw)


def cleared():
    """An item that the step, as the gateway loads it, has cleared."""
    return rc._load_step().redact_item(
        {"content_id": "d_1", "trust": "untrusted", "role": "tool", "turn": 1, "data_class": "C2", "flags": ["pd", "late"],
         "source": "tool:sales_order.get audit:aud_1", "text": '{"currency":"SAR","status":"paid","total":10.5}'},
        "order_summary.v1", "d_2")


def admit(item, market):
    """None when the item may leave although personal data may not; else the reason of the refusal."""
    log = Log()
    request = {"kind": "request", "contract_version": "0.4.0", "call_id": "call_1", "blocks": [item]}
    try:
        rc.admit_model_call(request, region_policy=SimpleNamespace(pd_may_leave=False, market=market), security_log=log)
    except rc.RedactCheckRefused as refusal:
        assert log.said == [{"check": "redact", "code": refusal.code, "reason": refusal.reason, "call_id": "call_1"}]
        return refusal.reason
    assert log.said == []
    return None


def source(text):
    return {"source": f"{text} redact:order_summary.v1"}


@pytest.mark.parametrize("market", ["SA", "EG"])
@pytest.mark.parametrize("change", [
    {"role": "Sara Ali"}, {"data_class": NUMBER}, {"turn": 1024}, {"content_id": "Sara Ali"}, {"parents": ["Sara Ali"]},
    {"flags": ["pd_none", "Sara Ali"]}, {"flags": ["pd_none", "p" + NUMBER]},
    source("Sara (Ali)"), source("tool:" + "x" * 256),
    {"parents": ["d_1", "d_1"]}, {"parents": ["d_1", "d_2"]}, {"flags": ["pd_none", "late", "late"]},
    source("tool:x " + NUMBER), source("tool:x 0551:234:567"), source("tool:x 055 - 123 : 4567")], ids=str)
def test_the_gateway_keeps_an_item_with_a_bad_label_at_home(change, market):
    assert admit(cleared(), market) is None
    assert admit({**cleared(), **change}, market) == "pd_not_allowed"
