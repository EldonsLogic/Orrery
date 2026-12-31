"""BPL-039 slice 2: edit, incremental apply and a real rollback through the Studio session (synthetic fixture only)."""
import json
import re
import shutil
import subprocess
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


def test_an_inverse_that_changes_storage_gets_gate_approved(client, s):
    client.post("/api/apply", {})
    field = _field(s, "customer", "customer_name")
    assert field["required"] is True
    field["required"] = False  # optional forward; the inverse makes it required again
    s._touch()
    assert client.post("/api/compile")[1]["reversible"] is True
    assert client.post("/api/apply", {})[1]["ok"]
    assert client.get("/api/state")[1]["site"]["canRollback"] is True
    back = client.post("/api/rollback")[1]
    assert back["ok"] and back["approvalsGranted"] == ["gateApproved", "rollbackApproved"]


def test_a_longer_field_is_applied_and_never_offered_for_a_rollback(client, s):
    """Every step is reversible and one of its undo is not (engine-adapter.md 5.7): Studio says so before and after the apply."""
    client.post("/api/apply", {})
    _set_max_length(s, "customer", "customer_name", 200)
    comp = client.post("/api/compile")[1]
    assert comp["irreversibleCount"] == 0 and comp["reversible"] is False and comp["incremental"] is True
    assert client.post("/api/apply", {})[1]["ok"]
    assert client.get("/api/state")[1]["site"]["canRollback"] is False
    hash_before = client.get("/api/export")[1]["exportHash"]
    status, back, _ = client.post("/api/rollback")
    assert status == 409 and back["status"] == "rejected" and back["approvalsGranted"] == ["rollbackApproved"]
    assert back["error"]["code"] == "rollback_not_possible" and back["error"]["reasonCode"] == "irreversible_step"
    assert back["siteChanged"] is False and client.get("/api/export")[1]["exportHash"] == hash_before
    assert len(s.history) == 2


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
                "compile.reversible", "compile.notReversibleInitial", "compile.notReversibleSteps", "compile.notReversibleUndo", "compile.unchanged",
                "code.CMP-ART-010", "code.CMP-ART-011"):
        assert len(re.findall(r"'%s':" % re.escape(key), src)) == 2, key


def test_only_a_first_build_is_told_that_it_has_no_stored_undo():
    """A later change whose undo is not exact has an undo, and its own words."""
    src = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "r.incremental ? t('compile.notReversibleUndo') : t('compile.notReversibleInitial')" in src


def test_what_cannot_be_rolled_back_is_said_as_a_warning_whatever_the_cause():
    """Also when every step can be undone and only the way back loses something."""
    src = (STATIC / "app.js").read_text(encoding="utf-8")
    [style] = re.findall(r"el\('span', \{ class: ([^}]+), text: undo \}\)", src)
    assert style == "r.reversible ? 'hint' : 'err'"
    assert re.search(r"^\.err \{ color: var\(--color-danger\);", (STATIC / "app.css").read_text(encoding="utf-8"), re.M)


def test_the_words_for_two_plans_say_what_can_still_go_wrong():
    """engine-adapter.md 9.5: before the first yes, that the second plan can be refused and what stays then; and what it costs
    when the change goes last."""
    src = (STATIC / "i18n.js").read_text(encoding="utf-8")
    said = {"010": (("can still refuse the module change", "stays in that case, for good"), ("قد يرفض الموقع تغيير الوحدة", "يبقى التغيير الأول نهائيًا")),
            "011": (("the module change can no longer be rolled back",), ("لا يمكن التراجع عن تغيير الوحدة",))}
    for code, wanted in said.items():
        texts = re.findall(r"'code\.CMP-ART-%s': '([^']+)'," % code, src)
        assert len(texts) == 2
        for text, parts in zip(texts, wanted):
            assert all(part in text for part in parts), (code, text)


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
    assert app.count("refusal(r)") >= 3  # its definition, the rollback card and the refused plan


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
    assert "in a change of its own" in en and "في تغيير مستقل" in ar  # the person may have switched it on in this very change


def test_a_refused_rollback_names_the_role_the_entity_and_the_module(client, s, monkeypatch):
    """The words of `module_off` are filled from `moduleOff` of the refused step. No adapter gives it yet, so the answers are made here."""
    assert client.post("/api/apply", {})[1]["ok"]
    role = s.blueprint["roles"][0]
    client.put("/api/blueprint/entities/customer/labels", {"en": "Client", "ar": "عميل"})
    assert client.post("/api/apply", {})[1]["ok"]
    waits = [{"role": role["id"], "entity": "customer", "module": "crm"}, {"role": role["id"], "entity": "not_there", "module": "projects"}]
    real, refused = s._call, {"code": "plan_rejected", "stage": "inspect", "details": {"stepSeq": 2, "reasonCode": "module_off"}}

    def call(operation, payload, where):
        if operation == "plan":
            return {"verdict": "rejected", "steps": [{"seq": 1, "disposition": "ok"},
                                                     {"seq": 2, "disposition": "blocked", "reasonCode": "module_off", "moduleOff": waits}]}
        return {"status": "rejected", "error": refused} if operation == "rollback" else real(operation, payload, where)

    monkeypatch.setattr(s, "_call", call)
    answer = client.post("/api/rollback")[1]
    assert answer["ok"] is False and answer["error"]["reasonCode"] == "module_off"
    assert answer["error"]["moduleOff"] == [
        {"role": role["labels"], "entity": {"en": "Client", "ar": "عميل"}, "module": "crm"},
        {"role": role["labels"], "entity": {"en": "not_there", "ar": "not_there"}, "module": "projects"}]


@pytest.mark.skipif(shutil.which("node") is None, reason="node is needed to run the script")
@pytest.mark.parametrize("lang,module", [("en", "Sales pipeline"), ("ar", "مسار المبيعات")])
def test_the_words_of_a_refusal_have_no_braces_left(lang, module):
    """Runs `whyRefused` of app.js, with its own `tIn`, on what the session answers."""
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    parts = [re.search(r"\n  function %s\(.*?(?:\n  \}|\})(?=\n)" % name, app, re.S).group(0) for name in ("tIn", "t", "has", "loc", "whyRefused")]
    error = {"reasonCode": "module_off", "moduleOff": [
        {"role": {"en": "Sales rep", "ar": "مندوب مبيعات"}, "entity": {"en": "Client", "ar": "عميل"}, "module": "crm"}]}
    script = ("var window = {}; %s; var I18N = window.STUDIO_I18N, ui = {lang: %s}; %s\n"
              "process.stdout.write(JSON.stringify([whyRefused(%s), whyRefused({reasonCode: 'not_latest'}), whyRefused({reasonCode: 'module_off'}), whyRefused({})]))"
              % ((STATIC / "i18n.js").read_text(encoding="utf-8"), json.dumps(lang), "".join(parts), json.dumps(error)))
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout
    [[words], [plain], bare, none] = json.loads(out)
    assert module in words and error["moduleOff"][0]["entity"][lang] in words and error["moduleOff"][0]["role"][lang] in words
    assert "{" not in words + plain and bare == [] and none == []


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
