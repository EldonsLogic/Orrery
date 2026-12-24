"""WEB-050, ADR-0150: a failure in the middle, a retry, two at once. Nothing is half done and nothing is published twice."""
import dataclasses
import json
import secrets
import sys
import threading

import pytest
from desk_support import ACC, ACC2, D, FDR, OTHER, DeskWorld
from pp_support import EVIDENCE

from packpublish import PublishError
from packpublish.canon import canonical
from packpublish.ports import DraftConflict
from packpublish.stepup import publish_binding, sign_off_binding


@pytest.fixture
def w():
    world = DeskWorld()
    world.save()
    return world


def code(fn, *a, **k):
    with pytest.raises(PublishError) as e:
        fn(*a, **k)
    return e.value.code


def publish_call(w, sid=FDR):
    c = w.claims(sid)
    b = publish_binding(w.row(), w.row().sign_offs)
    return c, D, b[2], w.ticket(c, b)


def boom(*_a, **_k):
    raise OSError("down")


def once(w, publish_id):
    assert [e["publishId"] for e in w.index()["published"]] == [publish_id] and list(w.store.records) == [publish_id]
    assert w.actions().count("country_pack.publish") == 1


# --- a retry publishes once ----------------------------------------------------------------------------------------
def test_the_same_request_again_gives_the_same_publish(w):
    w.both_sign()
    call = publish_call(w)
    first = w.desk.publish(*call)
    assert w.desk.publish(*call) == {**first, "replayed": True}
    assert w.publish_as(ACC) == {**first, "replayed": True}  # the other signer, a new code
    once(w, first["publishId"])


def test_a_lost_answer_is_found_in_the_index(w):
    w.both_sign()
    commit = w.store.commit_publish

    def lands_then_times_out(*a):
        commit(*a)
        raise TimeoutError
    w.store.commit_publish = lands_then_times_out
    out = w.publish_as(FDR)
    once(w, out["publishId"])


def test_an_unknown_outcome_is_said_and_the_retry_publishes_nothing_new(w):
    w.both_sign()
    commit, read = w.store.commit_publish, w.store.latest_index

    def lands_and_the_store_goes_away(*a):
        commit(*a)
        w.store.latest_index = boom
        raise TimeoutError
    w.store.commit_publish = lands_and_the_store_goes_away
    assert code(w.publish_as, FDR) == "PP-041"
    w.store.commit_publish, w.store.latest_index = commit, read
    out = w.publish_as(FDR)
    assert out["replayed"] is True
    once(w, out["publishId"])


def test_a_version_withdrawn_before_the_answer_is_not_called_published(w):
    w.both_sign()
    commit = w.store.commit_publish

    def lands_and_is_withdrawn(*a):
        commit(*a)
        idx = w.index()
        idx["withdrawn"].append({**idx["published"].pop(), "reasonRef": "r:1"})  # the list it is in decides, not its id
        w.store.indexes["SA"] = canonical(idx)
        raise TimeoutError
    w.store.commit_publish = lands_and_is_withdrawn
    assert code(w.publish_as, FDR) == "PP-041"


def test_a_store_that_wrote_nothing_can_be_tried_again_with_a_new_code(w):
    w.both_sign()
    commit, w.store.commit_publish = w.store.commit_publish, boom
    call = publish_call(w)
    assert code(w.desk.publish, *call) == "PP-041" and w.index() is None
    w.store.commit_publish = commit
    assert code(w.desk.publish, *call) == "PP-013"  # the first code is used up
    out = w.publish_as(FDR)
    assert out["replayed"] is False and list(w.store.records) == [out["publishId"]]


WHERE = {  # the last step the second signer has done when the first one's publish lands
    "nothing": ("pub", "check_publish", 1), "first look": ("step_up", "spend", 1), "code": ("pub", "check_publish", 2),
    "second look": ("pub", "publish", 1), "audit entry": ("store", "commit_publish", 1),
}


@pytest.mark.parametrize("where", sorted(WHERE))
def test_both_signers_hear_published_wherever_the_first_one_lands(w, where):
    """Two real threads: the second signer is held at one step until the first has published."""
    w.both_sign()
    part, name, nth = WHERE[where]
    holder = {"pub": w.pub, "step_up": w.desk.step_up, "store": w.store}[part]
    real, seen, held, go = getattr(holder, name), [], threading.Event(), threading.Event()

    def wait_here(*a, **k):
        if threading.current_thread().name == "second":
            seen.append(1)
            if len(seen) == nth:
                held.set()
                assert go.wait(10)
        return real(*a, **k)
    setattr(holder, name, wait_here)
    calls, out = {"first": publish_call(w, FDR), "second": publish_call(w, ACC)}, {}

    def ask(who):
        try:
            out[who] = w.desk.publish(*calls[who])
        except PublishError as e:
            out[who] = e.code
    first, second = (threading.Thread(target=ask, args=(n,), name=n) for n in ("first", "second"))
    second.start()
    assert held.wait(10)
    first.start()
    first.join(10)
    go.set()
    second.join(10)
    assert out == {"first": {"status": "published", "publishId": w.index()["published"][0]["publishId"], "replayed": False},
                   "second": {**out["first"], "replayed": True}}
    assert len(w.index()["published"]) == 1 and len(w.store.records) == 1


def test_two_signers_racing_freely_both_hear_published_once():
    before = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    try:
        for _ in range(40):
            w = DeskWorld()
            w.save()
            w.both_sign()
            calls, start, out = [publish_call(w, FDR), publish_call(w, ACC)], threading.Barrier(2, timeout=10), []

            def ask(call, w=w, start=start, out=out):
                start.wait()
                try:
                    out.append(w.desk.publish(*call))
                except PublishError as e:
                    out.append(e.code)
            threads = [threading.Thread(target=ask, args=(c,)) for c in calls]
            [t.start() for t in threads]
            [t.join(15) for t in threads]
            ids = [e["publishId"] for e in w.index()["published"]]
            assert len(ids) == 1 and list(w.store.records) == ids
            assert [(o["status"], o["publishId"]) for o in out] == [("published", ids[0])] * 2, out
            assert sorted(o["replayed"] for o in out) == [False, True]
    finally:
        sys.setswitchinterval(before)


def test_a_draft_changed_and_published_meanwhile_is_not_called_the_one_that_was_asked_for(w):
    w.both_sign()
    call, spend = publish_call(w), w.desk.step_up.spend

    def then(*a):
        out = spend(*a)
        w.desk.step_up.spend = spend
        w.save(seq=w.row().seq, edits=[])
        w.both_sign()
        w.publish_as(FDR)
        return out
    w.desk.step_up.spend = then
    assert code(w.desk.publish, *call) == "PP-025" and len(w.index()["published"]) == 1


def test_a_refused_publish_with_the_index_away_is_an_unknown_outcome(w):
    w.both_sign()
    read = w.store.latest_index

    def refuse(*_a, **_k):
        w.store.latest_index = boom
        raise PublishError("PP-021")
    w.pub.publish = refuse
    assert code(w.publish_as, FDR) == "PP-041"
    w.store.latest_index = read


def test_two_signers_publishing_at_once_publish_once(w):
    w.both_sign()
    calls = [publish_call(w, FDR), publish_call(w, ACC)]
    gate, commit, out = threading.Barrier(2, timeout=10), w.store.commit_publish, []
    lock = threading.Lock()

    def together(*a):
        gate.wait()
        with lock:
            commit(*a)
    w.store.commit_publish = together
    threads = [threading.Thread(target=lambda c=c: out.append(w.desk.publish(*c))) for c in calls]
    [t.start() for t in threads]
    [t.join(15) for t in threads]
    assert len(out) == 2 and len({o["publishId"] for o in out}) == 1
    assert len(w.index()["published"]) == 1 and len(w.store.records) == 1


# --- the audit entry comes first ------------------------------------------------------------------------------------------
def test_without_an_audit_entry_nothing_is_signed_or_published(w):
    w.audit.fail = True
    assert code(w.sign_as, ACC, "market_accountant") == "PP-030" and w.row().sign_offs == ()
    w.audit.fail = False
    w.both_sign()
    w.audit.fail = True
    assert code(w.publish_as, FDR) == "PP-030" and w.index() is None
    assert code(w.save, seq=w.row().seq) == "PP-030" and len(w.row().sign_offs) == 2


def test_the_audit_entries_name_the_person_the_step_up_and_the_content(w):
    w.both_sign()
    w.publish_as(FDR)
    signed = [e for e in w.audit.entries.values() if e["action"] == "country_pack.sign_off"]
    refs = [s.record["mfa"]["assertionRef"] for s in w.row().sign_offs]
    assert [(e["actor"]["subject"], e["role"], e["stepUpRef"]) for e in signed] == [
        (ACC, "market_accountant", refs[0]), (FDR, "founder", refs[1])]
    assert all(e["statementDigest"] == w.row().draft.statement_digest and e["draftId"] == D for e in signed)
    pub = next(e for e in w.audit.entries.values() if e["action"] == "country_pack.publish")
    assert pub["draftId"] == D and pub["actor"]["subject"] == FDR and pub["stepUpRef"].startswith("stepup:") and pub["stepUpRef"] not in refs


@pytest.mark.parametrize("first", "-_a")
def test_every_token_id_identity_can_make_signs_and_publishes(w, first, monkeypatch):
    """A token id is URL-safe base64, so it can begin with `-` or `_`, which a contract `ref` cannot."""
    ids, make = {}, secrets.token_urlsafe
    monkeypatch.setattr(secrets, "token_urlsafe", lambda n=32: first + make(n)[1:])
    for sid, role in ((ACC, "market_accountant"), (FDR, "founder")):
        c = w.claims(sid)
        assert c.token_id[0] == first
        ids[sid] = "jti:" + c.token_id
        w.sign_as(sid, role, claims=c)
    w.publish_as(FDR, claims=c)
    named = [(e["actor"]["subject"], e["actor"]["tokenId"]) for e in w.audit.entries.values() if e["action"] != "country_pack.draft_saved"]
    assert named == [(ACC, ids[ACC]), (FDR, ids[FDR]), (FDR, ids[FDR])]


def test_every_refusal_is_noted_once_and_a_dead_log_changes_no_answer(w):
    c, b = w.claims(ACC), sign_off_binding(w.row(), "market_accountant")
    w.refused.clear()
    w.audit.fail = True
    assert code(w.desk.sign_off, c, D, b[2], w.ticket(c, b)) == "PP-030"
    (n,) = w.refused
    assert (n["action"], n["code"], n["subject"], n["draftId"], n["stepUpSpent"]) == ("sign_off", "PP-030", ACC, D, True)
    assert n["stepUpRef"].startswith("stepup:")
    w.refused.clear()
    w.audit.fail, typed = False, "a password typed in the wrong field"
    assert code(w.desk.sign_off, c, D, b[2], typed) == "PP-013"
    assert w.refused[0]["stepUpRef"] is None and w.refused[0]["stepUpSpent"] is False  # not even its hash is kept
    w.desk.refusals = boom
    assert code(w.desk.sign_off, c, D, b[2], typed) == "PP-013"


# --- saving a sign-off ----------------------------------------------------------------------------------------------------------
def test_a_sign_off_whose_answer_was_lost_counts_once(w):
    put = w.drafts.put

    def lands_then_times_out(*a):
        put(*a)
        raise TimeoutError
    w.drafts.put = lands_then_times_out
    assert w.sign_as(ACC, "market_accountant") == {"status": "signed"}
    w.drafts.put = boom
    assert w.sign_as(ACC, "market_accountant") == {"status": "signed"}  # a retry writes nothing
    assert w.signed_by() == [("market_accountant", ACC)] and w.actions().count("country_pack.sign_off") == 1


def test_a_sign_off_that_was_not_saved_does_not_count(w):
    put, w.drafts.put = w.drafts.put, boom
    assert code(w.sign_as, ACC, "market_accountant") == "PP-041" and w.row().sign_offs == ()
    w.drafts.put = put
    w.sign_as(ACC, "market_accountant")
    assert w.signed_by() == [("market_accountant", ACC)]


def test_two_sign_offs_at_once_keep_the_first_and_refuse_the_second(w):
    """Two accounts of one person could otherwise each see the other place still empty."""
    put, seen = w.drafts.put, []

    def another_write_first(seq, row):
        if not seen:
            seen.append(1)
            put(seq, dataclasses.replace(row, sign_offs=()))
        put(seq, row)
    w.drafts.put = another_write_first
    assert code(w.sign_as, ACC, "market_accountant") == "PP-025" and w.row().sign_offs == ()
    with pytest.raises(DraftConflict):
        put(1, w.row())


# --- something changes while identity answers ----------------------------------------------------------------------------------------
CHANGES = {
    "draft": (lambda w: w.save(seq=w.row().seq, edits=[]), {"sign_off": "PP-025", "publish": "PP-012"}),
    "caller_disabled": (lambda w: w.set_staff(FDR, active=False), "PP-017"),
    "caller_session_ended": (lambda w: w.idn.revoke_staff_sessions(FDR), "PP-017"),
    "caller_off_roster": (lambda w: w.trusted.founders.pop(FDR), "PP-017"),
    "same_person": (lambda w: w.link(FDR, ACC), "PP-011"),
}


@pytest.mark.parametrize("act", ["sign_off", "publish"])
@pytest.mark.parametrize("what", sorted(CHANGES))
def test_a_change_while_the_code_is_checked_stops_the_act(w, act, what):
    w.sign_as(ACC, "market_accountant")
    if act == "publish":
        w.sign_as(FDR, "founder")
    change, want = CHANGES[what]
    spend, signed = w.desk.step_up.spend, w.actions().count("country_pack.sign_off")

    def then(*a):
        out = spend(*a)
        change(w)
        return out
    w.desk.step_up.spend = then
    fn = w.publish_as if act == "publish" else lambda: w.sign_as(FDR, "founder")
    assert code(fn) == (want[act] if isinstance(want, dict) else want)
    assert w.index() is None and "country_pack.publish" not in w.actions()
    assert w.actions().count("country_pack.sign_off") == signed  # not even tried
    assert act == "publish" or ("founder", FDR) not in w.signed_by()


def test_the_other_signer_leaving_while_the_code_is_checked_stops_the_publish(w):
    w.both_sign()
    spend = w.desk.step_up.spend

    def then(*a):
        out = spend(*a)
        w.set_staff(ACC, active=False)
        return out
    w.desk.step_up.spend = then
    assert code(w.publish_as, FDR) in ("PP-012", "PP-025") and w.index() is None


# --- a part that does not answer -----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("break_it, want", [
    (lambda w: setattr(w.repo, "get_staff", boom), "PP-032"),
    (lambda w: setattr(w.trusted, "founder_login", boom), "PP-032"),
    (lambda w: setattr(w.idn, "same_human_as_any", boom), "PP-032"),
    (lambda w: setattr(w.repo, "founder_ids", boom), "PP-032"),
    (lambda w: setattr(w.idn, "same_human_as_any", lambda *_: None), "PP-032"),
    (lambda w: setattr(w.desk.step_up, "spend", boom), "PP-032"),
    (lambda w: setattr(w.drafts, "get", boom), "PP-031"),
    (lambda w: setattr(w.store, "latest_index", boom), "PP-031"),
])
def test_a_part_that_does_not_answer_refuses(w, break_it, want):
    w.both_sign()
    call = publish_call(w)
    break_it(w)
    assert code(w.desk.publish, *call) == want
    assert w.store.indexes == {}


# --- drafts --------------------------------------------------------------------------------------------------------------------------------
def test_a_published_draft_is_closed(w):
    w.both_sign()
    w.publish_as(FDR)
    assert code(w.save, seq=w.row().seq) == "PP-024"
    v = w.view(FDR)
    assert (v["status"], v["publishedAt"] is not None, len(v["signOffs"])) == ("published", True, 2)
    w.set_staff(ACC, active=False)
    assert len(w.view(FDR)["signOffs"]) == 2  # what was published stays as it was signed
    assert code(w.sign_as, ACC2, "market_accountant") == "PP-024" and len(w.row().sign_offs) == 2


def test_a_withdrawn_version_is_shown_as_withdrawn_and_not_published_again(w):
    w.both_sign()
    w.publish_as(FDR)
    idx = w.index()
    gone = idx["published"].pop()
    idx["withdrawn"].append({"version": gone["version"], "contentDigest": gone["contentDigest"], "reasonRef": "r:1"})
    w.store.indexes["SA"] = canonical(idx)
    assert w.view(FDR)["status"] == "withdrawn"
    assert code(w.publish_as, FDR) == "PP-021" and json.loads(w.store.indexes["SA"])["published"] == []


@pytest.mark.parametrize("kw", [
    dict(draft_id="has/slash"), dict(draft_id=""), dict(notes={"other": "x"}), dict(notes={EVIDENCE[0]["id"]: ""}),
    dict(notes={EVIDENCE[0]["id"]: "x" * 201}), dict(notes={EVIDENCE[0]["id"]: "a\u202eb"}), dict(draft_id="new", seq=-1),
])
def test_a_draft_needs_a_plain_id_and_one_note_per_evidence_item(w, kw):
    assert code(w.save, **{"draft_id": "x-1", **kw}) == "PP-001"


def test_a_draft_stays_inside_the_limits_the_screen_reads(w):
    e = [{"id": f"evidence:sa:{i:03}", "sha256": "sha256:" + "ab" * 32} for i in range(101)]
    n = {x["id"]: "\U0001F4C4" * 200 for x in e}
    assert code(w.save, draft_id="x-1", evidence_refs=e, notes=n) == "PP-001"
    w.save(draft_id="x-1", evidence_refs=e[:100], notes={x["id"]: n[x["id"]] for x in e[:100]})
    many = [{"file": "pack.json", "path": f"k{i}", "op": "set", "value": "v"} for i in range(10_001)]
    assert code(w.save, draft_id="x-2", edits=many) == "PP-001"


def test_a_draft_is_saved_only_over_the_one_that_was_read(w):
    tried = w.actions()
    assert code(w.save, seq=0) == "PP-025" and code(w.save, seq=5) == "PP-025" and w.row().seq == 1
    assert w.actions() == tried


def test_only_a_signer_of_the_country_prepares_a_draft(w):
    w.trusted.accountants[("AE", OTHER)] = "Accountant of another country"
    assert code(w.save, OTHER, seq=1) == "PP-010" and code(w.save, OTHER, draft_id="new") == "PP-010"
    assert w.row().seq == 1 and w.row("new") is None


# --- the request ----------------------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("raw", [b"", b"[]", b"null", b"{", b'{"digest":1,"ticket":"x"}', b'{"digest":"x"}', b"\xff",
                                 b'{"digest":"a","digest":"b","ticket":"c"}', b'{"digest":"a","ticket":"b","signature":[]}',
                                 b'{"digest":"a","ticket":"' + b"x" * 20000 + b'"}'])
def test_a_request_that_is_not_the_agreed_shape_is_refused(w, raw):
    for call in (w.routes.sign_off, w.routes.publish):
        w.refused.clear()
        assert call(w.claims(FDR), D, raw) == (400, {"code": "PP-001"})
        (n,) = w.refused
        assert (n["code"], n["subject"], n["draftId"], n["stepUpRef"], n["stepUpSpent"]) == ("PP-001", FDR, D, None, False)


def test_the_answer_carries_a_code_and_nothing_else(w):
    assert w.routes.list(None) == (403, {"code": "PP-017"})
    w.drafts.get = boom
    status, out = w.routes.publish(w.claims(FDR), D, b'{"digest":"a","ticket":"b"}')
    assert (status, out) == (503, {"code": "PP-031"})
