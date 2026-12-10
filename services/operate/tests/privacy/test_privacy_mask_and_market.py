"""OPR-026: identifier masking and the market gate (ADR-0076 item 11)."""
import pytest

from privacy import policy as P
from privacy.gate import MarketRefused, PrivacyModelPort, check_market, mask_request
from privacy.mask import mask
from runtime import DataItem, ModelRequest, Step, ToolCall


@pytest.mark.parametrize("text, want", [
    ("mail a.b@example.com now", "mail [pd:email] now"),
    ("call +971 50 123 4567", "call [pd:phone]"),
    ("iqama ٢٣٤٥٦٧٨٩٠١ ok", "iqama [pd:number] ok"),
    ("iqama ۲۳۴۵۶۷۸۹۰۱", "iqama [pd:number]"),
    ("IBAN SA03 8000 0000 6080 1016 7519", "IBAN [pd:iban]"),
    ("card 4111-1111-1111-1111", "card [pd:number]"),
    ("id 1990-01-01234567", "id [pd:number]"),
    ("due 2026-12-07, 2026-12-08 at 12:30", "due 2026-12-07, 2026-12-08 at 12:30"),
    ("total 1,250.00 SAR, order SO-1042", "total 1,250.00 SAR, order SO-1042"),
])
def test_mask_shapes(text, want):
    assert mask(text) == want


def test_mask_non_text_gives_empty():
    assert mask(None) == "" and mask(12345678) == ""


@pytest.mark.parametrize("market, reason", [("EG", "market_not_approved"), (None, "market_unknown"),
                                            ("", "market_unknown"), ("eg", "market_unknown"), ("XX", "market_unknown")])
def test_market_refused(market, reason):
    with pytest.raises(MarketRefused) as e:
        check_market(market)
    assert e.value.reason == reason


@pytest.mark.parametrize("market", ["SA", "AE", "QA"])
def test_other_markets_pass_to_the_gateway_policy(market):
    check_market(market)


def test_egypt_opens_only_with_a_recorded_approval(monkeypatch):
    monkeypatch.setattr(P, "MARKET_APPROVALS", {"EG": "approval reference"})
    check_market("EG")


class Rec:
    model_id = "fake"

    def __init__(self):
        self.requests = []

    def complete(self, req):
        self.requests.append(req)
        return "reply"


def _req():
    obs = "error: conflict retryable=false {\"contact\":\"x@y.co\"}"
    return ModelRequest(instructions="SYS", user_turn="my phone is +966 55 123 4567",
                        steps=(Step("asked +201001234567", ((ToolCall("c0", "t.get", {}), obs),)),),
                        data=(DataItem("d1", "tool:t.get", "{\"nid\":\"29001011234567\"}", "sha256:x", ("truncated",)),),
                        tools=(), tainted=True)


def test_mask_request_covers_turn_steps_observations_and_data():
    r = mask_request(_req())
    blob = repr(r)
    for planted in ("123 4567", "x@y.co", "1001234567", "29001011234567"):
        assert planted not in blob
    assert r.data[0].flags == ("truncated", "pd", "pd_masked") and r.data[0].content_hash != "sha256:x"
    assert r.instructions == "SYS"


def test_egypt_tenant_never_reaches_the_model():
    inner = Rec()
    with pytest.raises(MarketRefused):
        PrivacyModelPort(inner, "EG").complete(_req())
    with pytest.raises(MarketRefused):
        PrivacyModelPort(inner, None).complete(_req())
    assert inner.requests == []


def test_allowed_market_gets_the_masked_request_only():
    inner = Rec()
    assert PrivacyModelPort(inner, "QA").complete(_req()) == "reply"
    assert "123 4567" not in repr(inner.requests[0]) and inner.requests[0].data[0].flags[-2:] == ("pd", "pd_masked")
