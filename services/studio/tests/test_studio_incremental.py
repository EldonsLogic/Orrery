"""BPL-039 slice 2: edit, incremental apply and a real rollback through the Studio session (synthetic fixture only)."""
import re

import pytest

from studio_testlib import STATIC


def _field(s, eid, fid):
    entity = next(e for e in s.blueprint["entities"] if e["id"] == eid)
    return next(f for f in entity["fields"] if f["id"] == fid)


def _set_max_length(s, eid, fid, value):
    """No Studio endpoint edits a field, so the test edits the working Blueprint the way an endpoint would."""
    _field(s, eid, fid)["maxLength"] = value
    s._touch()


@pytest.fixture
def s(server, client):
    return server[0].session


def test_first_apply_edit_incremental_apply_then_rollback_restores_the_base(client, s):
    first = client.post("/api/apply", {})[1]
    assert first["ok"] and first["incremental"] is False and s.last_applied_bp["meta"]["revision"] == 1
    base_hash = client.get("/api/export")[1]["exportHash"]
    status, body, _ = client.put("/api/blueprint/entities/customer/labels", {"en": "Client", "ar": "عميل"})
    assert status == 200 and body["blueprint"]["revision"] == 2
    comp = client.post("/api/compile")[1]
    assert comp["ok"] and comp["incremental"] and 0 < comp["stepCount"] < first["stepCount"]
    second = client.post("/api/apply", {})[1]
    assert second["ok"] and second["incremental"] is True and second["stepCount"] == comp["stepCount"]
    assert second["exportHashMatches"] and second["exportHashAfter"] != base_hash
    status, back, _ = client.post("/api/rollback")
    assert status == 200 and back["ok"] and back["siteChanged"] is True
    assert back["approvalsGranted"] == ["rollbackApproved"]  # label-only: no storage gate
    assert client.get("/api/export")[1]["exportHash"] == base_hash


def test_history_moves_back_after_a_rollback(client, s):
    client.post("/api/apply", {})
    initial = s.last_applied["artifactId"]
    client.put("/api/blueprint/entities/customer/labels", {"en": "Client", "ar": "عميل"})
    second = client.post("/api/apply", {})[1]
    assert second["ok"], second
    assert s.last_applied["artifactId"] != initial and len(s.history) == 2
    assert client.get("/api/state")[1]["site"]["historyDepth"] == 2
    assert client.post("/api/rollback")[1]["ok"]
    assert s.last_applied["artifactId"] == initial and len(s.history) == 1
    assert s.last_applied_bp["meta"]["revision"] == 1
    site = client.get("/api/state")[1]["site"]
    assert site["appliedArtifactId"] == initial and site["canRollback"] is False  # the initial build has no inverse


def test_a_narrowing_inverse_gets_gate_approved(client, s):
    client.post("/api/apply", {})
    _set_max_length(s, "customer", "customer_name", 200)  # widening forward; the inverse narrows back to 140
    assert client.post("/api/apply", {})[1]["ok"]
    back = client.post("/api/rollback")[1]
    assert back["ok"] and back["approvalsGranted"] == ["gateApproved", "rollbackApproved"]


def test_an_irreversible_change_is_flagged_and_its_rollback_is_refused_with_the_reason(client, s):
    client.post("/api/apply", {})
    _set_max_length(s, "customer", "customer_name", 20)
    comp = client.post("/api/compile")[1]
    flagged = [x for x in comp["steps"] if x["irreversibleReason"]]
    assert comp["irreversibleCount"] == 1 and flagged[0]["irreversibleReason"] == "length_reduction"
    assert client.post("/api/apply", {})[1]["ok"]
    hash_before = client.get("/api/export")[1]["exportHash"]
    status, back, _ = client.post("/api/rollback")
    assert status == 409 and back["status"] == "rejected"
    assert back["approvalsGranted"] == ["rollbackApproved"]  # refused before any storage gate is asked
    assert back["error"]["code"] == "rollback_not_possible" and back["error"]["reasonCode"] == "irreversible_step"
    assert back["siteChanged"] is False and client.get("/api/export")[1]["exportHash"] == hash_before
    assert len(s.history) == 2


def test_compile_gives_one_artifact_level_reversible_answer(client, s):
    initial = client.post("/api/compile")[1]
    assert initial["reversible"] is False and initial["unchanged"] is False  # an initial build has no inverse
    client.post("/api/apply", {})
    client.put("/api/blueprint/entities/customer/labels", {"en": "Client", "ar": "عميل"})
    assert client.post("/api/compile")[1]["reversible"] is True
    _set_max_length(s, "customer", "customer_name", 20)  # one irreversible step blocks the whole artifact
    comp = client.post("/api/compile")[1]
    assert comp["irreversibleCount"] == 1 and comp["reversible"] is False
    assert client.post("/api/apply", {})[1]["ok"]
    assert client.get("/api/state")[1]["site"]["canRollback"] is False


def test_no_edit_since_the_last_apply_is_reported_and_apply_refuses(client, s):
    client.post("/api/apply", {})
    assert client.post("/api/compile")[1]["unchanged"] is True
    status, body, _ = client.post("/api/apply", {})
    assert status == 409 and body["error"]["code"] == "STUDIO-NO-CHANGES"
    client.put("/api/blueprint/entities/customer/labels", {"en": "Client", "ar": "عميل"})
    assert client.post("/api/apply", {})[1]["ok"]
    assert client.post("/api/rollback")[1]["ok"]
    again = client.post("/api/compile")[1]  # the working Blueprint still holds the edit the site no longer has
    assert again["unchanged"] is False and again["incremental"] is True


def test_new_ui_strings_exist_in_both_languages():
    src = (STATIC / "i18n.js").read_text(encoding="utf-8")
    for key in ("compile.incremental", "steps.irreversible", "apply.history", "apply.kind", "apply.incremental", "apply.full", "steps.reversible", "apply.rolledBack", "reason.irreversible_step",
                "reason.length_reduction", "reason.type_change", "reason.link_target_change", "reason.precision_reduction",
                "reason.no_inverse", "reason.not_latest", "code.rollback_not_possible", "code.STUDIO-NO-CHANGES",
                "compile.reversible", "compile.notReversibleInitial", "compile.notReversibleSteps", "compile.unchanged"):
        assert len(re.findall(r"'%s':" % re.escape(key), src)) == 2, key


def _answers(s, monkeypatch, operation, change):
    """The engine answers `operation` with `change(result)`; every other call runs as it is."""
    real = s.harness.call

    def call(op, ctx, payload):
        resp = real(op, ctx, payload)
        return {**resp, "result": change(resp["result"])} if op == operation else resp
    monkeypatch.setattr(s.harness, "call", call)


def _refused_undo(fields, actual):
    return lambda res: {"status": "rejected", "artifactId": res["artifactId"], "stages": [], "steps": [], "postConditions": [],
                        "error": {"code": "rollback_not_possible", "stage": "prepare", "details": {
                            "reasonCode": "undo_incomplete", "fields": fields, "actual": actual}}}


def test_an_undo_that_would_leave_something_names_what_would_stay(client, s, monkeypatch):
    client.post("/api/apply", {})
    client.put("/api/blueprint/entities/customer/labels", {"en": "Client", "ar": "عميل"})
    client.post("/api/apply", {})
    _answers(s, monkeypatch, "rollback", _refused_undo(["/roles/viewer", "/locations/annex"], 40))
    out = client.post("/api/rollback")[1]
    assert out["ok"] is False and out["status"] == "rejected"
    assert out["error"]["reasonCode"] == "undo_incomplete"
    assert out["error"]["left"] == ["/roles/viewer", "/locations/annex"] and out["error"]["leftCount"] == 40
    assert len(s.history) == 2  # still on the change


@pytest.mark.parametrize("fields, actual", [(None, None), ("/roles/viewer", True), ([1, None, {}], -1), ([], "3")])
def test_a_list_of_what_stays_in_another_shape_is_left_out(client, s, monkeypatch, fields, actual):
    client.post("/api/apply", {})
    _answers(s, monkeypatch, "rollback", _refused_undo(fields, actual))
    err = client.post("/api/rollback")[1]["error"]
    assert err["reasonCode"] == "undo_incomplete" and err["left"] == [] and err["leftCount"] == 0


def _swap_workflow(s):
    flow = next(w for w in s.blueprint["workflows"])
    old = flow["id"]
    flow["id"] = old + "_two"
    for e in s.blueprint["entities"]:
        if e.get("workflow") == old:
            e["workflow"] = flow["id"]
    s._touch()
    return old


def _refuse_plan(s, monkeypatch, kind, reason="definition_conflict"):
    """Preview and plan refuse the change; the plan blocks the steps of `kind`."""
    real = s.harness.call

    def call(op, ctx, payload):
        resp = real(op, ctx, payload)
        if op == "preview":
            return {**resp, "result": {**resp["result"], "verdict": "rejected"}}
        if op == "plan" and resp.get("ok"):
            kinds = {x["seq"]: x["kind"] for x in payload["artifact"]["steps"]}
            steps = [{**x, "disposition": "blocked", "reasonCode": reason} if kinds[x["seq"]].startswith(kind) else x
                     for x in resp["result"]["steps"]]
            return {**resp, "result": {**resp["result"], "verdict": "rejected", "steps": steps}}
        return resp
    monkeypatch.setattr(s.harness, "call", call)


def test_an_approval_rule_replaced_in_one_change_says_to_use_two(client, s, monkeypatch):
    client.post("/api/apply", {})
    old = _swap_workflow(s)
    _refuse_plan(s, monkeypatch, "workflow.")
    status, body, _ = client.post("/api/apply", {})
    assert status == 409 and body["error"]["code"] == "STUDIO-PREVIEW-REJECTED"
    assert body["error"]["reasonCode"] == "workflow_replaced" and body["error"]["left"] == ["/workflows/" + old]


def test_another_refusal_does_not_speak_of_an_approval_rule(client, s, monkeypatch):
    client.post("/api/apply", {})
    client.put("/api/blueprint/entities/customer/labels", {"en": "Client", "ar": "عميل"})
    _refuse_plan(s, monkeypatch, "entity.")  # nothing replaced
    assert "reasonCode" not in client.post("/api/apply", {})[1]["error"]
    _swap_workflow(s)                        # replaced, but the engine refused something else
    assert "reasonCode" not in client.post("/api/apply", {})[1]["error"]


def test_a_workflow_refused_for_another_reason_keeps_the_general_words(client, s, monkeypatch):
    client.post("/api/apply", {})
    _swap_workflow(s)
    _refuse_plan(s, monkeypatch, "workflow.", "protected_subject")
    assert "reasonCode" not in client.post("/api/apply", {})[1]["error"]


def test_the_screen_shows_what_stays_and_both_refusals_have_words():
    src, app = ((STATIC / f).read_text(encoding="utf-8") for f in ("i18n.js", "app.js"))
    for key in ("reason.undo_incomplete", "reason.workflow_replaced", "apply.left", "apply.leftMore", "apply.leftAll"):
        assert len(re.findall(r"'%s':" % re.escape(key), src)) == 2, key
    assert app.count("whyRefused(r)") >= 2  # the rollback card and the refused plan
