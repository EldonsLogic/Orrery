"""CMP-047: the evidence and the review reference of a draft are fixed at its first sign-off. The second sign-off and the
publication find the same ones or refuse, and all three write them into the audit trail. Each step works on its own copy of
what it was given. Fictional data."""
import copy
import dataclasses
import json

import pytest
from pp_support import ACC, EDITS, EVIDENCE, FDR, World, schema_errors

from packpublish import Actor, PublishError
from packpublish.canon import canonical, content_digest, digest, file_entries

KINDS = {"scheduled": {}, "urgent": {"change_kind": "urgent", "review_ref": "review:sa:1"}}
MORE = {"id": "evidence:sa:0.2.0:02", "sha256": "sha256:" + "cd" * 32}
OTHER = {"another evidence id": {"evidence_refs": ({**EVIDENCE[0], "id": MORE["id"]},)},
         "another evidence digest": {"evidence_refs": ({**EVIDENCE[0], "sha256": MORE["sha256"]},)},
         "one more evidence": {"evidence_refs": (*EVIDENCE, MORE)},
         "another review": {"review_ref": "review:sa:2"}}
CASES = [(k, o) for k in KINDS for o in OTHER if (k, o) != ("scheduled", "another review")]
WHO = {ACC: "market_accountant", FDR: "founder"}
ACTOR = Actor(FDR, "tok-1")


def refused(code, call):
    with pytest.raises(PublishError) as e:
        call()
    assert e.value.code == code


def state(w):
    return copy.deepcopy((w.store.indexes, w.store.records, w.store.bindings, w.audit.entries))


def during(port, method, act):
    """`act` runs while the workflow waits for the answer of this port."""
    real = getattr(port, method)

    def call(*a):
        act()
        return real(*a)
    setattr(port, method, call)


ACTIONS = {"country_pack.sign_off.requested": "requested", "country_pack.sign_off": "counts",
           "country_pack.sign_off.refused": "refused"}


def trail(w):
    """The sign-offs as the audit trail alone shows them."""
    out = {name: {} for name in ACTIONS.values()}
    for key, e in w.audit.entries.items():
        if e["action"] in ACTIONS:
            out[ACTIONS[e["action"]]][key] = e
    return out


def references(entry):
    return entry["reviewRef"], entry["evidenceRefs"]


# the same references at every step -----------------------------------------------------------------------------

@pytest.mark.parametrize("first,second", [(ACC, FDR), (FDR, ACC), (ACC, ACC)])
@pytest.mark.parametrize("kind,other", CASES)
def test_a_later_sign_off_with_other_references_is_refused(kind, other, first, second):
    w = World()
    d = w.draft(**KINDS[kind])
    w.sign(d, first, WHO[first])
    before, late = state(w), dataclasses.replace(d, **OTHER[other])
    refused("PP-023", lambda: w.sign(late, second, WHO[second]))
    assert state(w)[:3] == before[:3]  # nothing is stored, and the try is in the trail with what it named
    t = trail(w)
    [no], [counts] = t["refused"].values(), t["counts"].values()
    assert (no["actor"]["subject"], no["reason"]) == (second, "PP-023")
    assert references(no) == (late.review_ref, list(late.evidence_refs)) != references(counts)
    _, r = w.publish(d)  # the draft itself is not harmed
    assert r["record"]["evidenceRefs"] == EVIDENCE


@pytest.mark.parametrize("kind,other", CASES)
def test_a_publication_with_other_references_is_refused(kind, other):
    w = World()
    d = w.draft(**KINDS[kind])
    sos, before = w.signed(d), state(w)
    refused("PP-023", lambda: w.pub.publish("req-1", dataclasses.replace(d, **OTHER[other]), sos, ACTOR))
    assert state(w) == before
    _, r = w.publish(d, sos=sos)
    assert r["record"]["evidenceRefs"] == EVIDENCE
    assert r["record"]["followUp"].get("reviewRef") == KINDS[kind].get("review_ref")
    assert schema_errors("record", r["record"]) == []


@pytest.mark.parametrize("kind,other", CASES)
def test_two_first_sign_offs_at_once_fix_one_set_of_references(kind, other):
    w = World()
    d = w.draft(**KINDS[kind])
    late, step = dataclasses.replace(d, **OTHER[other]), []

    def meanwhile():
        if not step:  # the late one has looked, and nothing was fixed yet
            step.append(1)
            w.sign(d, FDR, "founder")
    during(w.audit, "write", meanwhile)
    refused("PP-023", lambda: w.sign(late, ACC, "market_accountant"))
    held = w.store.bindings[d.statement_digest]
    assert held["binding"]["evidenceRefs"] == EVIDENCE and held["signers"] == [FDR]
    assert all(b["binding"]["evidenceRefs"] == EVIDENCE for b in w.store.bindings.values())
    late = w.pub._signoff(d, "signoff:x", WHO[ACC], ACC, w.mfa(ACC), None)  # made, but not on record in the store
    refused("PP-026", lambda: w.pub.publish("req-1", d, [late, w.sign(d, FDR, "founder")], ACTOR))
    w.publish(d)


def test_a_twin_with_other_content_in_the_same_moment_does_not_count():
    """Other content is another draft in the store, so only the references of the version tell the two apart."""
    w = World()
    d, step = w.draft(), []
    late = dataclasses.replace(w.draft(edits=EDITS[:1]), evidence_refs=(MORE,))
    assert late.statement_digest != d.statement_digest

    def meanwhile():
        if not step:  # the late one has its audit entry, and nothing was fixed yet
            step.append(1)
            w.sign(d, FDR, "founder")
    during(w.store, "bind_draft", meanwhile)
    refused("PP-023", lambda: w.sign(late, ACC, "market_accountant"))
    assert step and late.statement_digest not in w.store.bindings
    [no] = trail(w)["refused"].values()
    assert (no["actor"]["subject"], no["reason"]) == (ACC, "PP-023")


def test_the_same_request_with_other_references_is_another_request():
    w = World()
    d = w.draft()
    sos = w.signed(d)
    w.publish(d, sos=sos)
    refused("PP-040", lambda: w.pub.publish("req-1", dataclasses.replace(d, **OTHER["one more evidence"]), sos, ACTOR))
    assert w.pub.publish("req-1", d, sos, ACTOR)["replayed"]


def test_other_references_need_a_new_draft_also_after_a_withdrawal():
    w = World()
    w.publish()
    base = w.last_files
    d, _ = w.publish(w.draft(base=base, version="0.3.0"), rid="req-2")
    c = w.pub.propose_change(kind="withdrawal", country="SA", target={"version": "0.3.0"}, reason_ref="reason:1")
    w.pub.apply_change("req-3", c, [w.pub.sign_change(c, role=r, signer_id=s, mfa=w.mfa(s)) for s, r in WHO.items()], ACTOR)
    other = dataclasses.replace(d, **OTHER["another evidence id"])
    held = copy.deepcopy(w.store.bindings)
    refused("PP-023", lambda: w.sign(other, ACC, "market_accountant"))
    assert w.store.bindings == held
    new = w.pub.draft(base_files=d.files, edits=EDITS[:1], evidence_refs=[MORE], new_version="0.4.0")
    _, r = w.publish(new, rid="req-4")
    assert r["record"]["evidenceRefs"] == [MORE]
    assert {k: v for k, v in w.store.bindings.items() if k in held} == held and len(w.store.bindings) == len(held) + 2


@pytest.mark.parametrize("first,then", [("scheduled", "urgent"), ("urgent", "scheduled")])
def test_another_kind_of_change_does_not_open_the_references_again(first, then):
    """The references belong to the version. An urgent change needs a review reference and a scheduled one has none, so
    a change of kind after the first sign-off takes a new version."""
    w = World()
    d = w.draft(**KINDS[first])
    w.sign(d, ACC, "market_accountant")
    before = state(w)
    for other in (w.draft(**KINDS[then]), dataclasses.replace(w.draft(**KINDS[then]), evidence_refs=(MORE,))):
        refused("PP-023", lambda: w.pub.signers_on_record(other))
        for who, role in WHO.items():
            refused("PP-023", lambda: w.sign(other, who, role))
    assert state(w)[:3] == before[:3]
    w.publish(d)


def test_changed_content_keeps_the_references_of_its_version():
    w = World()
    w.sign(w.draft(), ACC, "market_accountant")
    changed = w.pub.draft(base_files=w.draft().base_files, edits=EDITS[:1], evidence_refs=EVIDENCE, new_version="0.2.0")
    assert changed.content_digest != w.draft().content_digest
    refused("PP-023", lambda: w.sign(dataclasses.replace(changed, evidence_refs=(MORE,)), FDR, "founder"))
    assert w.pub.signers_on_record(changed) == []  # a sign-off of the content before does not count for this one
    _, r = w.publish(changed)
    assert r["record"]["evidenceRefs"] == EVIDENCE


def test_a_version_whose_references_are_not_on_record_is_not_published():
    w = World()
    d = w.draft()
    sos = w.signed(d)
    [key] = [k for k in w.store.bindings if k != d.statement_digest]
    del w.store.bindings[key]
    refused("PP-026", lambda: w.pub.publish("req-1", d, sos, ACTOR))


# a store that cannot tell --------------------------------------------------------------------------------------

def down():
    raise OSError("store down")


def signers(w):
    """Whose sign-offs count in the store."""
    return [s for b in w.store.bindings.values() for s in b["signers"]]


def test_a_store_that_is_down_refuses_at_every_step():
    for method in ("bind_draft", "count_signer"):
        w = World()
        during(w.store, method, down)
        refused("PP-031", lambda: w.sign(w.draft(), ACC, "market_accountant"))
        assert signers(w) == []
    w = World()
    d = w.draft()
    sos, before = w.signed(d), state(w)
    during(w.store, "draft_binding", down)
    refused("PP-031", lambda: w.pub.publish("req-1", d, sos, ACTOR))
    assert state(w) == before


def test_a_signed_draft_without_a_record_of_both_sign_offs_is_refused():
    w = World()
    d = w.draft()
    sos = w.signed(d)
    w.store.bindings.clear()
    refused("PP-026", lambda: w.pub.publish("req-1", d, sos, ACTOR))
    # lost between the two sign-offs: the second one is on record, the first one is not
    w = World()
    first = w.sign(w.draft(), ACC, "market_accountant")
    w.store.bindings.clear()
    other = dataclasses.replace(w.draft(), **OTHER["another evidence id"])
    sos = [first, w.sign(other, FDR, "founder")]
    refused("PP-026", lambda: w.pub.publish("req-1", other, sos, ACTOR))
    assert w.store.indexes == {}


def held_for(d, **change):
    return {"binding": {"contentDigest": d.content_digest, "reviewRef": None, "evidenceRefs": list(EVIDENCE)},
            "signers": [ACC, FDR], **change}


UNCLEAR = {"yes": lambda d: True, "nothing in it": lambda d: {}, "a text": lambda d: "ok",
           "no signers": lambda d: {"binding": held_for(d)["binding"]},
           "signers in one text": lambda d: held_for(d, signers=ACC + FDR),
           "a signer that is no text": lambda d: held_for(d, signers=[ACC, FDR, {}]),
           "one field more": lambda d: held_for(d, note="x")}


@pytest.mark.parametrize("what", UNCLEAR)
def test_an_unclear_answer_of_the_store_refuses(what):
    for method in ("draft_binding", "bind_draft", "count_signer"):
        w = World()
        d = w.draft()
        sos = w.signed(d)
        setattr(w.store, method, lambda *a: UNCLEAR[what](d))
        if method == "draft_binding":
            refused("PP-031", lambda: w.pub.publish("req-1", d, sos, ACTOR))
        else:
            refused("PP-031", lambda: w.sign(d, ACC, "market_accountant"))
        assert w.store.indexes == {}


def test_the_answer_after_the_write_counts():
    """It has to name this content, these references and this signer; what was asked for is no proof."""
    d = World().draft()
    b = held_for(d)["binding"]
    wrong = ((held_for(d, binding={**b, "contentDigest": "sha256:" + "0" * 64}), "PP-023"),
             (held_for(d, binding={**b, "evidenceRefs": [MORE]}), "PP-023"), (None, "PP-026"))
    for method, answers in (("bind_draft", wrong), ("count_signer", (*wrong, (held_for(d, signers=[FDR]), "PP-026")))):
        for held, code in answers:
            w = World()
            setattr(w.store, method, lambda *a, held=held: held)
            refused(code, lambda: w.sign(d, ACC, "market_accountant"))


def test_the_double_writes_a_binding_once():
    s = World().store
    a, b = {"contentDigest": "a"}, {"contentDigest": "b"}
    assert s.draft_binding("x") is None
    assert s.count_signer("x", a, ACC) is None and s.draft_binding("x") is None  # nothing to count yet
    assert s.bind_draft("x", a) == s.bind_draft("x", b) == {"binding": a, "signers": []}
    assert s.count_signer("x", a, ACC) == s.count_signer("x", a, ACC) == {"binding": a, "signers": [ACC]}
    assert s.count_signer("x", b, FDR) == {"binding": a, "signers": [ACC]}  # other content: nothing is added
    assert s.count_signer("x", a, FDR) == s.draft_binding("x") == {"binding": a, "signers": [ACC, FDR]}
    s.draft_binding("x")["binding"]["contentDigest"] = "c"
    assert s.draft_binding("x")["binding"] == a


# who can fix them, and the audit trail --------------------------------------------------------------------------

def test_a_refused_signer_fixes_nothing():
    w = World()
    d = w.draft()
    for call in (lambda: w.sign(d, "staff:nobody", "market_accountant"), lambda: w.sign(d, ACC, "founder"),
                 lambda: w.sign(d, ACC, "market_accountant", mfa=w.mfa(ACC, ago=301)),
                 lambda: w.pub.sign_off(d, role="founder", signer_id=FDR, mfa=w.mfa(FDR), signature={"format": "x"})):
        with pytest.raises(PublishError):
            call()
    assert w.store.bindings == {} and w.audit.entries == {}


@pytest.mark.parametrize("kind", KINDS)
def test_all_three_steps_write_the_references_into_the_audit_trail(kind):
    w = World()
    d, r = w.publish(w.draft(**KINDS[kind]))
    want, t = (KINDS[kind].get("review_ref"), EVIDENCE), trail(w)
    assert t["refused"] == {} and len(w.audit.entries) == 5
    for signs in (t["requested"], t["counts"]):
        assert {(e["actor"]["subject"], e["role"]) for e in signs.values()} == set(WHO.items())
        for e in signs.values():
            assert references(e) == want and e["contentDigest"] == d.content_digest and e["version"] == "0.2.0"
            assert e["statementDigest"] == d.statement_digest and e["stepUpRef"].startswith("stepup:")
    assert {e["requestedAuditId"] for e in t["counts"].values()} == set(t["requested"])
    assert references(w.audit.entries[r["auditId"]]) == want


def test_the_trail_tells_which_of_two_sign_offs_counts():
    w = World()
    d = w.draft()
    late, step = dataclasses.replace(d, **OTHER["another evidence id"]), []
    during(w.audit, "write", lambda: step or (step.append(1), w.sign(d, FDR, "founder")))
    refused("PP-023", lambda: w.sign(late, ACC, "market_accountant"))
    t = trail(w)
    [counts], [no] = t["counts"].values(), t["refused"].values()
    assert counts["actor"]["subject"] == FDR and references(counts) == (None, EVIDENCE)
    assert no["actor"]["subject"] == ACC and no["evidenceRefs"][0]["id"] == MORE["id"] and no["reason"] == "PP-023"
    assert t["requested"][no["requestedAuditId"]]["actor"]["subject"] == ACC
    assert no["statementDigest"] == counts["statementDigest"] and len(t["requested"]) == 2


@pytest.mark.parametrize("stored", [False, True])
@pytest.mark.parametrize("method", ["bind_draft", "count_signer"])
def test_a_sign_off_that_the_store_did_not_answer_is_complete_only_after_a_retry(method, stored):
    w = World()
    d, mfa, real = w.draft(), w.mfa(ACC), getattr(w.store, method)

    def lost(*a):
        if stored:
            real(*a)
        raise OSError("answer lost")
    setattr(w.store, method, lost)
    refused("PP-031", lambda: w.sign(d, ACC, "market_accountant", mfa=mfa))
    t = trail(w)
    assert len(t["counts"]) == 1 and [e["reason"] for e in t["refused"].values()] == ["PP-031"]
    assert signers(w) == ([ACC] if stored and method == "count_signer" else [])  # in the store only with its entry in the trail
    setattr(w.store, method, real)
    w.now += 5
    w.sign(d, ACC, "market_accountant", mfa=mfa)  # the same step-up is sent again
    t = trail(w)
    [counts], [request] = t["counts"].values(), t["requested"]
    assert counts["requestedAuditId"] == request and len(t["refused"]) == 1 and signers(w) == [ACC]


def test_a_request_refused_again_for_another_reason_keeps_both_reasons():
    """One audit id never carries two bodies, and a refusal is one entry per request and reason."""
    w = World()
    d, mfa, real = w.draft(), w.mfa(ACC), w.store.bind_draft

    def away(*_):
        raise OSError("store away")

    def sign():
        w.now += 5
        return w.sign(d, ACC, "market_accountant", mfa=mfa)  # the same step-up each time: one request
    w.store.bind_draft = away
    refused("PP-031", sign)
    refused("PP-031", sign)
    w.store.bind_draft = real
    w.sign(dataclasses.replace(d, **OTHER["another evidence id"]), FDR, "founder")
    refused("PP-023", sign)
    t = trail(w)
    [request] = [key for key, e in t["requested"].items() if e["actor"]["subject"] == ACC]
    assert [(e["reason"], e["requestedAuditId"]) for e in t["refused"].values()] == [("PP-031", request), ("PP-023", request)]


def test_a_signer_counts_only_after_the_last_audit_entry_is_written():
    """Exactly the entry `country_pack.sign_off` cannot be written, once for each signer."""
    for who in WHO:
        w = World()
        d, real = w.draft(), w.audit.write
        sos = {s: w.pub._signoff(d, f"signoff:{d.pack_id}:{d.version}:{s}", role, s, w.mfa(s), None) for s, role in WHO.items()}
        other = next(s for s in WHO if s != who)
        sos[other] = w.sign(d, other, WHO[other])
        seen = []

        def write(key, e):
            seen.append((e["action"], signers(w)))
            if e["action"] == "country_pack.sign_off":
                raise OSError("audit down")
            real(key, e)
        w.audit.write = write
        refused("PP-030", lambda: w.sign(d, who, WHO[who]))
        assert signers(w) == [other] and ("country_pack.sign_off", [other]) in seen
        assert [e["actor"]["subject"] for e in trail(w)["counts"].values()] == [other]
        assert [(e["actor"]["subject"], e["reason"]) for e in trail(w)["refused"].values()] == [(who, "PP-030")]
        w.audit.write = real
        refused("PP-026", lambda: w.pub.publish("req-1", d, list(sos.values()), ACTOR))
        assert w.store.indexes == {}
        sos[who] = w.sign(d, who, WHO[who])  # the same person signs again
        assert signers(w) == [other, who] and w.pub.publish("req-1", d, list(sos.values()), ACTOR)["record"]


def test_a_sign_off_without_an_audit_entry_does_not_count():
    w = World()
    d, mfa, real = w.draft(), w.mfa(ACC), w.audit.write
    w.audit.fail = True
    refused("PP-030", lambda: w.sign(d, ACC, "market_accountant", mfa=mfa))
    assert w.store.bindings == {}
    w.audit.fail = False

    def only(*actions):
        def write(key, e):
            if e["action"] not in actions:
                raise OSError("audit down")
            real(key, e)
        return write
    w.audit.write = only("country_pack.sign_off.requested")
    refused("PP-030", lambda: w.sign(d, ACC, "market_accountant", mfa=mfa))
    assert trail(w)["counts"] == {} and w.store.bindings == {}  # "nothing was signed" is the whole truth
    w.audit.write = real
    w.sign(d, ACC, "market_accountant", mfa=mfa)
    # a refusal that cannot be written stays the refusal that tells the person what to do
    other = dataclasses.replace(d, **OTHER["another evidence id"])
    w.audit.write = only("country_pack.sign_off.requested")
    refused("PP-023", lambda: w.sign(other, FDR, "founder"))
    w.audit.write = real
    w.now += 5
    w.sign(d, ACC, "market_accountant", mfa=mfa)
    assert [e["actor"]["subject"] for e in trail(w)["counts"].values()] == [ACC]  # a retry is one entry
    w.sign(d, ACC, "market_accountant", mfa=w.mfa(ACC, n=2))
    assert len(trail(w)["counts"]) == 2


def test_a_first_sign_off_without_its_audit_entry_leaves_the_references_open():
    w = World()
    real = w.audit.write

    def write(key, e):
        if e["action"] == "country_pack.sign_off":
            raise OSError("audit down")
        real(key, e)
    w.audit.write = write
    refused("PP-030", lambda: w.sign(w.draft(), ACC, "market_accountant"))
    w.audit.write = real
    corrected = dataclasses.replace(w.draft(), **OTHER["another evidence id"])
    _, r = w.publish(corrected)
    assert r["record"]["evidenceRefs"] == list(corrected.evidence_refs)


def test_every_entry_of_a_sign_off_names_the_session_and_the_draft():
    w = World()
    d, other = w.draft(), dataclasses.replace(w.draft(), **OTHER["another evidence id"])

    def sign(draft, who):
        return w.pub.sign_off(draft, role=WHO[who], signer_id=who, mfa=w.mfa(who), actor=Actor(who, "_t-" + who[-1]), draft_id="sa-020")
    sign(d, ACC)
    refused("PP-023", lambda: sign(other, FDR))
    assert [len(entries) for entries in trail(w).values()] == [2, 1, 1]
    for e in w.audit.entries.values():
        who = e["actor"]["subject"]
        assert e["draftId"] == "sa-020" and e["actor"] == {"kind": "staff", "subject": who, "tokenId": "jti:_t-" + who[-1]}


@pytest.mark.parametrize("actor", [Actor(FDR, "tok-1"), Actor(ACC, "jti:tok-1"), Actor(ACC, ""), {"subject": ACC}])
def test_nobody_signs_with_the_session_of_another_person(actor):
    w = World()
    refused("PP-001", lambda: w.pub.sign_off(w.draft(), role=WHO[ACC], signer_id=ACC, mfa=w.mfa(ACC), actor=actor))
    assert w.store.bindings == {} and w.audit.entries == {}


def test_the_check_before_a_publish_gives_the_refusals_of_the_publish():
    """The desk asks `check_publish` before it takes a step-up, so what cannot work costs nobody a code."""
    w = World()
    d = w.draft()
    sos = w.signed(d)
    before = state(w)
    w.pub.check_publish(d, sos, ACTOR)
    other = dataclasses.replace(d, **OTHER["another evidence id"])
    refused("PP-023", lambda: w.pub.check_publish(other, sos, ACTOR))
    assert state(w) == before and w.pub.signers_on_record(d) == [ACC, FDR]
    refused("PP-023", lambda: w.pub.signers_on_record(other))
    during(w.store, "draft_binding", down)
    refused("PP-031", lambda: w.pub.check_publish(d, sos, ACTOR))
    refused("PP-031", lambda: w.pub.signers_on_record(d))
    w = World()
    late = w.pub._signoff(d, "signoff:x", WHO[ACC], ACC, w.mfa(ACC), None)  # made, but not on record in the store
    refused("PP-026", lambda: w.pub.check_publish(d, [late, w.sign(d, FDR, "founder")], ACTOR))
    assert w.pub.signers_on_record(w.draft(version="0.3.0")) == []


def test_the_two_messages_tell_the_person_what_to_do():
    from packpublish.errors import CODES
    assert "sign the draft again" in CODES["PP-026"] and "new version" in CODES["PP-023"]


# each step uses its own copy ------------------------------------------------------------------------------------

def spoil(d):
    d.files["pack.json"] = d.files["pack.json"].replace(b"half_even", b"half_down")
    d.base_files.clear()
    d.evidence_refs[0]["id"] = "evidence:other"


@pytest.mark.parametrize("port,method", [("trusted", "accountant_name"), ("trusted", "founder_login"),
                                         ("store", "get_request"), ("store", "draft_binding"), ("store", "latest_index"),
                                         ("audit", "write")])
def test_a_publication_takes_nothing_from_the_caller_after_the_check(port, method):
    w = World()
    d = w.draft()
    sos, true = w.signed(d), copy.deepcopy(d)

    def act():
        spoil(d)
        for s in sos:
            s["signedAt"], s["mfa"]["assertionRef"] = "2020-01-01T00:00:00Z", "stepup:other"
    signed = copy.deepcopy(sos)
    during(getattr(w, port), method, act)
    rec = w.pub.publish("req-1", d, sos, ACTOR)["record"]
    assert rec["files"] == file_entries(true.files) and rec["evidenceRefs"] == EVIDENCE
    assert rec["contentDigest"] == content_digest("SA", "sa", "0.2.0", true.files)
    assert sorted(rec["signOffs"], key=lambda s: s["role"]) == sorted(signed, key=lambda s: s["role"])


@pytest.mark.parametrize("port,method", [("trusted", "accountant_name"), ("store", "bind_draft"),
                                         ("store", "count_signer"), ("audit", "write")])
def test_a_sign_off_takes_nothing_from_the_caller_after_the_check(port, method):
    w = World()
    d = w.draft()
    true = copy.deepcopy(d)
    during(getattr(w, port), method, lambda: spoil(d))
    w.sign(d, ACC, "market_accountant")
    assert w.store.bindings[true.statement_digest]["binding"]["evidenceRefs"] == EVIDENCE
    assert [e["evidenceRefs"] for e in w.audit.entries.values()] == [EVIDENCE, EVIDENCE]


def test_the_checked_draft_shares_nothing_with_the_given_one():
    w = World()
    d = w.draft()
    true, checked = copy.deepcopy(d), w.pub._recheck_draft(d)
    spoil(d)
    assert checked == true != d


def test_a_change_takes_nothing_from_the_caller_after_the_check():
    w = World()
    w.publish()
    w.publish(w.draft(base=w.last_files, version="0.3.0"), rid="req-2")
    c = w.pub.propose_change(kind="withdrawal", country="SA", target={"version": "0.3.0"}, reason_ref="reason:1")
    sos = [w.pub.sign_change(c, role=r, signer_id=s, mfa=w.mfa(s)) for s, r in WHO.items()]
    signed = sorted(copy.deepcopy(sos), key=lambda s: s["role"])

    def act():
        c.target["version"] = "0.2.0"
        sos[0]["signedAt"] = "2020-01-01T00:00:00Z"
    during(w.store, "latest_index", act)
    r = w.pub.apply_change("req-3", c, sos, ACTOR)
    assert r["changeRecord"]["target"] == {"version": "0.3.0"} and r["changeRecord"]["signOffs"] == signed
    assert [e["version"] for e in r["index"]["withdrawn"]] == ["0.3.0"]


def test_a_change_list_with_yes_for_one_is_another_list():
    """`1 == True` in Python; the bytes tell them apart."""
    w = World()
    d = w.draft(edits=[{"file": "pack.json", "path": "formats.places", "op": "set", "value": 1}])
    listed = json.loads(canonical(list(d.changes)))
    [k] = [k for k, v in listed[0].items() if v == 1]
    listed[0][k] = True
    assert digest(canonical(listed)) != d.diff_digest
    refused("PP-020", lambda: w.sign(dataclasses.replace(d, changes=tuple(listed)), ACC, "market_accountant"))
