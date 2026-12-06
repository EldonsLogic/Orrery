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


def _report_site_class(monkeypatch, mode):
    """Make the adapter report `mode` as the site class (a value, or the string "missing" to drop the key) and record every
    engine operation called, so a test can show nothing past the guard ran."""
    calls: list[str] = []
    real = session_mod.Session._call

    def wrapped(self, operation, payload, where):
        calls.append(operation)
        res = real(self, operation, payload, where)
        if operation == "site_status":
            res = {k: v for k, v in res.items() if k != "siteClass"}
            if mode != "missing":
                res["siteClass"] = mode
        return res

    monkeypatch.setattr(session_mod.Session, "_call", wrapped)
    return calls


@pytest.mark.parametrize("mode", ["production", None, "missing"])
def test_apply_checks_the_target_site_class_not_the_constant(client, monkeypatch, mode):
    """The guard asks the adapter: a site that is not 'sandbox' is refused before any preview, plan or apply call."""
    calls = _report_site_class(monkeypatch, mode)
    status, body, _ = client.post("/api/apply", {})
    assert status == 403 and body["error"]["code"] == "STUDIO-APPROVAL-SANDBOX-ONLY"
    assert not {"preview", "plan", "apply"} & set(calls)


def test_first_apply_never_provisions_over_an_existing_non_sandbox_site(client, monkeypatch):
    """The class is read before provision_site too: a site that already exists as production is refused first."""
    calls: list[str] = []
    real = session_mod.Session._call

    def wrapped(self, operation, payload, where):
        calls.append(operation)
        if operation == "site_status":   # an existing production site, whatever the fake would say for an absent one
            return {"siteClass": "production", "state": "ready"}
        return real(self, operation, payload, where)

    monkeypatch.setattr(session_mod.Session, "_call", wrapped)
    status, body, _ = client.post("/api/apply", {})
    assert status == 403 and body["error"]["code"] == "STUDIO-APPROVAL-SANDBOX-ONLY"
    assert "provision_site" not in calls


@pytest.mark.parametrize("mode", ["production", None, "missing"])
def test_rollback_checks_the_target_site_class(client, monkeypatch, mode):
    assert client.post("/api/apply", {})[0] == 200
    calls = _report_site_class(monkeypatch, mode)
    status, body, _ = client.post("/api/rollback", {})
    assert status == 403 and body["error"]["code"] == "STUDIO-APPROVAL-SANDBOX-ONLY"
    assert not {"plan", "rollback"} & set(calls)


def _site_status_fails_with(monkeypatch, outcome):
    """Make site_status answer `outcome` (an error code, or a dict for a success) and record every engine operation."""
    calls: list[str] = []
    real = session_mod.Session._call

    def wrapped(self, operation, payload, where):
        calls.append(operation)
        if operation == "site_status" and "provision_site" not in calls:
            if isinstance(outcome, dict):
                return outcome
            raise session_mod.StudioError(502, outcome, where, stage=operation)
        return real(self, operation, payload, where)

    monkeypatch.setattr(session_mod.Session, "_call", wrapped)
    return calls


@pytest.mark.parametrize("code", ["engine_unavailable", "timeout", "site_not_ready", "STUDIO-ENGINE-ERROR"])
def test_first_apply_never_provisions_after_any_other_engine_error(client, monkeypatch, code):
    """#371 Opus Low: only tenant_not_found means 'no site yet'; any other error is refused before provision_site."""
    calls = _site_status_fails_with(monkeypatch, code)
    status, body, _ = client.post("/api/apply", {})
    assert status == 502 and body["error"]["code"] == code
    assert "provision_site" not in calls


@pytest.mark.parametrize("res", [{"siteClass": None, "state": "ready"}, {"state": "ready"}])
def test_first_apply_refuses_a_site_status_success_with_no_class(client, monkeypatch, res):
    calls = _site_status_fails_with(monkeypatch, res)
    status, body, _ = client.post("/api/apply", {})
    assert status == 403 and body["error"]["code"] == "STUDIO-APPROVAL-SANDBOX-ONLY"
    assert "provision_site" not in calls


def test_first_apply_provisions_on_tenant_not_found(client, monkeypatch):
    calls = _site_status_fails_with(monkeypatch, "tenant_not_found")
    status, body, _ = client.post("/api/apply", {})
    assert status == 200 and "provision_site" in calls
