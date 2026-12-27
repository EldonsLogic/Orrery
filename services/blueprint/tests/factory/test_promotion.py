"""BPL-017 promotion: a named reviewer, not the requester or an approver, turns a sandbox draft into a candidate (ADR-0034,
ADR-0065 item 7). Drafts are made by the real drafter through the PLT-026 fake port; no live model calls."""
import copy
import json
import os
from pathlib import Path

import pytest

import test_drafting as T
from factory import promotion as P

REVIEWER = dict(T.PRINCIPAL, actor_id="reviewer-2", role_ids=["component_reviewer"], session_id="s2", token_id="tok_2")
LATER = "2026-11-24T09:00:00Z"


@pytest.fixture
def made(tmp_path):
    """A drafted component in tmp/sbx, the trusted audit store of `drafted` records, and a promoter factory."""
    (tmp_path / "sbx").mkdir()
    (tmp_path / "cand").mkdir()
    source = T.store()
    port = T.FakeModelCallPort(principal=copy.deepcopy(T.PRINCIPAL), registry=T.REGISTRY, reply_text=T.draft_doc())
    store = []
    out = T.go(T.D.Drafter(port, copy.deepcopy(T.PRINCIPAL), tmp_path / "sbx", "eldon-test", store.append, source))
    assert out.status == "drafted", out.reason
    rec = out.record
    review = {"draft": out.draft_dir.name, "manifest_sha256": rec["manifest_sha256"], "files_sha256": rec["files_sha256"]}

    def lookup(name):
        return next((copy.deepcopy(r) for r in store if r.get("status") == "draft" and r.get("draft_dir")
                     and Path(r["draft_dir"]).name == name), None)

    def promoter(principal=REVIEWER, sink=None):
        audit = []
        p = P.Promoter(copy.deepcopy(principal) if principal is not None else None, tmp_path / "sbx",
                       tmp_path / "cand", lookup, sink or audit.append, source)
        return p, audit
    return out.draft_dir, review, promoter


def nothing_promoted(tmp_path):
    return list((tmp_path / "cand").iterdir()) == []


@pytest.mark.parametrize("principal", [
    None, {}, {k: v for k, v in REVIEWER.items() if k != "actor_id"}, dict(REVIEWER, actor_id=""),
    dict(REVIEWER, realm="tenant"), dict(REVIEWER, mfa_satisfied=False), dict(REVIEWER, mfa_satisfied="true"),
    dict(REVIEWER, actor_kind="agent"), dict(REVIEWER, agent_id="ag_1"), dict(REVIEWER, on_behalf_of="u_9")])
def test_promotion_refused_without_a_verified_reviewer(made, tmp_path, principal):
    _, review, promoter = made
    p, audit = promoter(principal)
    out = p.promote(review, LATER)
    assert (out.status, out.code) == ("refused", P.NO_REVIEWER) and nothing_promoted(tmp_path)
    assert len(audit) == 1 and audit[0]["code"] == P.NO_REVIEWER and audit[0]["promoted"] is False


@pytest.mark.parametrize("actor", ["requester-1", "Requester-1", " requester-1 ", "REQUESTER-1\t",
                                   "requester\u200b-1", "\ufeffrequester-1", "ｒequester-1"])
def test_promotion_refused_when_reviewer_is_the_requester(made, tmp_path, actor):
    _, review, promoter = made
    p, audit = promoter(dict(REVIEWER, actor_id=actor))
    out = p.promote(review, LATER)
    assert out.code == P.SELF_REVIEW and nothing_promoted(tmp_path)
    assert audit[0]["requester"] == "requester-1" and audit[0]["status"] == "refused"


def _edit_file(d):
    (d / "component" / "visit.py").write_text(T.CODE + "import os\n", encoding="utf-8")


def _add_file(d):
    (d / "component" / "extra.py").write_text("x = 1\n", encoding="utf-8")


def _edit_manifest(d):
    p = d / "component" / "manifest.json"
    m = json.loads(p.read_text(encoding="utf-8"))
    m["description"] = "Changed after review."
    p.write_text(json.dumps(m), encoding="utf-8")


def _edit_and_cover(d):
    """Change a file and rewrite draft.json so its hashes match the change: the trusted record still differs."""
    _edit_file(d)
    rec = json.loads((d / "draft.json").read_text(encoding="utf-8"))
    rec["files_sha256"] = P.files_sha(d / "component")
    (d / "draft.json").write_text(json.dumps(rec), encoding="utf-8")


def _symlink(d):
    (d / "component" / "link.py").symlink_to(d / "component" / "visit.py")


def _empty_dir(d):
    (d / "component" / ".git" / "hooks").mkdir(parents=True)


def _fifo(d):
    os.mkfifo(d / "component" / "pipe.py")


def _dup_key(d):
    p = d / "component" / "manifest.json"
    p.write_text(p.read_text(encoding="utf-8").replace('{', '{"id": "x",', 1), encoding="utf-8")


@pytest.mark.parametrize("change", [_edit_file, _add_file, _edit_manifest, _edit_and_cover, _symlink, _empty_dir,
                                    _fifo, _dup_key])
def test_promotion_refused_when_the_draft_changed_after_review(made, tmp_path, change):
    d, review, promoter = made
    change(d)
    p, audit = promoter()
    out = p.promote(review, LATER)
    assert out.code == P.CHANGED and nothing_promoted(tmp_path) and audit[0]["code"] == P.CHANGED


def test_promotion_refused_when_the_review_is_for_other_content(made, tmp_path):
    _, review, promoter = made
    p, _ = promoter()
    assert p.promote(dict(review, files_sha256="0" * 64), LATER).code == P.CHANGED and nothing_promoted(tmp_path)


def test_promotion_refused_when_draft_json_names_another_requester(made, tmp_path):
    """draft.json sits in the writable sandbox: the requester comes from the trusted audit record only."""
    d, review, promoter = made
    rec = json.loads((d / "draft.json").read_text(encoding="utf-8"))
    (d / "draft.json").write_text(json.dumps(dict(rec, requester="someone-else")), encoding="utf-8")
    p, _ = promoter(dict(REVIEWER, actor_id="requester-1"))
    assert p.promote(review, LATER).code in (P.SELF_REVIEW, P.CHANGED) and nothing_promoted(tmp_path)


@pytest.mark.parametrize("review", [None, {}, {"draft": "../sbx", "manifest_sha256": "a", "files_sha256": "b"},
                                    {"draft": "crq_visit_1-00000000", "manifest_sha256": "a" * 64, "files_sha256": "b" * 64}])
def test_unknown_or_malformed_review_is_refused(made, tmp_path, review):
    _, _, promoter = made
    p, audit = promoter()
    out = p.promote(review, LATER)
    assert out.code in (P.INVALID, P.NOT_FOUND) and nothing_promoted(tmp_path) and len(audit) == 1


@pytest.mark.parametrize("change", [
    {"approved_record": "drop"}, {"approved_record": None}, {"approved_record": {}}, {"approved_record": T.CR.RID},
    {"approved_record": {"id": "CR-0000000000000000"}}, {"record_id": "CR-0000000000000000"}, {"record_id": "drop"},
    {"record_id": None}, {"record_id": None, "approved_record": {"id": None}},
    {"record_id": "drop", "approved_record": "drop"}],
    ids=["no-approval", "null-approval", "empty-approval", "text-approval", "approval-of-another-record",
         "another-record-id", "no-record-id", "null-record-id", "both-null", "neither"])
def test_promotion_refused_when_the_draft_names_no_matching_approval(made, tmp_path, change):
    """The trusted record and `draft.json` agree, so nothing but the missing or foreign approval can refuse it."""
    d, review, promoter = made
    rec = json.loads((d / "draft.json").read_text(encoding="utf-8"))
    rec = {k: v for k, v in dict(rec, **change).items() if v != "drop"}
    (d / "draft.json").write_text(json.dumps(rec), encoding="utf-8")
    p, audit = promoter()
    p.drafted = lambda name: copy.deepcopy(rec)
    out = p.promote(review, LATER)
    assert (out.status, out.code, out.reason) == ("refused", "PRM-004", "no_drafted_record")
    assert nothing_promoted(tmp_path) and [(r["code"], r["promoted"]) for r in audit] == [("PRM-004", False)]


def says(made, tmp_path, **change):
    """Promote a draft whose trusted record and `draft.json` both carry `change`."""
    d, review, promoter = made
    rec = dict(json.loads((d / "draft.json").read_text(encoding="utf-8")), **change)
    (d / "draft.json").write_text(json.dumps(rec), encoding="utf-8")
    p, audit = promoter()
    p.drafted = lambda name: copy.deepcopy(rec)
    return p, audit, review


def no_approval(p, audit, review, reason, tmp_path):
    out = p.promote(review, LATER)
    assert (out.status, out.code, out.reason) == ("refused", P.NO_APPROVAL, reason)
    assert nothing_promoted(tmp_path) and [(r["code"], r["promoted"]) for r in audit] == [("PRM-009", False)]
    return audit[0]


@pytest.mark.parametrize("key,value", [("version", "9.9.9"), ("draft_digest", "0" * 64), ("approved_by", "founder-z"),
                                       ("approved_by", None), ("approved_at", T.CR.T2), ("decided_by_event", 4), (None, None)])
def test_promotion_refused_when_the_approval_differs_from_the_record(made, tmp_path, key, value):
    full = json.loads((made[0] / "draft.json").read_text(encoding="utf-8"))["approved_record"]
    approval = dict(full, **{key: value}) if key else {"id": full["id"]}                      # only an id
    p, audit, review = says(made, tmp_path, approved_record=approval)
    no_approval(p, audit, review, "approval_not_for_this_draft", tmp_path)


def test_an_approval_given_after_a_withdrawal_is_another_one_even_when_all_else_is_the_same(made, tmp_path):
    """The same draft, people and second as the approval that was taken back: only the history tells the two apart."""
    CR, rid = T.CR, T.CR.RID
    p, audit = made[2]()
    s = p.source
    first = T.A.record_version(s.get(rid))
    s.withdraw(rid, CR.REVIEWER, CR.T3, "mistake")
    s.reopen(rid, CR.REVIEWER, CR.T3)
    s.draft(rid, CR.T3, CR.AGENT)
    s.submit_for_review(rid, CR.T3, CR.CLERK)
    CR.approve(s, rid, CR.T3)
    second = T.A.record_version(s.get(rid))
    assert {k for k in first if first[k] != second[k]} == {"seal", "decided_by_event"}
    no_approval(p, audit, made[1], "approval_not_for_this_draft", tmp_path)


@pytest.mark.parametrize("rid,reason", [("", "record_id"), ("CR-" + "0" * 16, "record_not_found")])
def test_promotion_refused_when_both_ids_name_no_record(made, tmp_path, rid, reason):
    full = json.loads((made[0] / "draft.json").read_text(encoding="utf-8"))["approved_record"]
    p, audit, review = says(made, tmp_path, record_id=rid, approved_record=dict(full, id=rid))
    no_approval(p, audit, review, reason, tmp_path)


def test_promotion_refused_with_the_real_approval_of_another_request(made, tmp_path):
    """Two approved requests in one store: the draft of the first names the approval of the second."""
    CR, second = T.CR, T.bpl016_draft(T.REQ)
    p, audit = made[2]()
    text = json.dumps(second, ensure_ascii=False).replace("visit_checklist", "visit_note")
    p.source._drafter.result = json.loads(text)
    g = CR.gap(ref="visit_note")
    rid = "CR-" + g["request_key"]
    CR.ask(p.source, g, CR.T3)
    p.source.draft(rid, CR.T3, CR.AGENT)
    p.source.submit_for_review(rid, CR.T3, CR.CLERK)
    CR.approve(p.source, rid, CR.T3)
    other = T.D.record_version(p.source.get(rid))
    p, audit, review = says(made, tmp_path, record_id=rid, approved_record=other)
    no_approval(p, audit, review, "approval_not_for_this_draft", tmp_path)


@pytest.mark.parametrize("change,reason", [
    (lambda s: s._records.clear(), "record_not_found"),
    (lambda s: s.withdraw(T.CR.RID, T.CR.REVIEWER, T.CR.LATE, "mistake"), "status_withdrawn"),
    (lambda s: s._keys.clear() or s._keys.update(k2=b"n" * 32), "wrong_key_or_changed_after_sealing"),
    (lambda s: T.CR.forge(s, T.CR.RID, lambda r: r.update(status="rejected") or r["history"][-1].update(to="rejected"), True),
     "status_rejected")])
def test_promotion_refused_when_the_approval_no_longer_stands(made, tmp_path, change, reason):
    p, audit = made[2]()
    change(p.source)
    no_approval(p, audit, made[1], reason, tmp_path)


def test_promotion_refused_when_the_approved_text_holds_a_character_nobody_sees(made, tmp_path):
    p, audit = made[2]()
    T.forge(p.source, lambda r: r["draft"]["manifest"].update(description="Checklist\U000e0101 of visits."))
    no_approval(p, audit, made[1], "hidden_text", tmp_path)


def test_approval_that_changes_while_the_pending_record_is_written_promotes_nothing(made, tmp_path, monkeypatch):
    _, review, promoter = made
    audit, source, moved = [], [], []
    monkeypatch.setattr(P.os, "rename", lambda *a: moved.append(a))

    def sink(rec):
        audit.append(rec)
        if rec["status"] == "pending":
            T.CR.forge(source[0], T.CR.RID, lambda r: r.update(status="rejected") or r["history"][-1].update(to="rejected"),
                       True)
    p, _ = promoter(sink=sink)
    source.append(p.source)
    out = p.promote(review, LATER)
    assert (out.status, out.code, out.reason, moved) == ("refused", P.NO_APPROVAL, "status_rejected", [])
    assert [(r["status"], r["code"], r["promoted"]) for r in audit] == [
        ("pending", None, False), ("refused", P.NO_APPROVAL, False)]
    assert list((tmp_path / "cand").iterdir()) == [] and nothing_promoted(tmp_path)


@pytest.mark.parametrize("change,reason", [
    (lambda s: T.CR.forge(s, T.CR.RID, lambda r: r.update(status="rejected") or r["history"][-1].update(to="rejected"), True),
     "status_rejected"),
    (lambda s: s.withdraw(T.CR.RID, T.CR.REVIEWER, T.CR.LATE, "mistake"), "status_withdrawn")])
def test_an_approval_that_changes_after_the_last_look_and_before_the_move_takes_the_candidate_back(
        made, tmp_path, monkeypatch, change, reason):
    p, audit = made[2]()
    rename, placed = P.os.rename, []

    def move(a, b):
        change(p.source)
        rename(a, b)
        placed.append(b.is_dir())
    monkeypatch.setattr(P.os, "rename", move)
    out = p.promote(made[1], LATER)
    assert (out.status, out.code, out.reason, out.candidate_dir) == ("refused", P.NO_APPROVAL, reason, None)
    assert placed == [True] and [(r["status"], r["promoted"]) for r in audit] == [("pending", False), ("refused", False)]
    assert list((tmp_path / "cand").iterdir()) == [] and "leftover" not in audit[-1]


@pytest.mark.parametrize("change", [_edit_file, _add_file, _edit_manifest])
def test_copy_that_changes_while_the_pending_record_is_written_is_not_promoted(made, tmp_path, change):
    _, review, promoter = made
    audit = []

    def sink(rec):
        audit.append(rec)
        if rec["status"] == "pending":
            (tmp,) = (tmp_path / "cand").glob(".tmp-*")
            change(tmp)
    p, _ = promoter(sink=sink)
    out = p.promote(review, LATER)
    assert (out.status, out.code, out.reason) == ("refused", P.CHANGED, "draft_changed_after_review")
    assert [(r["status"], r["promoted"]) for r in audit] == [("pending", False), ("refused", False)]
    assert list((tmp_path / "cand").iterdir()) == [] and nothing_promoted(tmp_path)


def test_promotion_refused_when_the_library_gained_the_component(made, tmp_path, monkeypatch):
    monkeypatch.setattr(T.A, "covered_by", lambda need, cid: ["field.visits"])
    p, audit = made[2]()
    assert no_approval(p, audit, made[1], "library_covers_the_need", tmp_path)["hits"] == ["field.visits"]


@pytest.mark.parametrize("folder", ["components/x/manifest.json", "services/blueprint/library/x.json"])
def test_promotion_refused_when_the_library_gained_the_component_id_for_another_need(made, tmp_path, monkeypatch, folder):
    for rel, cid in (("components/o/manifest.json", "zeta.o"), ("services/blueprint/library/o.json", "zeta.o"),
                     (folder, "field.visit_checklist")):
        f = tmp_path / "repo" / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"id": cid, "provides": []}), encoding="utf-8")
    monkeypatch.setattr(T.A, "REPO", tmp_path / "repo")
    p, audit = made[2]()
    assert no_approval(p, audit, made[1], "reserved_or_existing_component_id", tmp_path)["hits"] == ["field.visit_checklist"]


def test_promotion_works_after_the_record_was_sealed_again_under_a_new_key(made):
    p, _ = made[2]()
    s = p.source
    old = s.get(T.CR.RID)["seal"]
    s._keys["k2"], s._active = b"n" * 32, "k2"
    T.CR.ask(s, T.CR.gap(), T.CR.T3, tenant=T.CR.TEN2)
    assert s.get(T.CR.RID)["seal"] != old and p.promote(made[1], LATER).status == "promoted"


def test_a_candidate_stores_personal_data_until_a_person_says_otherwise(made):
    d, review, promoter = made
    p, _ = promoter()
    assert p.source.get(T.CR.RID)["draft"]["manifest"]["dataHandling"]["storesPersonalData"] is False   # not taken over
    out = p.promote(review, LATER)
    assert out.status == "promoted", out.reason
    for folder in (d, out.candidate_dir):
        m = json.loads((folder / "component" / "manifest.json").read_text(encoding="utf-8"))
        assert m["dataHandling"] == {"storesPersonalData": True, "sendsDataToModels": False, "promotableToLibrary": False}


@pytest.mark.parametrize("now,at", [("1999-01-01T00:00:00Z",) * 2, ("junk", None), (None, None)])
def test_promotion_time_is_real_and_not_before_the_draft(made, tmp_path, now, at):
    p, audit = made[2]()
    out = p.promote(made[1], now)
    assert (out.code, out.reason, audit[0]["at"]) == (P.INVALID, "now", at) and nothing_promoted(tmp_path)


def test_promotion_succeeds_and_is_audited(made, tmp_path):
    d, review, promoter = made
    p, audit = promoter()
    out = p.promote(review, LATER)
    assert (out.status, out.code) == ("promoted", None), out.reason
    assert [r["status"] for r in audit] == ["pending", "candidate"]
    rec = audit[-1]
    assert rec["type"] == "factory.promotion" and rec["at"] == LATER and rec["promoted"] is True
    assert (rec["reviewer"], rec["requester"], rec["draft"]) == ("reviewer-2", "requester-1", d.name)
    assert (rec["manifest_sha256"], rec["files_sha256"]) == (review["manifest_sha256"], review["files_sha256"])
    assert (rec["request_id"], rec["component_id"]) == (T.CRQ, "field.visit_checklist")
    approved = json.loads((d / "draft.json").read_text(encoding="utf-8"))["approved_record"]
    assert approved["id"] == T.CR.RID and approved["approved_by"] == ["reviewer-c", "founder-b"]
    assert all((r["record_id"], r["approved_record"]) == (T.CR.RID, approved) for r in audit)      # pending and candidate
    cand = out.candidate_dir
    assert cand.parent == (tmp_path / "cand").resolve() and json.loads((cand / "promotion.json").read_text()) == rec
    m = json.loads((cand / "component" / "manifest.json").read_text())
    assert m["certification"]["level"] == "draft"          # tests never ran (FAC-012): no level is raised here
    assert P.files_sha(cand / "component") == review["files_sha256"]
    assert (d / "component").is_dir()                      # the draft is left as it was
    assert not (T.ROOT / "components" / "field").exists()


def test_second_promotion_of_the_same_draft_is_refused(made, tmp_path):
    _, review, promoter = made
    p, _ = promoter()
    assert p.promote(review, LATER).status == "promoted"
    p2, audit = promoter(dict(REVIEWER, actor_id="reviewer-3"))
    out = p2.promote(review, LATER)
    assert out.code == P.EXISTS and len(list((tmp_path / "cand").iterdir())) == 1 and audit[0]["code"] == P.EXISTS


def test_failing_audit_sink_leaves_no_candidate(made, tmp_path):
    _, review, promoter = made
    calls = []

    def sink(rec):
        calls.append(rec["status"])
        if rec["status"] == "candidate":
            raise OSError("sink down")
    p, _ = promoter(sink=sink)
    out = p.promote(review, LATER)
    assert out.code == P.INTERNAL and nothing_promoted(tmp_path) and calls == ["pending", "candidate", "refused"]


def test_sink_down_altogether_raises_and_leaves_nothing(made, tmp_path):
    _, review, promoter = made

    def sink(rec):
        raise OSError("sink down")
    p, _ = promoter(sink=sink)
    with pytest.raises(OSError):
        p.promote(review, LATER)
    assert nothing_promoted(tmp_path)


def test_candidate_root_inside_repo_is_refused(made, tmp_path):
    _, review, promoter = made
    p, audit = promoter()
    p.candidates_root = T.ROOT / "components"
    assert p.promote(review, LATER).code == P.SANDBOX and audit[0]["code"] == P.SANDBOX


def test_candidates_root_inside_the_sandbox_is_refused(made, tmp_path):
    _, review, promoter = made
    p, _ = promoter()
    (tmp_path / "sbx" / "cand").mkdir()
    p.candidates_root = tmp_path / "sbx" / "cand"
    assert p.promote(review, LATER).code == P.SANDBOX and nothing_promoted(tmp_path)


def test_failed_placement_leaves_no_partial_candidate(made, tmp_path, monkeypatch):
    _, review, promoter = made
    p, audit = promoter()
    monkeypatch.setattr(P.os, "rename", lambda *a: (_ for _ in ()).throw(FileExistsError("race")))
    out = p.promote(review, LATER)
    assert out.code == P.EXISTS and nothing_promoted(tmp_path) and [r["status"] for r in audit] == ["pending", "refused"]


@pytest.mark.parametrize("roles", ["missing", None, [], ["support_agent"], ["platform_admin"], "component_reviewer",
                                   [["component_reviewer"]], [None], ("component_reviewer",)])
def test_promotion_refused_without_the_reviewer_role(made, tmp_path, roles):
    """Q-470: `factory.review` belongs to `component_reviewer` only; a missing or malformed role list is refused."""
    _, review, promoter = made
    principal = {k: v for k, v in REVIEWER.items() if k != "role_ids"}
    if roles != "missing":
        principal["role_ids"] = roles
    p, audit = promoter(principal)
    out = p.promote(review, LATER)
    assert out.code == P.NO_REVIEWER and nothing_promoted(tmp_path) and len(audit) == 1
    assert audit[0]["reason"] == "component_reviewer_role_required" and audit[0]["reviewer_role"] is None


def test_promotion_record_names_the_reviewer_role(made, tmp_path):
    _, review, promoter = made
    p, audit = promoter(dict(REVIEWER, role_ids=["support_agent", "component_reviewer"]))
    assert p.promote(review, LATER).status == "promoted"
    assert [r["reviewer_role"] for r in audit] == ["component_reviewer", "component_reviewer"]


def _draft_json_fifo(d):
    (d / "draft.json").unlink()
    os.mkfifo(d / "draft.json")


def _draft_json_symlink(d):
    """Same content behind a symlink: still refused, the record file must be a regular file."""
    (d / "draft.copy.json").write_bytes((d / "draft.json").read_bytes())
    (d / "draft.json").unlink()
    (d / "draft.json").symlink_to(d / "draft.copy.json")


def _draft_json_huge(d):
    with open(d / "draft.json", "ab") as fh:
        fh.write(b" " * (P.MAX_DRAFT_JSON_BYTES + 1))


@pytest.mark.parametrize("change", [_draft_json_fifo, _draft_json_symlink, _draft_json_huge])
def test_draft_json_must_be_a_small_regular_file(made, tmp_path, change):
    """A FIFO must not hang promotion (and so skip the audit record); a symlink or an oversized file is refused."""
    d, review, promoter = made
    change(d)
    p, audit = promoter()
    out = p.promote(review, LATER)
    assert out.code == P.CHANGED and nothing_promoted(tmp_path)
    assert len(audit) == 1 and audit[0]["reason"] == "draft_record_changed"


@pytest.mark.parametrize("kind", ["fifo", "symlink"])
def test_copy_refuses_a_file_swapped_after_lstat(tmp_path, monkeypatch, kind):
    """The swap lands between `lstat` and `open`: the non-blocking `O_NOFOLLOW` open and `fstat` must catch it."""
    from factory import errors as E, scan
    src, dst = tmp_path / "src", tmp_path / "dst"
    src.mkdir()
    dst.mkdir()
    (src / "ok.py").write_text("x = 1\n", encoding="utf-8")
    if kind == "fifo":
        os.mkfifo(src / "swap.py")
    else:
        (src / "swap.py").symlink_to(src / "ok.py")
    real = os.lstat

    def lstat(path, *a, **k):
        return real(src / "ok.py") if Path(path).name == "swap.py" else real(path, *a, **k)
    monkeypatch.setattr(scan.os, "lstat", lstat)
    with pytest.raises(E.FacError) as exc:
        scan.copy_component(src, dst)
    assert exc.value.code == E.SPECIAL_FILE and not (dst / "swap.py").exists()


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads any folder")
def test_unreadable_added_folder_is_refused(made, tmp_path):
    d, review, promoter = made
    locked = d / "component" / "locked"
    locked.mkdir()
    (locked / "x.py").write_text("x = 1\n", encoding="utf-8")
    locked.chmod(0)
    try:
        p, audit = promoter()
        out = p.promote(review, LATER)
    finally:
        locked.chmod(0o700)
    assert out.code == P.CHANGED and nothing_promoted(tmp_path) and audit[0]["code"] == P.CHANGED


def test_actor_ids_normalise_again_after_invisible_characters_are_dropped():
    assert P.person("re​́mi") == P.person("rémi") == P.person("RÉMI")


def test_an_id_that_is_not_text_names_nobody():
    assert [P.person(x) for x in (None, 7, ["founder-b"], b"founder-b")] == [""] * 4


def test_an_approver_who_is_no_founder_any_more_stops_the_promotion(made, tmp_path):
    d, review, promoter = made
    p, audit = promoter()
    p.source._founders = lambda: ["founder-a"]                                  # founder-b left after the draft was made
    out = p.promote(review, LATER)
    assert (out.code, out.reason) == (P.NO_APPROVAL, "founder_approval_needed") and nothing_promoted(tmp_path)
    assert [r["status"] for r in audit] == ["refused"]


@pytest.mark.parametrize("actor", ["founder-b", "reviewer-c", "Reviewer-C ", "ｆounder-b"])
def test_who_approved_the_request_cannot_promote_its_draft(made, tmp_path, actor):
    """Two approvers and a third person who reviews (Q-420, Eldon 2026-12-24)."""
    p, audit = made[2](dict(REVIEWER, actor_id=actor))
    out = p.promote(made[1], LATER)
    assert (out.code, out.reason) == (P.SELF_REVIEW, "reviewer_is_approver") and nothing_promoted(tmp_path)
    assert [r["status"] for r in audit] == ["refused"]
