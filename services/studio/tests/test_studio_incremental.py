"""BPL-039 slice 2: edit, incremental apply and a real rollback through the Studio session (synthetic fixture only)."""
import re
from pathlib import Path

import pytest

from studio_testlib import STATIC
from services.studio import session

COMPILER_MODULES = Path(session.__file__).resolve().parents[1] / "blueprint/compiler/modules.py"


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


def test_every_reason_of_a_module_change_that_cannot_be_undone_has_words():
    """The table of reasons in app.js looks up `reason.<code>`; the codes come from the compiler."""
    codes = set(re.findall(r'"(module_[a-z_]+_change)"', COMPILER_MODULES.read_text(encoding="utf-8")))
    assert codes == {"module_component_change", "module_concept_change", "module_stage_kind_change", "module_status_change"}
    src = (STATIC / "i18n.js").read_text(encoding="utf-8")
    for code in codes:
        en, ar = re.findall(r"'reason\.%s': '([^']+)'," % code, src)
        assert re.search("[\u0621-\u064a]", ar) and not re.search("[\u0621-\u064a]", en), code
        for text in (en, ar):  # what changed, why it cannot be undone exactly, what the owner can do
            assert len(re.findall(r"[.](?: |$)", text)) == 3, (code, text)
            assert not re.search("frappe|erpnext|doctype|engine", text, re.I), code


def test_the_refusal_because_a_module_is_off_names_role_entity_module_and_both_ways_out():
    """engine-adapter.md 5.6.6: the parameters are those of `moduleOff` in the plan."""
    en, ar = re.findall(r"'reason\.module_off': '([^']+)',", (STATIC / "i18n.js").read_text(encoding="utf-8"))
    for text in (en, ar):
        assert set(re.findall(r"\{(\w+)\}", text)) == {"role", "entity", "module"}
    assert "Switch the module on" in en and "take away" in en and "nothing was changed" in en


def test_a_change_is_compiled_with_the_mapping_its_base_was_applied_with(client, s, monkeypatch):
    """engine-mapping.md rule 11: the compiler cannot tell where the base mapping comes from, so the caller gives it."""
    seen = []
    real = session.compile_blueprint
    monkeypatch.setattr(session, "compile_blueprint", lambda *a, **kw: seen.append((a[2], kw)) or real(*a, **kw))
    assert client.post("/api/apply", {})[1]["ok"]
    assert seen and all(kw["base"] is None and kw["base_mapping"] is None for _, kw in seen)
    applied_with = seen[-1][0]  # the engine form, the one that reached the site
    seen.clear()
    client.put("/api/blueprint/entities/customer/labels", {"en": "Client", "ar": "عميل"})
    assert client.post("/api/apply", {})[1]["ok"]
    assert seen and all(kw["base"] is not None for _, kw in seen) and seen[-1][1]["base_mapping"] == applied_with
