"""PLT-047: the review-queue decision asks identity at decision time whether the reviewer is the same human as the
author or anyone involved (link group in either direction, or a shared verified channel), failing closed on a lookup
error; and the hold and evidence routes serve service tokens by an explicit rule. Synthetic data only."""
from rq_support import BP, World, code

from identity import Channel, Person, PrincipalKind, StaffIdentity, VerifiedWorkload

ISSUER = "https://workload.example.test"


def row(w, sid, **kw):
    w.repo._store_staff(StaffIdentity(sid, sid, mfa_enrolled=True, **kw))  # unchecked test write


def service(w, sid, roles, wid=None):
    w.idn.workload_issuers = frozenset({ISSUER})
    wid = wid or f"wl-{sid}"
    w.repo.put_staff(StaffIdentity(sid, sid, kind=PrincipalKind.SERVICE, workload_id=wid))
    w.roles.map[sid] = roles
    tok = w.idn.issue_service_token(sid, workload=VerifiedWorkload(wid, ISSUER, w.clock.t + 300), auth_time=w.clock.t)
    return w.idn.verify_service_token(tok.access_token)


def appended(w, iid):
    return len(w.q._logs[iid])


# ----- same person at decision time ---------------------------------------------------------------------------------
def test_reviewer_linked_to_author_is_refused_even_if_host_omits_the_link(w):
    row(w, "s-author2", linked_staff_ids=frozenset({"s-rev1"}))  # one-way link, author side
    iid = w.submit(author="s-author2", linked_staff=())           # the host did not list s-rev1
    n = appended(w, iid)
    assert code(lambda: w.claim(iid)) == "RQ-007"
    assert appended(w, iid) == n
    w.claim(iid, sid="s-rev2")
    w.decide(iid, sid="s-rev2")  # an unrelated reviewer still decides


def test_link_made_after_claim_blocks_the_decision(w):
    iid = w.submit(kind="component_request", involved=("s-author",))
    w.claim(iid)
    row(w, "s-rev1", linked_staff_ids=frozenset({"s-author"}))  # linked after the claim
    n = appended(w, iid)
    assert code(lambda: w.decide(iid, kind="component_request")) == "RQ-007"
    assert appended(w, iid) == n


def test_shared_verified_channel_with_an_involved_staff_member(w):
    ch = Channel("email", "one@example.test")
    row(w, "s-rev1", verified_channels=frozenset({ch}))
    row(w, "s-req", verified_channels=frozenset({Channel("email", "ONE@example.test")}))
    iid = w.submit(kind="component_request", involved=("s-req",))
    assert code(lambda: w.claim(iid)) == "RQ-007"


def test_involved_customer_person_sharing_a_channel(w):
    ch = Channel("email", "owner@example.test")
    w.repo.put_person(Person("p-9", "p-9", frozenset({ch})))
    row(w, "s-rev1", verified_channels=frozenset({ch}))
    iid = w.submit(kind="simulation_signoff", involved=("p-9",))
    assert code(lambda: w.claim(iid)) == "RQ-007"


def test_link_lookup_error_fails_closed_on_claim_decide_and_clear_hold(w):
    iid = w.submit(hold=True)
    w.claim(iid)
    row(w, "s-rev1", linked_staff_ids=frozenset({"s-gone"}))  # dangling link: unreadable group
    assert code(lambda: w.decide(iid, decision="rejected", note="no")) == "RQ-007"
    row(w, "s-rev2", linked_staff_ids=frozenset({"s-gone"}))
    assert code(lambda: w.clear_hold(iid)) == "RQ-007"
    iid2 = w.submit(ref="bp-2")
    assert code(lambda: w.claim(iid2, sid="s-rev2")) == "RQ-007"


def test_store_error_in_the_lookup_fails_closed(w):
    iid = w.submit()

    def boom(*a, **k):
        raise RuntimeError("store down")
    w.repo.staff_linking_to = boom
    assert code(lambda: w.claim(iid)) == "RQ-007"


def test_clear_hold_by_the_authors_other_account_is_refused(w):
    row(w, "s-author2")
    iid = w.submit(author="s-author2", hold=True)
    row(w, "s-rev2", linked_staff_ids=frozenset({"s-author2"}))
    assert code(lambda: w.clear_hold(iid)) == "RQ-007"


def test_refusal_is_audited_with_reason(w):
    row(w, "s-author2", linked_staff_ids=frozenset({"s-rev1"}))
    iid = w.submit(author="s-author2")
    code(lambda: w.claim(iid))
    last = [e for e in w.audit.events() if e.action == "review.claim"][-1]
    assert last.code == "RQ-007" and "same_person" in last.detail


# ----- explicit service-token rule ----------------------------------------------------------------------------------
def test_hold_issuer_service_may_hold(w):
    svc = service(w, "svc-scan", ("hold_issuer",))
    iid = w.submit()
    w.q.hold_item(svc, tenant_id="t-a", item_id=iid, reason="scan")
    assert w.q.get(w.claims("s-rev1"), tenant_id="t-a", item_id=iid)["hold"] is True


def test_evidence_reader_service_may_read_evidence(w):
    svc = service(w, "svc-bpl", ("evidence_reader",))
    iid = w.submit()
    w.claim(iid)
    w.decide(iid)
    ev = w.q.verify_evidence(svc, tenant_id="t-a", item_id=iid, current_content=BP)
    assert ev["eligible"] is True
    assert w.q.gate_evidence(svc, tenant_id="t-a", item_id=iid, current_content=BP)["eligible"] is True
    assert w.q.team_reviewed_evidence(svc, tenant_id="t-a", subject_ref="bp-1",
                                      required={"blueprint_draft": BP})["eligible"] is True


def test_service_is_refused_on_human_routes(w):
    svc = service(w, "svc-all", ("evidence_reader", "hold_issuer"))
    iid = w.submit(hold=True)
    for fn in (lambda: w.q.claim(svc, tenant_id="t-a", item_id=iid),
               lambda: w.q.release(svc, tenant_id="t-a", item_id=iid),
               lambda: w.q.clear_hold(svc, tenant_id="t-a", item_id=iid),
               lambda: w.q.decide(svc, tenant_id="t-a", item_id=iid, decision="rejected", checklist={}, note="x",
                                  current_content=BP),
               lambda: w.q.get(svc, tenant_id="t-a", item_id=iid),
               lambda: w.q.list_items(svc)):
        assert code(fn) == "RQ-003"


def test_service_role_must_match_the_route(w):
    reader = service(w, "svc-bpl", ("evidence_reader",))
    holder = service(w, "svc-scan", ("hold_issuer",))
    iid = w.submit()
    assert code(lambda: w.q.hold_item(reader, tenant_id="t-a", item_id=iid, reason="scan")) == "RQ-003"
    assert code(lambda: w.q.gate_evidence(holder, tenant_id="t-a", item_id=iid, current_content=BP)) == "RQ-003"


def test_service_holding_a_human_role_is_refused(w):
    svc = service(w, "svc-bad", ("evidence_reader", "team_reviewer"))
    iid = w.submit()
    assert code(lambda: w.q.gate_evidence(svc, tenant_id="t-a", item_id=iid, current_content=BP)) == "RQ-003"


def test_service_token_dies_with_its_account(w):
    svc = service(w, "svc-bpl", ("evidence_reader",))
    iid = w.submit()
    w.repo.bump_staff_session("svc-bpl", None)
    assert code(lambda: w.q.gate_evidence(svc, tenant_id="t-a", item_id=iid, current_content=BP)) == "RQ-003"


def test_human_row_with_service_kind_claims_mismatch_is_refused(w):
    svc = service(w, "svc-bpl", ("evidence_reader",))
    # the account turns human again: the service token must stop working
    w.repo._store_staff(StaffIdentity("svc-bpl", "svc-bpl", mfa_enrolled=True,
                                      session_version=w.repo.get_staff("svc-bpl").session_version))
    iid = w.submit()
    assert code(lambda: w.q.gate_evidence(svc, tenant_id="t-a", item_id=iid, current_content=BP)) == "RQ-003"


# ----- review of #629 (Eldon line-by-line, items 8 and 11) -----------------------------------------------------------
def _fake_claims(w, monkeypatch, **changes):
    import dataclasses
    import types

    import reviewqueue.queue as q
    monkeypatch.setattr(q, "check_live", lambda *a: None)
    real = w.claims("s-rev1")
    fake = types.SimpleNamespace(**{f.name: getattr(real, f.name) for f in dataclasses.fields(real)})
    for k, v in changes.items():
        setattr(fake, k, v)
    return fake


def test_non_bool_identity_answer_refuses(w):
    iid = w.submit()
    w.idn.same_human_as_any = lambda *a: "no"
    assert code(lambda: w.claim(iid)) == "RQ-007"


def test_agent_kind_claims_are_refused(w, monkeypatch):
    fake = _fake_claims(w, monkeypatch, kind=PrincipalKind.AGENT)
    iid = w.submit()
    assert code(lambda: w.q.gate_evidence(fake, tenant_id="t-a", item_id=iid, current_content=BP)) == "RQ-003"
    assert code(lambda: w.q.hold_item(fake, tenant_id="t-a", item_id=iid, reason="scan")) == "RQ-003"
    assert code(lambda: w.q.get(fake, tenant_id="t-a", item_id=iid)) == "RQ-003"


def test_human_token_without_mfa_is_recorded_as_mfa(w, monkeypatch):
    fake = _fake_claims(w, monkeypatch, mfa_satisfied=False)
    iid = w.submit()
    assert code(lambda: w.q.get(fake, tenant_id="t-a", item_id=iid)) == "RQ-003"
    last = [e for e in w.audit.events() if e.action == "review.get"][-1]
    assert "why=mfa" in last.detail
