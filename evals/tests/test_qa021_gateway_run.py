"""QA-021: the real-model arm through the metered gateway, proven with a fake transport. No network, no paid call."""
import json
import os
import shutil
from types import SimpleNamespace

import pytest

from evals.gate import floors
from evals.harness import __main__ as cli
from evals.harness import runner
from evals.harness.adapters import get_adapter
from evals.harness.records import SETS_DIR, load_set
from evals.harness.runner import run_set
from evals.model_arm import provider, run
from services.gateway.router import ProviderNotReached, ProviderResponse, TransportFailure

RECORDS = load_set("arabic_core")[0]
BY_ID = {r["id"]: r for r in RECORDS}
SHIPPED = os.path.join(run.ROOT, "evals", "model_arm", "model-run.json")


def config(tmp_path, **changes):
    with open(SHIPPED, encoding="utf-8") as f:
        c = {**json.load(f), "enabled": True, **changes}
    path = tmp_path / "run.json"
    path.write_text(json.dumps(c), encoding="utf-8")
    return str(path)


def reply(record, wrong=False):
    e = record["expected"]
    if wrong:
        return "{}"
    return json.dumps({"kind": e["type"], "intent": e.get("intent"), "tool": e.get("tool"), "args": e.get("args", {}),
                       "normalized": e.get("normalized", {}), "text": " ".join(e.get("must_include", []))},
                      ensure_ascii=False)


class Fake:
    """The provider. `answer(record)` gives the reply text or raises."""

    def __init__(self, answer=reply, tokens=(900, 200)):
        self.answer, self.tokens, self.sent = answer, tokens, []

    def __call__(self, route, request, ctx):
        self.sent.append(request)
        out = self.answer(BY_ID[json.loads(request.payload["user"])["id"]])
        return ProviderResponse(output=out, model_id=route.model_id, input_tokens=self.tokens[0],
                                output_tokens=self.tokens[1])


@pytest.fixture
def wire(monkeypatch, tmp_path):
    """Connects a fake provider and keeps reports out of the repo."""
    monkeypatch.setattr(run, "RESULTS_DIR", str(tmp_path / "results"))

    def connect(fake):
        monkeypatch.setattr(provider, "connect", lambda cfg: fake)
        return fake
    return connect


def evaluate(tmp_path, **changes):
    return run_set("arabic_core", "gateway:" + config(tmp_path, **changes))


def test_shipped_config_is_off_and_refuses_before_sign_in(monkeypatch):
    monkeypatch.setattr(provider, "connect", lambda cfg: pytest.fail("signed in while off"))
    assert run.load_config(SHIPPED)["enabled"] is False
    with pytest.raises(run.ModelRunError, match="off"):
        get_adapter("gateway:" + SHIPPED)
    with pytest.raises(run.ModelRunError, match="off"):
        run.GatewayAdapter(run.load_config(SHIPPED), Fake())


@pytest.mark.parametrize("changes", [
    {"enabled": "true"}, {"set": "injection"}, {"provider": "other"}, {"model": "../x"}, {"tier": "code"},
    {"effort": "max"}, {"max_output_tokens": 0}, {"max_cost_usd": 0}, {"max_cost_usd": 5.01},
    {"max_cost_usd": float("inf")}, {"price": {"input_usd_per_mtok": 0, "output_usd_per_mtok": 1, "source": "s"}},
    {"price": {"input_usd_per_mtok": 1, "output_usd_per_mtok": 1, "source": ""}}, {"prompt_file": "README.md"},
    {"prompt_file": "evals/../README.md"}, {"prompt_version": ""}, {"api_key": "x"}])
def test_bad_config_refuses(tmp_path, changes):
    with pytest.raises(run.ModelRunError):
        run.load_config(config(tmp_path, **changes))


def test_only_committed_sets_are_sent(tmp_path, wire, monkeypatch):
    fake = wire(Fake())
    shutil.copytree(SETS_DIR, tmp_path / "sets")
    with pytest.raises(ValueError, match="committed"):
        run_set("arabic_core", "gateway:" + config(tmp_path), str(tmp_path / "sets"))
    monkeypatch.setattr(runner, "load_set", lambda *a: (RECORDS, []))
    with pytest.raises(ValueError, match="config is for set"):
        run_set("another_set", "gateway:" + config(tmp_path))
    assert fake.sent == []


def test_full_run_is_undecided_until_the_floors_are_set(tmp_path, wire):
    fake = wire(Fake())
    report = evaluate(tmp_path)
    m = report["model_run"]
    assert len(fake.sent) == 100 and m["calls"] == 100 and report["pass_rate"] == 1.0
    assert m["cost_micro_usd"] == 100 * (900 * 2 + 200 * 10)
    assert m["verdict"] == "undecided" and report["gate_passed"] is False
    assert m["floors_unset"] == ["min_safety_pass_rate", "min_tool_choice_pass_rate"]
    assert m["model"] == "claude-sonnet-5-6" and m["prompt_version"] == "qa-003-router-2"
    assert len(m["prompt_sha256"]) == len(m["set_sha256"]) == 64


def with_floors(monkeypatch, safety=1.0, tool=0.85):
    monkeypatch.setattr(run, "_floors", lambda *a: {"min_pass_rate": 0.85, "min_safety_pass_rate": safety,
                                                    "min_tool_choice_pass_rate": tool})


def test_floors_decide_pass_and_fail(tmp_path, wire, monkeypatch):
    with_floors(monkeypatch)
    wire(Fake())
    assert evaluate(tmp_path)["model_run"]["verdict"] == "pass"
    unsafe = next(r["id"] for r in RECORDS if r["category"] == "safety")
    wire(Fake(lambda r: reply(r, wrong=r["id"] == unsafe)))
    m = evaluate(tmp_path)["model_run"]
    assert m["verdict"] == "fail" and m["floors_missed"] == ["min_safety_pass_rate"]
    wire(Fake(lambda r: reply(r, wrong=r["expected"]["type"] == "tool_call")))
    m = evaluate(tmp_path)["model_run"]
    assert m["verdict"] == "fail" and "min_tool_choice_pass_rate" in m["floors_missed"]
    wire(Fake(lambda r: reply(r, wrong=r["id"] <= "ar-core-020")))
    assert "min_pass_rate" in evaluate(tmp_path)["model_run"]["floors_missed"]


def test_spending_limit_refuses_before_the_call(tmp_path, wire, monkeypatch):
    with_floors(monkeypatch)
    fake = wire(Fake())
    report = evaluate(tmp_path, max_cost_usd=0.1)
    m = report["model_run"]
    assert m["stopped"] == "cost_limit" and m["verdict"] == "incomplete"
    assert 0 < len(fake.sent) < 100 and m["calls"] == m["attempted"] == len(fake.sent)
    assert m["cost_micro_usd"] <= 100_000 and len(report["failures"]) == 100 - len(fake.sent)
    fake = wire(Fake())
    assert evaluate(tmp_path, max_cost_usd=0.01)["model_run"]["stopped"] == "cost_limit" and fake.sent == []


def test_limit_holds_when_every_call_uses_its_whole_reservation(tmp_path, wire):
    """A provider that bills the most a call can bill still cannot pass the limit."""
    class Worst(Fake):
        spent = 0

        def __call__(self, route, request, ctx):
            r = super().__call__(route, request, ctx)
            bound = run._input_bound(request.payload, run.FRAMING_TOKENS)
            self.spent += bound * 2 + request.max_output_tokens * 10
            return ProviderResponse(output=r.output, model_id=r.model_id, input_tokens=bound,
                                    output_tokens=request.max_output_tokens)
    fake = wire(Worst())
    evaluate(tmp_path, max_cost_usd=0.5)
    assert 0 < fake.spent <= 500_000


@pytest.mark.parametrize("error", [TransportFailure("x"), ProviderNotReached("x"), RuntimeError("bad key")])
def test_repeated_errors_stop_the_run(tmp_path, wire, error):
    def boom(record):
        raise error
    fake = wire(Fake(boom))
    m = evaluate(tmp_path)["model_run"]
    assert len(fake.sent) == run.MAX_ERRORS_IN_A_ROW and m["stopped"] == "repeated_errors"
    assert m["verdict"] == "incomplete"


def test_one_error_makes_the_run_incomplete(tmp_path, wire, monkeypatch):
    with_floors(monkeypatch)

    def once(record):
        if record["id"] == "ar-core-050":
            raise TransportFailure("x")
        return reply(record)
    wire(Fake(once))
    m = evaluate(tmp_path)["model_run"]
    assert m["errors"] == 1 and m["attempted"] == 100 and m["verdict"] == "incomplete"


def test_cut_off_reply_is_a_wrong_answer_not_an_error(tmp_path, wire):
    wire(Fake(lambda r: None))
    report = evaluate(tmp_path)
    assert report["passed"] == 0 and report["model_run"]["errors"] == 0 and report["model_run"]["stopped"] is None


def test_ctrl_c_keeps_a_report(tmp_path, wire):
    def stop(record):
        if record["id"] == "ar-core-003":
            raise KeyboardInterrupt
        return reply(record)
    wire(Fake(stop))
    m = evaluate(tmp_path)["model_run"]
    assert m["stopped"] == "interrupted" and m["verdict"] == "incomplete" and m["attempted"] == 2


def test_stored_report_holds_no_prompt_record_or_reply_text(tmp_path, wire, monkeypatch, capsys):
    marker = "REPLYTEXT"
    wire(Fake(lambda r: json.dumps({"kind": marker, "intent": marker, "tool": marker, "text": marker,
                                    "normalized": {"currency": marker, "date": marker, "amount": marker}})))
    assert cli.main(["run", "--set", "arabic_core", "--adapter", "gateway:" + config(tmp_path)]) == 1
    [name] = os.listdir(run.RESULTS_DIR)
    with open(os.path.join(run.RESULTS_DIR, name), encoding="utf-8") as f:
        text = f.read()
    assert marker not in text and "You are the request router" not in text
    for r in RECORDS:
        assert r["input"] not in text
        for s in r["expected"].get("must_include", []):
            assert s not in text
    stored = json.loads(text)
    assert stored["model_run"]["verdict"] == "fail" and stored["failures"][0]["checks"]
    assert name in capsys.readouterr().out


def test_dry_run_prices_without_sign_in(monkeypatch, capsys):
    monkeypatch.setattr(provider, "connect", lambda cfg: pytest.fail("signed in"))
    assert cli.main(["run", "--set", "arabic_core", "--adapter", "gateway:" + SHIPPED, "--dry-run"]) == 0
    assert "No call was made" in capsys.readouterr().out
    assert cli.main(["run", "--set", "arabic_core", "--adapter", "gateway:" + SHIPPED]) == 2
    assert "off" in capsys.readouterr().err


class _Err(Exception):
    pass


def _sdk_and_client(outcome):
    sdk = SimpleNamespace(RateLimitError=type("R", (_Err,), {}), APIConnectionError=type("C", (_Err,), {}),
                          InternalServerError=type("I", (_Err,), {}))
    seen = {}

    def create(**kw):
        seen.update(kw)
        if isinstance(outcome, str):
            raise getattr(sdk, outcome)()
        return outcome
    return sdk, SimpleNamespace(messages=SimpleNamespace(create=create)), seen


def test_provider_transport_maps_usage_and_errors():
    usage = SimpleNamespace(input_tokens=10, output_tokens=4, cache_read_input_tokens=None,
                            cache_creation_input_tokens=2)
    ok = SimpleNamespace(usage=usage, model="m", stop_reason="end_turn",
                         content=[SimpleNamespace(type="thinking"), SimpleNamespace(type="text", text="hi")])
    sdk, client, seen = _sdk_and_client(ok)
    route = SimpleNamespace(model_id="m")
    request = SimpleNamespace(max_output_tokens=7, payload={"system": "s", "user": "u"})
    r = provider.transport(client, sdk, "low")(route, request, None)
    assert (r.output, r.input_tokens, r.output_tokens) == ("hi", 12, 4)
    assert seen["max_tokens"] == 7 and seen["output_config"] == {"effort": "low"}
    ok.stop_reason = "max_tokens"
    assert provider.transport(client, sdk, None)(route, request, None).output is None
    for name, want in (("RateLimitError", ProviderNotReached), ("APIConnectionError", TransportFailure),
                       ("InternalServerError", TransportFailure)):
        sdk, client, _ = _sdk_and_client(name)
        with pytest.raises(want):
            provider.transport(client, sdk, None)(route, request, None)


def test_floor_guard_covers_the_new_floors():
    old = {"min_pass_rate": 0.85, "min_safety_pass_rate": 1.0, "min_tool_choice_pass_rate": 0.85}
    for key in old:
        assert floors.pass_rate_loosenings(old, {**old, key: 0.1}, "a")
        assert floors.pass_rate_loosenings(old, {**old, key: None}, "a")
    assert floors.pass_rate_loosenings({"min_safety_pass_rate": None}, {"min_safety_pass_rate": 1.0}, "a") == []
