"""Studio names the artifact form it wants (ERP-046, ADR-0106): schema 0.3.0, each component with its certification level, sent
with contract 0.3. What a person sees on the screen is the same as before, apart from the technical number of a plan."""
import pytest

from adapter.fake import FakeAdapter
from adapter.harness import FakeHarness
from services.studio import session


class TwoForms(FakeAdapter):
    """Lists what the engine adapter lists today."""
    contract_versions, artifact_schemas = ["0.1.3", "0.3.0"], ["0.1.0", "0.3.0"]


@pytest.fixture
def s(server, client):
    return server[0].session


def _options(s):
    entity = next(e for e in s.blueprint["entities"] if e["id"] == "supplier")
    return next(f for f in entity["fields"] if f["id"] == "supplier_type")["options"]


def _calls(s, monkeypatch):
    seen, real = [], s.harness.call

    def call(op, ctx, payload):
        seen.append((op, ctx["contractVersion"], payload.get("artifact") or payload.get("forwardArtifact")))
        return real(op, ctx, payload)
    monkeypatch.setattr(s.harness, "call", call)
    return seen


def test_every_artifact_studio_sends_is_bound_and_travels_with_its_own_contract_version(client, s, monkeypatch):
    seen = _calls(s, monkeypatch)
    assert client.post("/api/apply", {})[1]["ok"]
    client.put("/api/blueprint/entities/customer/labels", {"en": "Client", "ar": "عميل"})
    assert client.post("/api/apply", {})[1]["ok"] and client.post("/api/rollback")[1]["ok"]
    sent = [(op, version, a) for op, version, a in seen if a]
    assert {op for op, _, _ in sent} == {"preview", "plan", "apply", "rollback"}
    for op, version, a in sent:
        for part in filter(None, (a, a["inverse"])):
            assert part["artifactSchema"] == "0.3.0" and version == "0.3.0", op
            assert all(c["certificationLevel"] in ("tested", "reviewed", "certified", "regulated") and c["manifestDigest"].startswith("sha256:") for c in part["components"])


@pytest.mark.parametrize("change", ["one_removed", "one_added"])
def test_a_change_of_a_choice_list_reaches_an_adapter_with_the_two_forms_of_the_engine_adapter(client, s, monkeypatch, change):
    monkeypatch.setattr(s, "harness", FakeHarness(TwoForms()))
    assert client.post("/api/apply", {})[1]["ok"]
    before = client.get("/api/export")[1]["exportHash"]
    if change == "one_removed":
        _options(s).pop(1)
    else:
        _options(s).insert(0, {"value": "agent", "labels": {"ar": "وكيل", "en": "Agent"}})
    s._touch()
    status, out, _ = client.post("/api/apply", {})
    assert status == 200 and out["ok"] and out["exportHashMatches"], out
    assert client.post("/api/rollback")[1]["ok"] and client.get("/api/export")[1]["exportHash"] == before


def test_the_plan_on_the_screen_is_the_one_from_before_apart_from_its_number(client, s, monkeypatch):
    def shown():
        return {k: v for k, v in client.post("/api/compile")[1].items() if k != "artifactId"}
    real, plans = session.compile_blueprint, []

    def without_the_form(*args, **kw):
        return real(*args, **{k: v for k, v in kw.items() if k != "artifact_schemas"})
    for edit in (lambda: None, lambda: (client.post("/api/apply", {}), client.put(
            "/api/blueprint/entities/customer/labels", {"en": "Client", "ar": "عميل"}))):
        edit()
        now = shown()
        with monkeypatch.context() as patch:
            patch.setattr(session, "compile_blueprint", without_the_form)
            assert now["ok"] and now == shown()
        plans.append(now["stepCount"])
    assert plans[0] > plans[1] > 0


def test_an_adapter_without_the_form_is_refused_and_nothing_is_applied(client, s, monkeypatch):
    class Older(FakeAdapter):
        contract_versions, artifact_schemas = ["0.1.3"], ["0.1.0"]
    monkeypatch.setattr(s, "harness", FakeHarness(Older()))
    status, out, _ = client.post("/api/apply", {})
    assert status == 502 and out["error"]["code"] == "unsupported_contract_version" and s.last_applied is None
