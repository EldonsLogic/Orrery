"""BPL-017: before a person approves a request they are told everything the factory would refuse (Eldon on PR 921, item 56).
The real store and the real drafter; the list and the drafter must agree, because they run the same checks."""
import json
import threading

import pytest

import test_drafting as T
from component_request import RequestError
from component_request import codes as C
from factory import approval, foresee
from factory import drafting as D
from factory.labels import LABELS
from test_drafting import CR, env  # noqa: F401  (a fixture)

RID, NOW = CR.RID, T.NOW


def in_review(description=T.REQ["description"], edit=None, ref=None, cid=T.REQ["component_id"], **kw):
    """A request in review, in a store that runs the real check. -> (store, record id)"""
    d = T.bpl016_draft(T.req(description=description, component_id=cid))
    g = CR.gap(ref=ref) if ref else CR.gap()
    if ref:
        d["manifest"]["provides"][0]["artifacts"][0]["ref"] = ref
        for f in d["spec"]["fields"]:
            f["entity"] = ref
    if edit:
        edit(d)
    s = CR.build(d, warnings=foresee.warnings, **kw)[0]
    rid = CR.ask(s, g, CR.T0)["request"]["id"]
    if s.get(rid)["status"] == "needs_human_classification":
        s.attest_risk_class(rid, CR.Actor("human", "attester-1", ("component_reviewer",), True), "plain", CR.T0)
    s.draft(rid, CR.T1, CR.AGENT)
    if s.get(rid)["status"] == "needs_human_classification":
        s.attest_risk_class(rid, CR.Actor("human", "attester-1", ("component_reviewer",), True), "plain", CR.T1)
    s.submit_for_review(rid, CR.T2, CR.CLERK)
    return s, rid


def approve(s, rid):
    seen = s.warnings(rid)["seen"]
    s.approve(rid, CR.SECOND, CR.T3, seen=seen)
    s.approve(rid, CR.REVIEWER, CR.T3, seen=seen)


def found(s, rid, part="component"):
    return {(i["code"], i["reason"]): i for i in s.warnings(rid)["items"] if i["part"] == part}


def test_a_request_the_factory_drafts_has_no_warning(env):
    s, rid = in_review()
    assert s.warnings(rid)["items"] == []
    s.approve(rid, CR.SECOND, CR.T3)
    s.approve(rid, CR.REVIEWER, CR.T3)
    e = env(source=s)
    assert e[0].draft(rid, NOW).status == "drafted"


CASES = {
    "word": (dict(description="A checklist each user fills in during a field visit."), "FDR-003", "new_draft", ["user"]),
    "words": (dict(description="A checklist of the price for each role at a visit."), "FDR-003", "new_draft", ["price", "role"]),
    "engine": (dict(description="A checklist kept in ERPNext for field visits."), "FDR-003", "new_draft", []),
    "short-need": (dict(ref="v"), "FDR-001", "engineer", []),
    "attested-need": (dict(ref="site_visit"), "FDR-004", "engineer", []),
    "id-in-use": (dict(cid="sales.visit_checklist"), "FDR-014", "new_draft", []),
}


@pytest.mark.parametrize("case", CASES)
def test_the_warning_names_what_the_drafter_then_refuses(env, tmp_path, case):
    kw, code, way, hits = CASES[case]
    s, rid = in_review(**kw)
    with pytest.raises(RequestError) as e:
        s.approve(rid, CR.SECOND, CR.T3)
    assert e.value.code == C.WARNING_NOT_SEEN
    items = [i for i in s.warnings(rid)["items"] if i["part"] == "component" and i["code"] == code]
    assert len(items) == 1 and items[0]["way_out"] == way and set(hits) <= set(items[0]["hits"])
    if way == "engineer":                                                           # then no part of it is helped by a new draft
        assert {i["way_out"] for i in s.warnings(rid)["items"]} == {"engineer"}
    approve(s, rid)
    drafter, _, sent, _ = env(source=s)
    out = drafter.draft(rid, NOW)
    assert (out.status, sent) == ("refused", []) and T.empty(tmp_path)
    assert (out.code, out.reason) == next(iter(found(s, rid)))                      # the drafter stops at the first of the list


def test_every_problem_is_told_not_only_the_first():
    s, rid = in_review("A checklist each user fills in, kept in ERPNext.", cid="sales.visit_checklist")
    assert list(found(s, rid)) == [("FDR-003", D.ENGINE_NAMED),
                                   ("FDR-003", "route_to_human"), ("FDR-014", "reserved_or_existing_component_id")]


def test_the_tests_and_translations_have_their_own_warnings(env):
    def attested(d):
        d["spec"]["fields"].append({"entity": "visit_checklist", "name": "done_count", "type": "integer", "required": False})
    s, rid = in_review(edit=attested)
    assert found(s, rid) == {}                                                      # the component itself can be drafted
    (key, item), = found(s, rid, "tests").items()
    assert key == ("FGN-003", "route_to_human") and item["way_out"] == "new_draft"
    approve(s, rid)
    drafter = env(source=s)[0]
    out = drafter.draft_tests(rid, NOW)
    assert (out.code, out.reason) == key


def test_a_library_that_covers_the_need_or_cannot_be_read_is_told(tmp_path, monkeypatch):
    s, rid = in_review()
    for folder in ("components", "services/blueprint/library"):
        f = tmp_path / "repo" / folder / "o" / "manifest.json"
        f.parent.mkdir(parents=True)
        f.write_text(json.dumps({"id": "zeta.o", "provides": []}), encoding="utf-8")
    monkeypatch.setattr(approval, "REPO", tmp_path / "repo")
    assert s.warnings(rid)["items"] == []
    f.write_text(json.dumps({"id": "field.visits", "provides": [{"capability": "field.visits", "artifacts": [
        {"type": "entity", "ref": "visit_checklist"}]}]}), encoding="utf-8")
    (item,) = s.warnings(rid)["items"]
    assert (item["code"], item["hits"], item["way_out"]) == ("FDR-019", ["field.visits"], "use_library")
    count = {"entity": "visit_checklist", "name": "done_count", "type": "integer", "required": False}
    other, rid2 = in_review(edit=lambda d: d["spec"]["fields"].append(count))       # the library does not make the need a dead end
    assert [(i["code"], i["way_out"]) for i in other.warnings(rid2)["items"]] == [("FDR-019", "use_library"), ("FGN-003", "new_draft")]
    f.write_text("{", encoding="utf-8")
    items = s.warnings(rid)["items"]
    assert [(i["code"], i["way_out"]) for i in items] == [("FDR-020", "operator")]


@pytest.mark.parametrize("body", ["{", "[]", "{}", '{"id": 7}', '{"id": "zeta.x", "provides": 5}', '{"id": "zeta.x", "provides": [{}]}',
                                  '{"id": "zeta.x", "provides": [{"capability": 7, "artifacts": []}]}', "[" * 100_000],
                         ids=["not-json", "not-an-object", "no-id", "id-not-text", "provides-not-a-list", "no-capability",
                              "capability-not-text", "too-deep"])
def test_a_component_manifest_that_cannot_be_read_is_told_and_does_not_change_the_other_ways_out(tmp_path, monkeypatch, body):
    for folder in ("components", "services/blueprint/library"):
        (tmp_path / folder / "other").mkdir(parents=True)
        (tmp_path / folder / "other" / "manifest.json").write_text('{"id": "zeta.other", "provides": []}', encoding="utf-8")
    monkeypatch.setattr(approval, "REPO", tmp_path)
    count = {"entity": "visit_checklist", "name": "guest_count", "type": "integer", "required": False}
    s, rid = in_review(edit=lambda d: d["spec"]["fields"].append(count))
    before = [(i["part"], i["code"], i["way_out"]) for i in s.warnings(rid)["items"]]
    assert before == [("tests", "FGN-003", "new_draft")]
    (tmp_path / "components" / "other" / "manifest.json").write_text(body, encoding="utf-8")
    assert [(i["part"], i["code"], i["way_out"]) for i in s.warnings(rid)["items"]] == [("component", "FDR-020", "operator"), *before]
    with pytest.raises(approval.Refused) as e:                                  # the drafter's own check says the same
        D.check_request(D.request_of(s.get(rid)))
    assert (e.value.code, e.value.reason) == ("FDR-020", "library_unreadable")


def test_the_words_used_to_find_what_no_draft_can_change_are_never_refused_themselves():
    assert foresee._of_request({**T.REQ, **foresee._PLAIN}) == []


def test_a_warning_says_what_is_wrong_and_the_way_out_in_both_languages():
    s, rid = in_review("A checklist each user fills in during a field visit.")
    item = found(s, rid)[("FDR-003", "route_to_human")]
    for lang in ("en", "ar"):
        assert item["labels"][lang] == f"{LABELS[lang]['warning.FDR-003']} {LABELS[lang]['way.new_draft']}"
    codes = {k.split(".")[1] for k in LABELS["en"] if k.startswith("warning.")}
    assert codes == {"FDR-001", "FDR-002", "FDR-003", "FDR-004", "FDR-011", "FDR-012", "FDR-014", "FDR-019", "FDR-020",
                     "FGN-001", "FGN-002", "FGN-003", "FGN-014"}


def test_an_approval_that_was_taken_back_drafts_nothing_and_says_so(env, tmp_path):
    s = T.store()
    T.approve(s)
    s.withdraw(RID, CR.REVIEWER, CR.LATE, "mistake")
    drafter, _, sent, _ = env(source=s)
    out = drafter.draft(RID, NOW)
    assert (out.code, out.reason, sent) == (D.NOT_APPROVED, "status_withdrawn", []) and T.empty(tmp_path)
    assert out.labels["en"] == LABELS["en"]["reason.FDR-017.status_withdrawn"]


def test_an_approval_taken_back_during_the_model_call_keeps_no_draft(env, tmp_path):
    s = T.store()

    def wrap(reply):
        s.withdraw(RID, CR.REVIEWER, CR.LATE, "mistake")
        return reply
    out = T.go(env(source=s, wrap=wrap)[0])
    assert (out.status, out.reason) == ("refused", "status_withdrawn") and T.empty(tmp_path)


def test_a_withdrawal_reaches_the_factory_while_another_request_waits_for_the_model(env, tmp_path):
    s = T.store()
    T.approve(s)
    note = CR.gap(ref="visit_note")
    CR.ask(s, note, CR.T3)
    asked, answer = threading.Event(), threading.Event()

    class Slow:
        def draft(self, brief):
            asked.set()
            answer.wait(10)
    s._drafter = Slow()
    other = threading.Thread(target=s.draft, args=("CR-" + note["request_key"], CR.T3, CR.AGENT), daemon=True)
    other.start()
    stop = threading.Thread(target=s.withdraw, args=(RID, CR.REVIEWER, CR.LATE, "mistake"), daemon=True)
    try:
        assert asked.wait(2)
        stop.start()
        stop.join(2)
        assert not stop.is_alive() and other.is_alive()
        out = env(source=s)[0].draft(RID, NOW)
        assert (out.code, out.reason) == (D.NOT_APPROVED, "status_withdrawn") and T.empty(tmp_path)
    finally:
        answer.set()
        other.join(2)


def test_the_approved_copy_put_back_after_a_withdrawal_is_not_drafted(env, tmp_path):
    s = T.store()
    T.approve(s)
    old = s.get(RID)
    s.withdraw(RID, CR.REVIEWER, CR.LATE, "mistake")
    s._records[RID] = old
    out = env(source=s)[0].draft(RID, NOW)
    assert (out.code, out.reason) == (D.SEAL_INVALID, "older_copy_put_back") and T.empty(tmp_path)
    assert out.labels["en"] == LABELS["en"]["reason.FDR-018.older_copy_put_back"]
