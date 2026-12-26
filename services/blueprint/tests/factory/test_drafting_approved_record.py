"""BPL-017 slice 2: the factory drafts only from a sealed, human-approved BPL-016 record (Q-424). Tests written first.
Records come from the real BPL-016 pipeline. `CR.forge` writes to its store: `reseal=True` is a writer who holds the key."""
import copy
import inspect
import json
import os
import shutil

import pytest

import test_drafting as T
from test_drafting import CR, D, NOW, PRINCIPAL, env, go, store  # noqa: F401  (env is a fixture; sets the import paths)

from component_request import Actor, ComponentRequests, RequestError  # noqa: E402
from component_request import codes as C  # noqa: E402

RID = CR.RID


def refused(env_out, out, code, reason, tmp_path):
    """Refused for the named cause, before any model call, with one audit record and nothing on disk."""
    _, port, sent, audit = env_out
    assert (out.status, out.code, out.reason) == ("refused", code, reason)
    assert sent == [] and port.reservations == [] and T.empty(tmp_path)
    assert len(audit) == 1 and (audit[0]["status"], audit[0]["code"]) == ("refused", code)
    assert audit[0]["approved_record"] is None and out.draft_dir is None
    return audit[0]


def at_status(status):
    """A record the real pipeline left in `status`."""
    s = store()
    CR.ask(s, CR.gap(), CR.T0)
    if status == "requested":
        return s
    s.draft(RID, CR.T1, CR.AGENT)
    if status == "drafted":
        return s
    s.submit_for_review(RID, CR.T2, CR.CLERK)
    if status != "in_review":
        s.reject(RID, CR.REVIEWER, CR.T3, "quality")
    if status == "reopened":
        s.reopen(RID, CR.REVIEWER, CR.T3)
    return s


# ---- the one that is accepted ---------------------------------------------------------------------------------------
def test_the_approved_sealed_record_is_drafted_and_traced(env, tmp_path):
    s = store()
    T.approve(s)
    before = s.get(RID)
    e = env(source=s)
    out = e[0].draft(RID, NOW)
    assert out.status == "drafted", (out.code, out.reason)
    want = {"id": RID, "version": "0.1.0", "draft_digest": before["draft_digest"], "seal": before["seal"],
            "key_id": before["key_id"], "approved_by": ["reviewer-c", "founder-b"], "approved_at": CR.T3,
            "decided_by_event": before["history"][-1]["seq"]}
    on_disk = json.loads((out.draft_dir / "draft.json").read_text(encoding="utf-8"))
    assert out.record["approved_record"] == want == on_disk["approved_record"] and on_disk["record_id"] == RID
    assert all(r["approved_record"] == want for r in e[3])                       # the pending record and the final one
    assert s.get(RID) == before                                                 # drafting never writes to the record


def test_everything_the_model_is_told_comes_from_the_record(env):
    s = store()
    T.approve(s)
    drafter, _, sent, _ = env(source=s)
    assert drafter.draft(RID, NOW).status == "drafted"
    m = s.get(RID)["draft"]["manifest"]
    assert json.loads(sent[0]["blocks"][1]["text"]) == {
        "request_id": T.CRQ, "component_id": m["id"], "need": {"kind": "entity", "ref": "visit_checklist"},
        "title": m["name"]["en"], "description": m["description"], "locale": "en"}


# ---- records that are refused ---------------------------------------------------------------------------------------
def test_missing_record(env, tmp_path):
    e = env()
    rec = refused(e, e[0].draft("CR-0000000000000000", NOW), D.NO_RECORD, "record_not_found", tmp_path)
    assert rec["record_id"] == "CR-0000000000000000"


@pytest.mark.parametrize("status,named", [("requested", "requested"), ("drafted", "drafted"), ("in_review", "in_review"),
                                          ("rejected", "rejected"), ("reopened", "requested")])
def test_record_that_is_not_approved(env, tmp_path, status, named):
    e = env(source=at_status(status))
    refused(e, e[0].draft(RID, NOW), D.NOT_APPROVED, f"status_{named}", tmp_path)


@pytest.mark.parametrize("ref,status", [("journal_entry", "refused"), ("site_visit", "needs_human_classification")])
def test_record_refused_or_parked_by_the_pipeline(env, tmp_path, ref, status):
    s = store()
    rid = CR.ask(s, CR.gap(ref=ref), CR.T0)["request"]["id"]
    e = env(source=s)
    refused(e, e[0].draft(rid, NOW), D.NOT_APPROVED, f"status_{status}", tmp_path)


@pytest.mark.parametrize("description,word", [("A checklist each user fills in during a field visit.", "user"),
                                              ("A checklist of the price shown on a shelf at each visit.", "price"),
                                              ("A checklist of visits by role of field visitor.", "role")])
def test_an_approved_record_with_an_ordinary_listed_word_is_still_refused(env, tmp_path, description, word):
    """The real pipeline approves this text and the drafter refuses it (README, Limits). Approval is final, so the need
    goes to a human-built path. If BPL-016 starts to check these words first, this test and the README change together."""
    s = CR.build(T.bpl016_draft(T.req(description=description)))[0]
    T.approve(s)
    assert s.get(RID)["status"] == "approved" and s.get(RID)["draft"]["manifest"]["description"] == description
    e = env(source=s)
    rec = e[0].draft(RID, NOW).record
    assert (rec["code"], rec["reason"], rec["record_id"]) == (D.RIGID, "route_to_human", RID)
    assert word in rec["hits"] and rec["approved_record"]["id"] == RID and e[2] == [] and T.empty(tmp_path)


def test_record_parked_after_drafting_failures(env, tmp_path):
    s, _ = CR.build(exc=RuntimeError("model down"))
    CR.ask(s, CR.gap(), CR.T0)
    for _ in range(3):
        s.draft(RID, CR.T1, CR.AGENT)
    e = env(source=s)
    refused(e, e[0].draft(RID, NOW), D.NOT_APPROVED, "status_drafting_failed", tmp_path)


@pytest.mark.parametrize("status", ["superseded"])
def test_a_status_the_store_does_not_know(env, tmp_path, monkeypatch, status):
    """BPL-016 has no such status today, so its store refuses the record; if it gains one, the drafter names it."""
    def close(rec):
        rec["status"] = rec["history"][-1]["to"] = status
    s = store()
    T.approve(s)
    CR.forge(s, RID, close, reseal=True)
    e = env(source=s)
    refused(e, e[0].draft(RID, NOW), D.UNREADABLE, "record_malformed", tmp_path)
    monkeypatch.setattr(C, "STATUSES", C.STATUSES + (status,))
    e = env(source=s)
    refused(e, e[0].draft(RID, NOW), D.NOT_APPROVED, f"status_{status}", tmp_path)


FOLDERS = ("components", "services/blueprint/library")


def library(tmp_path, monkeypatch, where=None, body=""):
    """A library of one unrelated component in each folder, plus `body` at `where`."""
    files = {f"{f}/other/manifest.json": json.dumps({"id": "zeta.other", "provides": []}) for f in FOLDERS}
    for rel, text in (files | ({where: body} if where else {})).items():
        p = tmp_path / "repo" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    monkeypatch.setattr(T.A, "REPO", tmp_path / "repo")


def covering(kind="entity", ref="visit_checklist"):
    return json.dumps({"id": "field.visits", "provides": [{"capability": "field.visits", "artifacts": [
        {"type": kind, "ref": ref}]}]})


@pytest.mark.parametrize("where", ["components/field/visits/manifest.json",
                                   "services/blueprint/library/field/field.visits.json"])
@pytest.mark.parametrize("ref", ["visit_checklist", "entities/visit_checklist"])
def test_record_superseded_because_the_library_now_covers_the_need(env, tmp_path, monkeypatch, where, ref):
    library(tmp_path, monkeypatch, where, covering(ref=ref))
    e = env()
    rec = refused(e, go(e[0]), D.SUPERSEDED, "library_covers_the_need", tmp_path)
    assert rec["hits"] == ["field.visits"]


@pytest.mark.parametrize("kind,ref", [("report", "visit_checklist"), ("entity", "visit_checklist_log")])
def test_library_component_for_another_need_does_not_supersede(env, tmp_path, monkeypatch, kind, ref):
    library(tmp_path, monkeypatch, "services/blueprint/library/field.visits.json", covering(kind, ref))
    assert go(env()[0]).status == "drafted"


@pytest.mark.parametrize("body", ["{", "[]", '{"provides": 5}', '{"provides": [{}]}', "[" * 100_000],
                         ids=["not-json", "not-an-object", "provides-not-a-list", "no-artifacts", "too-deep"])
def test_unreadable_library_fails_closed(env, tmp_path, monkeypatch, body):
    library(tmp_path, monkeypatch, "services/blueprint/library/field.visits.json", body)
    e = env()
    refused(e, go(e[0]), D.UNREADABLE, "library_unreadable", tmp_path)


@pytest.mark.parametrize("folder", FOLDERS)
@pytest.mark.parametrize("how", ["missing", "empty", "locked", "locked-subfolder", "linked-subfolder",
                                 "link-to-a-missing-folder", "link-to-a-file", "link-loop"])
def test_a_library_folder_that_cannot_be_read_in_full_fails_closed(env, tmp_path, monkeypatch, folder, how):
    library(tmp_path, monkeypatch)
    root = tmp_path / "repo" / folder
    if how in ("missing", "empty"):
        shutil.rmtree(root)
    if how == "empty":
        root.mkdir()
    if how == "linked-subfolder":           # what is behind the link would cover the need
        (tmp_path / "outside").mkdir()
        (tmp_path / "outside" / "manifest.json").write_text(covering(), encoding="utf-8")
        (root / "more").symlink_to(tmp_path / "outside", target_is_directory=True)
    if how == "link-to-a-missing-folder":   # os.walk lists it with the files
        (root / "more").symlink_to(tmp_path / "gone", target_is_directory=True)
    if how == "link-to-a-file":
        (tmp_path / "outside.txt").write_text("x", encoding="utf-8")
        (root / "more").symlink_to(tmp_path / "outside.txt")
    if how == "link-loop":
        (root / "more").symlink_to(root / "more")
    locked = {"locked": root, "locked-subfolder": root / "more"}.get(how)
    if locked:
        locked.mkdir(exist_ok=True)
        locked.chmod(0)
        if os.access(locked, os.R_OK):
            pytest.skip("runs as root: folder modes do not apply")
    e = env()
    try:
        refused(e, go(e[0]), D.UNREADABLE, "library_unreadable", tmp_path)
    finally:
        if locked:
            locked.chmod(0o700)


@pytest.mark.parametrize("now,at", [("1999-01-01T00:00:00Z",) * 2, ("2026-11-20T10:14:59Z",) * 2, ("junk", None), (None, None),
                                    (5, None), (NOW + "\n", None), ("2026-11-31T10:00:00Z",) * 2,
                                    ("\u0662\u0660\u0662\u0666-11-23T10:00:00Z", None)])
def test_a_time_that_is_malformed_or_before_the_approval_is_refused(env, tmp_path, now, at):
    e = env()
    out = e[0].draft(T.approve(e[0].source), now)
    assert (out.status, out.code, out.reason) == ("refused", D.INVALID, "now") and e[2] == [] and T.empty(tmp_path)
    assert [(r["at"], r["approved_record"]["approved_at"]) for r in e[3]] == [(at, CR.T3)]


def test_a_draft_at_the_time_of_the_approval_is_accepted(env):
    e = env()
    assert e[0].draft(T.approve(e[0].source), CR.T3).status == "drafted"


def test_record_sealed_by_the_wrong_key(env, tmp_path):
    theirs, ours = store(integrity_key=b"another-environment-key-of-32-bytes-or-more"), store()
    T.approve(theirs)
    ours._records.update(copy.deepcopy(theirs._records))
    e = env(source=ours)
    refused(e, e[0].draft(RID, NOW), D.SEAL_INVALID, "wrong_key_or_changed_after_sealing", tmp_path)


@pytest.mark.parametrize("kw", [{"integrity_key": None}, {"integrity_key": None, "integrity_keys": {"k2": b"n" * 32}}])
def test_store_without_the_sealing_key_trusts_no_approval(env, tmp_path, kw):
    signed, s = store(), store(**kw)
    T.approve(signed)
    s._records.update(copy.deepcopy(signed._records))
    e = env(source=s)
    refused(e, e[0].draft(RID, NOW), D.SEAL_INVALID, "wrong_key_or_changed_after_sealing", tmp_path)


def set_in(*path):
    *keys, last, value = path

    def fn(rec):
        for k in keys:
            rec = rec[k]
        rec[last] = value
    return fn


@pytest.mark.parametrize("change", [
    set_in("draft", "manifest", "description", "Something nobody approved."), set_in("draft", "manifest", "id", "field.other"),
    set_in("need", "ref", "visit_log"), set_in("decision", "by", "founder-a"), set_in("decision", "at", CR.T2),
    set_in("decision", "need", "ref", "visit_log"), set_in("draft_digest", "0" * 64), set_in("tenants", {}),
    set_in("requested_by", "founder-b"), set_in("history", 0, "actor", "nobody"), set_in("seal", None), set_in("seal", "0" * 64),
    set_in("key_id", "k9")])
def test_record_changed_after_sealing(env, tmp_path, change):
    s = store()
    T.approve(s)
    CR.forge(s, RID, change)
    e = env(source=s)
    refused(e, e[0].draft(RID, NOW), D.SEAL_INVALID, "wrong_key_or_changed_after_sealing", tmp_path)


def test_unapproved_record_flipped_to_approved_without_the_key(env, tmp_path):
    def flip(rec):
        rec["status"] = rec["history"][-1]["to"] = "approved"
        rec["decision"] = {"by": "founder-b", "at": CR.T3, "outcome": "approved", "draft_digest": rec["draft_digest"],
                           "need": dict(rec["need"])}
    s = at_status("in_review")
    CR.forge(s, RID, flip)
    e = env(source=s)
    refused(e, e[0].draft(RID, NOW), D.SEAL_INVALID, "wrong_key_or_changed_after_sealing", tmp_path)


def test_draft_swapped_under_a_valid_seal(env, tmp_path):
    s = store()
    T.approve(s)
    CR.forge(s, RID, set_in("draft", "manifest", "description", "Something nobody approved."), reseal=True)
    e = env(source=s)
    refused(e, e[0].draft(RID, NOW), D.SEAL_INVALID, "draft_changed_after_sealing", tmp_path)


def nobody(rec):
    rec["decision"]["by"] = rec["history"][-1]["actor"] = ""


@pytest.mark.parametrize("change,reason", [
    (set_in("decision", None), "no_human_decision"),
    (set_in("decision", "outcome", "rejected"), "no_human_decision"),
    (set_in("decision", "by", ""), "no_human_decision"),
    (set_in("decision", "by", "founder-z"), "no_human_decision"),                    # not who the history names
    (set_in("history", -1, "actor_kind", "agent"), "no_human_decision"),             # an agent's approval is no approval
    (set_in("history", -1, "event", "submitted"), "no_human_decision"),
    (set_in("decision", "at", CR.T2), "no_human_decision"),                          # not when the history says
    (nobody, "no_human_decision"),
    (set_in("decision", "draft_digest", "0" * 64), "decision_not_for_this_draft"),
    (set_in("decision", "need", {"kind": "entity", "ref": "visit_log", "kind_hint": "configurable"}), "decision_not_for_this_draft"),
])
def test_approved_status_without_a_matching_human_decision(env, tmp_path, change, reason):
    s = store()
    T.approve(s)
    CR.forge(s, RID, change, reseal=True)
    e = env(source=s)
    refused(e, e[0].draft(RID, NOW), D.NOT_APPROVED, reason, tmp_path)


def test_malformed_record_with_an_approved_flag(env, tmp_path):
    s = at_status("in_review")
    CR.forge(s, RID, set_in("approved", True), reseal=True)
    e = env(source=s)
    refused(e, e[0].draft(RID, NOW), D.UNREADABLE, "record_malformed", tmp_path)


@pytest.mark.parametrize("exc", [OSError("store down"), KeyError("x"), RequestError(C.BAD_CLOCK, "x"), RecursionError()])
def test_record_that_cannot_be_read_fails_closed(env, tmp_path, monkeypatch, exc):
    e = env()
    T.approve(e[0].source)

    def down(self, rid):
        raise exc
    monkeypatch.setattr(ComponentRequests, "get", down)
    refused(e, e[0].draft(RID, NOW), D.UNREADABLE, "record_unreadable", tmp_path)


# ---- nothing the caller or a model says can stand in for the approval --------------------------------------------------
def test_draft_takes_a_record_id_and_no_approval_or_content():
    assert list(inspect.signature(D.Drafter.draft).parameters) == ["self", "record_id", "now", "attempt"]


@pytest.mark.parametrize("given", [None, "", 7, T.CRQ, RID + "\n", RID.lower(), "../" + RID, [RID], T.req(),
                                   dict(T.req(), approved=True), {"id": RID, "status": "approved", "approved": True}])
def test_anything_but_a_record_id_is_refused(env, tmp_path, given):
    e = env()
    T.approve(e[0].source)
    assert refused(e, e[0].draft(given, NOW), D.INVALID, "record_id", tmp_path)["record_id"] is None


class Lookalike:
    def __init__(self, rec): self.rec = rec
    def get(self, rid): return self.rec


class Subclass(ComponentRequests):
    def get(self, rid): return {"status": "approved"}


def test_a_source_that_is_not_the_request_store_is_refused(env, tmp_path):
    s = store()
    T.approve(s)
    sub = Subclass(None, None, owner_github="x", integrity_key=b"k" * 32)
    for source in (Lookalike(s.get(RID)), {RID: s.get(RID)}, sub):
        e = env(source=source)
        refused(e, e[0].draft(RID, NOW), D.UNREADABLE, "not_the_request_store", tmp_path)
    e = env()
    e[0].source = None
    refused(e, e[0].draft(RID, NOW), D.UNREADABLE, "not_the_request_store", tmp_path)


def test_get_replaced_on_the_store_object_is_not_used(env, tmp_path):
    s = at_status("in_review")
    s.get = lambda rid: dict(ComponentRequests.get(s, rid), status="approved")
    e = env(source=s)
    refused(e, e[0].draft(RID, NOW), D.NOT_APPROVED, "status_in_review", tmp_path)


@pytest.mark.parametrize("actor", [Actor("agent", "drafter-bot", ("component_reviewer",), True),
                                   Actor("human", "drafter-bot", ("component_reviewer",), False),
                                   Actor("human", "discovery-agent", ("component_reviewer",), True)])
def test_an_agent_cannot_approve_so_nothing_is_drafted(env, tmp_path, actor):
    s = at_status("in_review")
    with pytest.raises(RequestError) as err:
        s.approve(RID, actor, CR.T3)
    assert err.value.code in (C.NOT_HUMAN, C.SELF_APPROVAL)
    e = env(source=s)
    refused(e, e[0].draft(RID, NOW), D.NOT_APPROVED, "status_in_review", tmp_path)


@pytest.mark.parametrize("extra", [{"approved": True}, {"status": "approved"}, {"decision": {"outcome": "approved", "by": "founder-b"}}])
def test_a_model_reply_that_claims_approval_is_refused(env, tmp_path, extra):
    out = go(env(reply=T.draft_doc(lambda m: m.update(extra)))[0])
    assert (out.status, out.code) == ("refused", D.MALFORMED) and T.empty(tmp_path)


# ---- tenants: records are global, and no tenant reaches one or leaves with one -----------------------------------------
def test_a_tenant_principal_is_refused_before_the_record_is_read(env, tmp_path, monkeypatch):
    read = []
    monkeypatch.setattr(ComponentRequests, "get", lambda self, rid: read.append(rid))
    for tenant in (CR.TEN, CR.TEN2):                                  # the tenant whose need it is, and another one
        e = env(principal=dict(PRINCIPAL, realm="customer", tenant_id=tenant, role_ids=["tenant_admin"]))
        refused(e, e[0].draft(RID, NOW), D.NOT_STAFF, "platform_staff_only", tmp_path)
        assert e[3][0]["record_id"] == RID                            # the audit names what was asked for
        e = env(principal=dict(PRINCIPAL, realm="customer", tenant_id=tenant, role_ids=["tenant_admin"]))
        rec = refused(e, e[0].draft(RID + "\nfake line", NOW), D.NOT_STAFF, "platform_staff_only", tmp_path)
        assert rec["record_id"] is None                               # never a malformed id
    assert read == []


def test_no_tenant_reference_or_evidence_leaves_the_record(env):
    s = store()
    T.approve(s)
    rec = s.get(RID)
    (ref, evidence), = rec["tenants"].items()
    drafter, _, sent, audit = env(source=s)
    out = drafter.draft(RID, NOW)
    seen = json.dumps([sent, audit]) + "".join(p.read_text(encoding="utf-8") for p in out.draft_dir.rglob("*") if p.is_file())
    assert evidence and not [x for x in (ref, CR.TEN, *(i["id"] for i in evidence)) if x in seen]


# ---- time of check to time of use, and replay ------------------------------------------------------------------------
def rotated(s):
    s._keys = {"k2": b"n" * 32}


@pytest.mark.parametrize("change,code,reason", [
    (lambda s: CR.forge(s, RID, set_in("draft", "manifest", "description", "Changed.")), "SEAL_INVALID",
     "wrong_key_or_changed_after_sealing"),
    (lambda s: T.forge(s, set_in("draft", "manifest", "description", "Changed by a key holder.")), "SEAL_INVALID",
     "record_changed_while_drafting"),
    (lambda s: s._records.clear(), "NO_RECORD", "record_not_found"),
    (rotated, "SEAL_INVALID", "wrong_key_or_changed_after_sealing"),
])
def test_record_changed_during_the_model_call_keeps_no_draft(env, tmp_path, monkeypatch, change, code, reason):
    s, moved = store(), []
    monkeypatch.setattr(D.os, "rename", lambda *a: moved.append(a))

    def wrap(reply):
        change(s)
        return reply
    drafter, _, sent, audit = env(source=s, wrap=wrap)
    out = go(drafter)
    assert (out.status, out.code, out.reason) == ("refused", getattr(D, code), reason) and len(sent) == 1
    assert moved == []                                          # seen before the move, so nothing was ever in place
    assert T.empty(tmp_path) and [r["outcome"] for r in audit] == ["pending", "refused"]


@pytest.mark.parametrize("change,code,reason", [
    (lambda s: T.forge(s, set_in("draft", "manifest", "description", "Changed by a key holder.")), "SEAL_INVALID",
     "record_changed_while_drafting"),
    (lambda s: T.forge(s, lambda r: r.update(status="rejected") or r["history"][-1].update(to="rejected")), "NOT_APPROVED",
     "status_rejected"),
    (lambda s: s.withdraw(RID, CR.REVIEWER, CR.LATE, "mistake"), "NOT_APPROVED", "status_withdrawn")])
def test_a_record_that_changes_after_the_last_look_and_before_the_move_takes_the_draft_back(
        env, tmp_path, monkeypatch, change, code, reason):
    s, rename, placed = store(), os.rename, []

    def move(a, b):
        if not placed:
            change(s)
        rename(a, b)
        placed.append(os.path.exists(b))
    monkeypatch.setattr(D.os, "rename", move)
    drafter, _, _, audit = env(source=s)
    out = go(drafter)
    assert (out.status, out.code, out.reason, out.draft_dir) == ("refused", getattr(D, code), reason, None)
    assert placed == [True, True] and T.empty(tmp_path) and [r["outcome"] for r in audit] == ["pending", "refused"]
    assert "leftover" not in audit[-1]


@pytest.mark.parametrize("moves", [True, False], ids=["in-place", "before-the-move"])
def test_a_draft_taken_back_that_cannot_be_removed_is_named_and_the_last_record_of_its_call_is_refused(
        env, tmp_path, monkeypatch, moves):
    kept = []

    def sink(rec):
        kept.append(rec)
        if rec["outcome"] == ("drafted" if moves else "pending"):
            raise OSError("the store kept the record, then failed")
    monkeypatch.setattr(D.shutil, "rmtree", lambda *a, **k: None)               # nothing is removed
    drafter, _, sent, _ = env(sink=sink)
    out = go(drafter)
    left = [str(p.resolve()) for p in (tmp_path / "sbx").iterdir()]
    assert (out.status, out.code, out.draft_dir) == ("refused", D.INTERNAL, None)
    assert [out.record["leftover"]] == left == [kept[-1]["leftover"]]
    assert [r["outcome"] for r in kept] == (["pending", "drafted", "refused"] if moves else ["pending", "refused"])
    assert len({r["call_id"] for r in kept}) == 1 and kept[-1]["draft_dir"] is None
    if moves:                                                                   # a person removes the folder first
        again = drafter.draft(RID, NOW, attempt=2)
        assert (again.code, again.reason) == (D.SANDBOX, "draft_exists") and len(sent) == 1


def test_library_that_gains_the_component_during_the_model_call_keeps_no_draft(env, tmp_path, monkeypatch):
    def wrap(reply):
        library(tmp_path, monkeypatch, "components/field/visits/manifest.json", covering())
        return reply
    out = go(env(wrap=wrap)[0])
    assert (out.code, out.reason) == (D.SUPERSEDED, "library_covers_the_need") and T.empty(tmp_path)


@pytest.mark.parametrize("where", ["components/field/visits/manifest.json",
                                   "services/blueprint/library/field/field.visits.json"])
@pytest.mark.parametrize("by", ["id", "capability"])
def test_library_that_gains_the_component_id_for_another_need_keeps_no_draft(env, tmp_path, monkeypatch, where, by):
    cid = T.REQ["component_id"]
    taken = {"id": cid if by == "id" else "field.visits", "provides": [
        {"capability": cid if by == "capability" else "field.visits", "artifacts": [{"type": "report", "ref": "visits"}]}]}

    def wrap(reply):
        library(tmp_path, monkeypatch, where, json.dumps(taken))
        return reply
    out = go(env(wrap=wrap)[0])
    assert (out.code, out.reason, out.record["hits"]) == (
        D.RESERVED_ID, "reserved_or_existing_component_id", [taken["id"]])
    assert T.empty(tmp_path)


@pytest.mark.parametrize("by", ["id", "capability"])
def test_component_id_already_used_in_the_second_library_is_refused_before_the_model(env, tmp_path, monkeypatch, by):
    cid = T.REQ["component_id"]
    taken = {"id": cid if by == "id" else "field.visits", "provides": [
        {"capability": cid if by == "capability" else "field.visits", "artifacts": [{"type": "report", "ref": "visits"}]}]}
    library(tmp_path, monkeypatch, "services/blueprint/library/field/field.visits.json", json.dumps(taken))
    e = env()
    rec = refused(e, go(e[0]), D.RESERVED_ID, "reserved_or_existing_component_id", tmp_path)
    assert rec["hits"] == [taken["id"]]


@pytest.mark.parametrize("written", ["Reports.Sales_Overview", " reports.sales_overview ", "reports.sales_overview\n"],
                         ids=["capitals", "edge-spaces", "line-break"])
@pytest.mark.parametrize("by", ["id", "capability"])
def test_component_id_written_another_way_in_the_library_is_taken(env, tmp_path, monkeypatch, written, by):
    taken = {"id": written if by == "id" else "field.visits", "provides": [
        {"capability": written if by == "capability" else "field.visits", "artifacts": [{"type": "report", "ref": "visits"}]}]}
    library(tmp_path, monkeypatch, "services/blueprint/library/field/field.visits.json", json.dumps(taken))
    e = env()
    out = go(e[0], T.req(component_id="reports.sales_overview"))
    rec = refused(e, out, D.RESERVED_ID, "reserved_or_existing_component_id", tmp_path)
    assert rec["hits"] == [taken["id"]]


def test_a_covered_need_is_answered_before_a_taken_component_id(env, tmp_path, monkeypatch):
    library(tmp_path, monkeypatch, "components/field/visits/manifest.json", covering())
    other = {"id": T.REQ["component_id"], "provides": []}
    (tmp_path / "repo" / "services/blueprint/library/other.json").write_text(json.dumps(other), encoding="utf-8")
    e = env()
    rec = refused(e, go(e[0]), D.SUPERSEDED, "library_covers_the_need", tmp_path)
    assert rec["hits"] == ["field.visits"]


def test_one_approved_version_has_one_draft_whatever_the_attempt(env, tmp_path):
    drafter, _, sent, _ = env()
    assert go(drafter).status == "drafted"
    out = go(drafter, attempt=2)
    assert (out.code, out.reason) == (D.SANDBOX, "draft_exists") and len(sent) == 1


def test_a_retry_after_a_refused_reply_is_a_new_model_call(env, tmp_path):
    drafter, _, sent, _ = env(wrap=lambda r: dict(r, tool_calls=[{"id": "1"}]))
    for attempt in (1, 1, 2):
        out = go(drafter, attempt=attempt)
        assert out.code == D.MALFORMED and out.record["attempt"] == attempt
    keys = [b["idempotency_key"] for b in sent]
    assert keys[0] == keys[1] != keys[2]                                         # the same attempt replays, a new one does not


@pytest.mark.parametrize("attempt", [0, -1, True, "2", 1.0, None])
def test_bad_attempt_is_refused(env, tmp_path, attempt):
    e = env()
    refused(e, go(e[0], attempt=attempt), D.INVALID, "attempt", tmp_path)


def test_another_approved_version_is_another_draft_and_another_call(env, tmp_path):
    """Only the spec differs, so what the model is told is the same: the approved version still separates the two."""
    drafter, _, sent, _ = env()
    a = go(drafter)
    T.forge(drafter.source, set_in("draft", "generalisation", "rationale", "Another rationale that a human approved later."))
    b = drafter.draft(RID, NOW)
    assert (a.status, b.status) == ("drafted", "drafted") and a.draft_dir != b.draft_dir
    assert sent[0]["idempotency_key"] != sent[1]["idempotency_key"]
    assert a.record["approved_record"]["draft_digest"] != b.record["approved_record"]["draft_digest"]


def test_the_same_draft_approved_again_after_a_withdrawal_is_drafted_next_to_the_old_folder(env, tmp_path):
    drafter, _, sent, _ = env()
    a, s = go(drafter), drafter.source
    s.withdraw(RID, CR.REVIEWER, CR.T3, "mistake")
    s.reopen(RID, CR.REVIEWER, CR.T3)
    s.draft(RID, CR.T3, CR.AGENT)
    s.submit_for_review(RID, CR.T3, CR.CLERK)
    CR.approve(s, RID, CR.T3)
    b = drafter.draft(RID, NOW)                                                 # nobody deleted anything
    assert (a.status, b.status) == ("drafted", "drafted"), (b.code, b.reason)
    assert a.record["approved_record"]["draft_digest"] == b.record["approved_record"]["draft_digest"]
    assert a.draft_dir != b.draft_dir and a.draft_dir.is_dir() and sent[0]["idempotency_key"] != sent[1]["idempotency_key"]
    assert drafter.draft(RID, NOW, attempt=2).reason == "draft_exists"          # still one draft of one approval


# ---- a text that holds characters the approvers did not see ------------------------------------------------------------
@pytest.mark.parametrize("path", [("draft", "manifest", "name", "en"), ("draft", "manifest", "name", "ar"),
                                  ("draft", "manifest", "description"), ("draft", "spec", "capabilities", 0, "summary"),
                                  ("draft", "generalisation", "rationale"), ("requested_by",)], ids=lambda p: p[-1])
@pytest.mark.parametrize("c", ["\ufe0f", "\U000e0101", "\u034f", "\u3164", "\u2800", "\u200b", "\u00a0"], ids=ascii)
def test_an_approved_text_with_a_character_nobody_sees_is_refused_and_not_changed(env, tmp_path, path, c):
    s = store()
    T.approve(s)
    T.forge(s, set_in(*path, "Visit" + c + " list for every field team"))
    before = s.get(RID)
    e = env(source=s)
    out = e[0].draft(RID, NOW)
    refused(e, out, D.NOT_APPROVED, "hidden_text", tmp_path)
    assert s.get(RID) == before and "could not see" in out.labels["en"] and out.labels["ar"] != out.labels["en"]


# ---- two approvers, one of them a founder (Q-420) ---------------------------------------------------------------------
def test_one_approval_is_not_enough(env, tmp_path):
    s = at_status("in_review")
    s.approve(RID, CR.REVIEWER, CR.T3)
    e = env(source=s)
    refused(e, e[0].draft(RID, NOW), D.NOT_APPROVED, "status_in_review", tmp_path)


def test_two_overlapping_approvals_of_one_person_draft_nothing(env, tmp_path):
    s = at_status("in_review")
    founders = s._founders

    def other_click():                                                          # while the host looks up the founders
        s._founders = founders
        s.approve(RID, CR.REVIEWER, CR.T3)
        return founders()
    s._founders = other_click
    with pytest.raises(RequestError) as e:
        s.approve(RID, CR.REVIEWER, CR.T3)
    assert e.value.code == C.SAME_APPROVER
    e = env(source=s)
    refused(e, e[0].draft(RID, NOW), D.NOT_APPROVED, "status_in_review", tmp_path)


def _event(r, **kw):
    next(h for h in r["history"] if h["event"] == "approval_recorded").update(kw)


@pytest.mark.parametrize("fn,reason", [
    (lambda r: r["approvals"].pop(0), "two_approvers_needed"),                              # the old format: one approver
    (lambda r: r.update(approvals=[]), "two_approvers_needed"),
    (lambda r: r["approvals"].append(dict(r["approvals"][0], by="reviewer-e")), "two_approvers_needed"),
    (lambda r: (r["approvals"][0].update(by=" Founder\u200b-B"), _event(r, actor=" Founder\u200b-B")), "two_approvers_needed"),
    (lambda r: (r["approvals"][0].update(by=""), _event(r, actor="")), "two_approvers_needed"),
    (lambda r: r["approvals"][0].update(by=None), "two_approvers_needed"),                  # not text
    (lambda r: r["approvals"][0].update(by=7), "two_approvers_needed"),
    (lambda r: r["approvals"][0].update(by="reviewer-e"), "two_approvers_needed"),          # no such event in the history
    (lambda r: _event(r, actor_kind="agent"), "two_approvers_needed"),
    (lambda r: r["approvals"].reverse(), "two_approvers_needed"),                           # the last one is not the decision
    (lambda r: r["approvals"][1].update(by="reviewer-e"), "two_approvers_needed"),          # nor is this one
    (lambda r: r["approvals"].insert(0, dict(r["approvals"][0])), "two_approvers_needed"),  # one approval, listed twice
    (lambda r: r["approvals"][0].update(draft_digest="0" * 64), "decision_not_for_this_draft"),
    (lambda r: r["approvals"][0]["need"].update(ref="other"), "decision_not_for_this_draft")])
def test_two_approvals_are_checked_again_here_even_when_the_seal_is_right(env, tmp_path, fn, reason):
    s = store()
    T.approve(s)
    CR.forge(s, RID, fn, reseal=True)
    e = env(source=s)
    refused(e, e[0].draft(RID, NOW), D.NOT_APPROVED, reason, tmp_path)


def _took_part(r, event, by):
    first = r["history"][0]
    r["history"].insert(1, dict(first, event=event, actor=by, **{"from": first["to"], "to": first["to"]}))
    for i, h in enumerate(r["history"], 1):
        h["seq"] = i


@pytest.mark.parametrize("fn", [
    lambda r, by: r.update(requested_by=by), lambda r, by: r.update(drafted_by=by), lambda r, by: r.update(submitted_by=by),
    lambda r, by: r["classification"].update(need_attested_by=by), lambda r, by: r["classification"].update(draft_attested_by=by),
    lambda r, by: r["generalisation"].update(attested_by=by),
    lambda r, by: _took_part(r, "requested", by), lambda r, by: _took_part(r, "evidence_added", by),
    lambda r, by: _took_part(r, "attested", by), lambda r, by: _took_part(r, "attested_plain", by),
    lambda r, by: _took_part(r, "drafted", by), lambda r, by: _took_part(r, "needs_classification", by),
    lambda r, by: _took_part(r, "submitted", by)],
    ids=["requester", "drafter", "submitter", "need", "draft", "general", "asked", "evidence", "attested", "attested-plain",
         "drafted-before", "drafted-and-parked-before", "submitted-before"])
@pytest.mark.parametrize("by", ["founder-b", "Reviewer-C", " Reviewer\u200b-c"], ids=["first", "second", "second-spelled-otherwise"])
def test_an_approver_who_took_part_is_refused_here_too_even_when_the_seal_is_right(env, tmp_path, fn, by):
    s = store()
    T.approve(s)
    CR.forge(s, RID, lambda r: fn(r, by), reseal=True)                          # the store itself never writes this
    e = env(source=s)
    out = e[0].draft(RID, NOW)
    refused(e, out, D.NOT_APPROVED, "approver_took_part", tmp_path)
    assert "asked for it" in out.labels["en"]


@pytest.mark.parametrize("founders,reason", [
    (lambda: ["founder-a"], "founder_approval_needed"),                                     # the approver stopped being one
    (None, "founder_list_unreadable"), (lambda: [], "founder_list_unreadable"), (lambda: 1 / 0, "founder_list_unreadable")])
def test_the_founder_is_looked_up_in_the_list_of_today(env, tmp_path, founders, reason):
    s = store()
    T.approve(s)
    CR.forge(s, RID, lambda r: r["approvals"][1].update(founder=True), reseal=True)         # a stored word does not count
    s._founders = founders
    e = env(source=s)
    refused(e, e[0].draft(RID, NOW), D.NOT_APPROVED, reason, tmp_path)


@pytest.mark.parametrize("edit", [
    lambda r: r["draft"]["manifest"].update(id="field.visit_checklist\n"),
    lambda r: [n.update(ref="visit_checklist\n") for n in (r["need"], r["decision"]["need"], *(a["need"] for a in r["approvals"]))]])
def test_an_id_with_a_line_break_at_its_end_is_refused_before_the_model_call(env, tmp_path, edit):
    s = store()
    T.approve(s)
    T.forge(s, edit)
    e = env(source=s)
    out = e[0].draft(RID, NOW)
    assert (out.status, out.code, out.reason) == ("refused", D.INVALID, "schema") and e[2] == [] and T.empty(tmp_path)
