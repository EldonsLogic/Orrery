"""Studio grants approvals itself with synthetic ids; that is allowed in sandbox only (Q-79, ADR-0048, ADR-0049)."""
import pytest

from services.studio import session as session_mod


@pytest.mark.parametrize("target", ["production", "staging", "", "Sandbox"])
def test_apply_refuses_a_non_sandbox_target(client, monkeypatch, target):
    monkeypatch.setattr(session_mod, "ENVIRONMENT", target)
    status, body, _ = client.post("/api/apply", {})
    assert status == 403 and body["error"]["code"] == "STUDIO-APPROVAL-SANDBOX-ONLY"
    monkeypatch.setattr(session_mod, "ENVIRONMENT", "sandbox")
    assert client.get("/api/export")[1] == {"ok": True, "provisioned": False}  # nothing was applied or provisioned


def test_rollback_refuses_a_non_sandbox_target(client, monkeypatch):
    assert client.post("/api/apply", {})[0] == 200
    monkeypatch.setattr(session_mod, "ENVIRONMENT", "production")
    status, body, _ = client.post("/api/rollback", {})
    assert status == 403 and body["error"]["code"] == "STUDIO-APPROVAL-SANDBOX-ONLY"


def test_sandbox_still_applies(client):
    status, body, _ = client.post("/api/apply", {})
    assert status == 200 and body["ok"] is True
