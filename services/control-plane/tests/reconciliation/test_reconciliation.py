import re
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "services" / "control-plane"))

from reconciliation import outbox, owners, reconcile as rc  # noqa: E402
from reconciliation.fakes import FakeApprovals, FakeJournal  # noqa: E402

T, A = "ten_1", "acct_1"
NOOP = lambda *a: None  # noqa: E731


# --- record-owner table ---------------------------------------------------------------------------------------
def _doc_rows():
    text = (ROOT / "docs/architecture/record-ownership.md").read_text()
    rows = {}
    for line in text.splitlines():
        m = re.match(r"^\| ([EPASH]\d+[ab]?) \|", line)
        if m:
            job_col = line.rstrip("|").rsplit("|", 1)[1]
            rows[m.group(1)] = frozenset(re.findall(r"R-[A-Z]+|ERP-029", job_col))
    return rows


def test_table_matches_doc_ids_and_jobs():
    doc = _doc_rows()
    assert set(doc) == set(owners.FACTS)
    assert {f: js for f, (_, js) in owners.FACTS.items()} == doc


def test_table_is_sound_and_guard_refuses_non_owner():
    assert owners.validate_table() == []
    owners.check_write("S4", "seshna.mappings")
    for fact_id, system in [("E1", "seshna.payroll"), ("P1", "engine"), ("A1", "seshna.submission_service"),
                            ("Z9", "engine")]:
        with pytest.raises(owners.NotOwner):
            owners.check_write(fact_id, system)


def test_fact_with_no_chosen_writer_cannot_be_written():
    for system in ("unassigned", "employee_master", "hrms"):
        with pytest.raises(owners.NotOwner):
            owners.check_write("H1", system)


# --- outbox, relay, dedup -------------------------------------------------------------------------------------
class Sink:
    def __init__(self, fail=0):
        self.events, self.fail = {}, fail

    def append(self, event):
        if self.fail:
            self.fail -= 1
            raise ConnectionError
        self.events.setdefault(event["event_id"], event)  # idempotent on event_id
        return {**event, "sequence": list(self.events).index(event["event_id"]) + 1}


def ev(i, tenant=T):
    return {"event_id": f"ev{i}", "tenant_id": tenant}


def test_record_and_event_commit_together_or_not_at_all():
    store = outbox.ServiceStore("seshna.mappings", T)
    with store.transaction() as tx:
        tx.put("S4", "m1", {"engine": "rec_1"})
        tx.emit(ev(1))
    with pytest.raises(RuntimeError):
        with store.transaction() as tx:
            tx.put("S4", "m2", {"engine": "rec_2"})
            tx.emit(ev(2))
            raise RuntimeError("crash before commit")
    assert list(store.records) == [("S4", "m1")]
    assert [r["event"]["event_id"] for r in store.outbox] == ["ev1"]


def test_write_of_a_fact_the_service_does_not_own_is_refused():
    store = outbox.ServiceStore("seshna.mappings", T)
    with pytest.raises(owners.NotOwner):
        with store.transaction() as tx:
            tx.put("E6", "pe1", {})
    assert store.records == {} and store.outbox == []


def test_store_is_one_seshna_service_and_one_tenant():
    for service, tenant in (("payment_gateway", T), ("engine", T), ("seshna.mappings", "")):
        with pytest.raises(ValueError):
            outbox.ServiceStore(service, tenant)
    store = outbox.ServiceStore("seshna.mappings", T)
    for bad in ({"event_id": "e"}, ev(1, tenant="ten_2")):
        with pytest.raises(ValueError):
            with store.transaction() as tx:
                tx.emit(bad)
    assert store.outbox == []


def test_relay_keeps_failed_rows_pending_and_resend_is_idempotent():
    store, alerts = outbox.ServiceStore("seshna.mappings", T), []
    for i in (1, 2):
        with store.transaction() as tx:
            tx.emit(ev(i))
    sink = Sink(fail=1)
    assert outbox.relay(store, sink, lambda *a: alerts.append(a)) == 0  # never skips ahead of a failed row
    assert alerts == [("outbox_send_failed", {"service": "seshna.mappings", "tenant_id": T, "event_id": "ev1",
                                              "error": "ConnectionError"})]
    assert [r["event"]["event_id"] for r in store.pending()] == ["ev1", "ev2"]
    assert outbox.relay(store, sink, NOOP) == 2 and store.pending() == []
    sink.append(ev(1))  # a crash after append and before mark re-sends: no second event
    assert list(sink.events) == ["ev1", "ev2"]


def test_relay_stops_at_a_row_of_another_tenant():
    store, alerts = outbox.ServiceStore("seshna.mappings", T), []
    store.outbox.append({"event": ev(9, tenant="ten_2"), "status": "pending"})  # a corrupted row
    assert outbox.relay(store, Sink(), lambda *a: alerts.append(a)) == 0
    assert alerts[0][0] == "outbox_wrong_tenant"


def test_repeated_event_id_is_refused_and_nothing_commits():
    store = outbox.ServiceStore("seshna.mappings", T)
    with store.transaction() as tx:
        tx.emit(ev(1))
    with pytest.raises(ValueError):
        with store.transaction() as tx:
            tx.put("S4", "m1", {})
            tx.emit({**ev(1), "other": 1})
    assert store.records == {} and len(store.outbox) == 1


def test_consumer_handles_each_tenant_event_once():
    handled = []
    dedup = outbox.Deduplicator(handled.append)
    assert dedup(ev(1)) and not dedup(ev(1)) and dedup(ev(1, tenant="ten_2"))
    assert handled == [ev(1), ev(1, tenant="ten_2")]
    with pytest.raises(ValueError):
        dedup({"event_id": "e"})


def test_a_handler_may_hand_on_another_event_and_a_failed_one_is_handled_again():  # partner N5, #692
    handled, fail = [], [RuntimeError]

    def handle(event):
        handled.append(event["event_id"])
        if event["event_id"] == "ev1":
            assert not dedup(ev(1)), "it is being handled"
            dedup(ev(2))
        if event["event_id"] == "ev3" and fail:
            raise fail.pop()
    dedup, done = outbox.Deduplicator(handle), []
    worker = threading.Thread(target=lambda: done.append(dedup(ev(1))), daemon=True)
    worker.start()
    worker.join(30)
    assert done == [True] and handled == ["ev1", "ev2"]
    with pytest.raises(RuntimeError):
        dedup(ev(3))
    assert dedup(ev(3)) and not dedup(ev(3))


# --- classification -------------------------------------------------------------------------------------------
EMPTY = rc.JournalState(0)
REC1 = {"rec_1": rc.EngineRecord("rec_1", 1000, "EGP", 0)}


def fact(fid, ref, amount=1000, ccy="EGP", ok=True, final=True, at=0, ftype="capture", tenant=T, account=A):
    return rc.ProviderFact(tenant, account, ftype, fid, ref, amount, ccy, ok, final, at)


def classify(facts, mappings, engine, now=10, grace=0, attempts=None, skew=0, state=EMPTY):
    if attempts is None:
        attempts = {f.reference: "applied" for f in facts if isinstance(f.reference, str)}
    return rc.classify(T, A, facts, mappings, engine, attempts, now, grace, skew, state)


def results(findings):
    return {f["key"]: f["result"] for f in findings}


def run(journal, facts, mappings, engine, now, approvals=None, alerts=None, attempts=None, max_age=10**9):
    state = rc.read_state(journal, T, A)
    findings = classify(facts, mappings, engine, now, 0, attempts, 0, state)
    rc.run_job(T, A, "payments", findings, state, now, journal, approvals or FakeApprovals(),
               (lambda *a: alerts.append(a)) if alerts is not None else NOOP, max_age)
    return findings


def test_classify_every_result():
    now = 10_000
    facts = [fact("c1", "r1"), fact("c2", "r2", amount=999), fact("c3", "r3"), fact("c4", "r4", at=now - 10),
             fact("c5", "r5", ok=False), fact("c6", "r6"), fact("c7", "r9", final=False, at=now - 10)]
    mappings = {"r1": "rec_1", "r2": "rec_2", "r6": "rec_gone", "r7": "rec_7", "r8": "rec_8"}
    engine = {**REC1, "rec_2": rc.EngineRecord("rec_2", 1000, "EGP", 0),
              "rec_7": rc.EngineRecord("rec_7", 500, "EGP", 0),
              "rec_8": rc.EngineRecord("rec_8", 500, "EGP", now - 5)}
    assert results(classify(facts, mappings, engine, now, 3_600)) == {
        "capture:c1": "matched", "capture:c2": "mismatch", "capture:c3": "missing_in_engine",
        "capture:c4": "pending", "capture:c5": "no_effect", "capture:c6": "mismatch", "capture:c7": "pending",
        "engine:rec_7": "missing_at_provider", "engine:rec_8": "pending"}


def test_failed_payment_is_never_matched_and_its_state_is_journaled():  # partner H1
    [f] = classify([fact("c5", "r5", ok=False)], {}, {})
    assert f["result"] == "no_effect" and f["succeeded"] is False and f["final"] is True
    [f] = classify([fact("c5", "r5", ok=False, final=False)], {}, {}, grace=11)
    assert f["result"] == "pending"


def test_currency_difference_is_a_mismatch():
    [f] = classify([fact("c1", "r1")], {"r1": "rec_1"}, {"rec_1": rc.EngineRecord("rec_1", 1000, "SAR", 0)})
    assert f["result"] == "mismatch"


@pytest.mark.parametrize("bad", [dict(tenant="ten_2"), dict(account="acct_2")])
def test_classify_refuses_another_tenant_or_account(bad):
    with pytest.raises(rc.ReconcileError):
        classify([fact("c1", "r1", **bad)], {}, {})


@pytest.mark.parametrize("bad", [dict(amount=10.5), dict(amount=True), dict(amount=-1), dict(ccy="egp"),
                                 dict(ccy="EGP\n"), dict(ok="false"), dict(ok=1), dict(final="yes"),
                                 dict(at="0"), dict(at=1.5), dict(ftype="")])
def test_a_bad_field_is_a_mismatch_for_that_fact_only(bad):  # partner M3
    got = classify([fact("c1", "r1", **bad), fact("c2", "r2")], {}, {}, now=10_000)
    assert [f["result"] for f in got] == ["mismatch", "missing_in_engine"]
    assert "proposal_id" not in got[0]


def test_grace_skew_and_age_have_no_defaults():
    for grace, skew in ((None, 0), (0, None), (-1, 0)):
        with pytest.raises(rc.ReconcileError):
            rc.classify(T, A, [], {}, {}, {}, 10, grace, skew, EMPTY)
    with pytest.raises(rc.ReconcileError):
        rc.aged_discrepancies([], 10, None)


def test_future_provider_time_beyond_the_skew_is_a_mismatch():  # partner L2
    assert classify([fact("c1", "r1", at=11)], {}, {}, now=10, skew=0)[0]["result"] == "mismatch"
    assert classify([fact("c1", "r1", at=11)], {}, {}, now=10, skew=5)[0]["result"] == "pending"


def test_one_engine_record_is_matched_by_one_fact_only():
    double = classify([fact("c1", "r1"), fact("c2", "r1")], {"r1": "rec_1"}, REC1)
    assert [f["result"] for f in double] == ["matched", "mismatch"]
    shared = classify([fact("c1", "r1"), fact("c2", "r2")], {"r1": "rec_1", "r2": "rec_1"}, REC1)
    assert [f["result"] for f in shared] == ["matched", "mismatch"]


def test_fact_type_without_a_rule_is_a_mismatch():
    refund = fact("re1", "r1", ftype="refund")
    for mappings, engine in (({"r1": "rec_1"}, REC1), ({}, {})):
        [f] = classify([refund], mappings, engine)
        assert f["result"] == "mismatch" and "proposal_id" not in f


def test_mapping_to_missing_record_without_fact_is_a_mismatch():
    [f] = classify([], {"r9": "gone"}, {})
    assert (f["key"], f["result"]) == ("engine:gone", "mismatch")


def test_failed_capture_refund_or_repeat_does_not_take_the_record():
    for first in (fact("c0", "r1", ok=False), fact("re1", "r1", ftype="refund")):
        assert results(classify([first, fact("c1", "r1")], {"r1": "rec_1"}, REC1))["capture:c1"] == "matched"
    twice = classify([fact("c1", "r1"), fact("c1", "r1")], {"r1": "rec_1"}, REC1)
    assert [f["result"] for f in twice] == ["matched"]


def test_same_provider_id_with_two_contents_is_one_steady_mismatch():  # partner L3
    journal = FakeJournal()
    for now in (100, 200):
        run(journal, [fact("c1", "r1"), fact("c1", "r1", amount=5)], {"r1": "rec_1"}, REC1, now)
    assert [(e["key"], e["result"], e.get("claim")) for e in journal.entries(T, A)] == [
        ("capture:c1", "mismatch", None)] * 2
    assert rc.aged_discrepancies(journal.entries(T, A), 300, 150)[0]["since"] == 100


def test_one_bad_reference_or_record_does_not_stop_the_run():
    got = classify([fact("c0", ""), fact("c1", "r1")], {"r1": "rec_1", "r2": "rec_2"},
                   {**REC1, "rec_2": rc.EngineRecord("rec_2", -5, "EGP", 0)})
    assert results(got) == {"capture:c0": "mismatch", "capture:c1": "matched", "engine:rec_2": "mismatch"}
    bad = classify([fact("c1", "r1")], {"r1": "rec_1"}, {"rec_1": rc.EngineRecord("rec_1", -1, "EGP", 0)})
    assert bad[0]["result"] == "mismatch"


def test_surrogate_in_fact_id_does_not_raise_an_encode_error():
    [f] = classify([fact("c\ud800", "r1")], {}, {}, now=10_000)
    assert f["proposal_id"].startswith("prop_")


def test_reference_we_never_issued_gets_no_proposal():  # partner M4
    [f] = classify([fact("c3", "r3")], {}, {}, attempts={})
    assert f["result"] == "mismatch" and "proposal_id" not in f


def test_a_declined_capture_under_a_reference_we_never_issued_is_a_mismatch():  # partner N5, #692
    declined = [fact("c3", "r3", ok=False)]
    assert classify(declined, {}, {}, attempts={})[0]["result"] == "mismatch"
    assert classify(declined, {}, {}, attempts={"r3": "failed"})[0]["result"] == "no_effect"


@pytest.mark.parametrize("bad", [dict(amount=-1), dict(ccy="egp"), dict(at="0")])
def test_a_bad_field_on_a_mapped_record_is_one_finding(bad):  # partner N5, #692
    got = classify([fact("c1", "r1", **bad)], {"r1": "rec_1", "r2": "rec_2"},
                   {**REC1, "rec_2": rc.EngineRecord("rec_2", 5, "EGP", 0)})
    assert [(f["result"], f["key"]) for f in got][1:] == [("missing_at_provider", "engine:rec_2")]
    assert got[0]["result"] == "mismatch" and "engine_ref" not in got[0]


def test_a_reference_that_cannot_be_looked_up_is_a_mismatch_for_that_fact_only():
    got = classify([fact("c1", ["r1"]), fact("c2", "r1")], {"r1": "rec_1"}, REC1)
    assert [f["result"] for f in got] == ["mismatch", "matched"]


@pytest.mark.parametrize("attempt", ["created", "unknown"])
def test_no_proposal_while_the_attempt_is_unsettled(attempt):  # partner M4
    approvals, alerts = FakeApprovals(), []
    run(FakeJournal(), [fact("c3", "r3")], {}, {}, 10, approvals, alerts, attempts={"r3": attempt})
    assert approvals.proposals == {} and alerts[0][0] == "proposal_held"


@pytest.mark.parametrize("attempt", ["garbage", None, ["applied"]])
def test_no_proposal_under_an_attempt_state_we_do_not_know(attempt):  # partner N3, #692
    approvals, alerts = FakeApprovals(), []
    run(FakeJournal(), [fact("c3", "r3")], {}, {}, 10, approvals, alerts, attempts={"r3": attempt})
    assert approvals.proposals == {} and alerts[0][0] == "proposal_held"


def test_a_fact_that_never_becomes_final_is_a_discrepancy_after_the_grace_period():  # partner N2, #692
    open_fact = [fact("c1", "r1", final=False)]
    assert classify(open_fact, {"r1": "rec_1"}, REC1, now=9, grace=10)[0]["result"] == "pending"
    journal, alerts = FakeJournal(), []
    for now in (10, 200):
        run(journal, open_fact, {"r1": "rec_1"}, REC1, now, alerts=alerts, max_age=100)
    assert [k for k, _ in alerts] == ["mismatch", "mismatch", "aged_discrepancy"]
    run(journal, [fact("c1", "r1")], {"r1": "rec_1"}, REC1, 300, alerts=alerts, max_age=100)
    assert len(alerts) == 3, "final and equal: the discrepancy ends"


# --- job, journal, proposals, alerts --------------------------------------------------------------------------
def test_proposal_id_is_derived_and_runs_do_not_duplicate_it():
    journal, approvals, alerts = FakeJournal(), FakeApprovals(), []
    for now in (10_000, 20_000):
        run(journal, [fact("c3", "r3")], {}, {}, now, approvals, alerts)
    assert list(approvals.proposals) == [(T, rc.proposal_id(T, A, "capture", "c3"))]
    assert rc.proposal_id(T, A, "capture", "c3") != rc.proposal_id("ten_2", A, "capture", "c3")
    assert journal.verify(T, A) == 2 and alerts == []


def test_changed_amount_on_a_reported_fact_is_a_mismatch():  # partner M5
    journal, approvals, alerts = FakeJournal(), FakeApprovals(), []
    run(journal, [fact("c3", "r3")], {}, {}, 10, approvals, alerts)
    [f] = run(journal, [fact("c3", "r3", amount=9000)], {}, {}, 20, approvals, alerts)
    assert f["result"] == "mismatch" and alerts == [("mismatch", {"tenant_id": T, "account": A, "key": "capture:c3"})]
    assert list(approvals.proposals.values())[0]["amount_minor"] == 1000
    for now in (30, 40):  # partner N1, #692: it stays a mismatch while the open proposal shows the first amount
        assert run(journal, [fact("c3", "r3", amount=9000)], {}, {}, now, approvals, alerts)[0]["result"] == "mismatch"
    assert len(alerts) == 3
    assert run(journal, [fact("c3", "r3")], {}, {}, 50, approvals, alerts)[0]["result"] == "missing_in_engine"


def test_a_part_of_an_amount_that_was_not_final_yet_is_matched():  # review of #1023, M2
    journal, alerts, mapped = FakeJournal(), [], {"r1": "rec_1"}
    engine = {"rec_1": rc.EngineRecord("rec_1", 900, "EGP", 0)}
    first = [fact("c1", "r1", amount=1000, final=False, at=10)]
    [f] = rc.classify(T, A, first, mapped, engine, {"r1": "applied"}, 10, 60, 0, rc.read_state(journal, T, A))
    rc.run_job(T, A, "payments", [f], rc.JournalState(0), 10, journal, FakeApprovals(), NOOP, 10**9)
    assert f["result"] == "pending"
    for now in (100, 200):
        [f] = run(journal, [fact("c1", "r1", amount=900, at=10)], mapped, engine, now, alerts=alerts, max_age=0)
        assert f["result"] == "matched"
    assert alerts == [] and rc.read_state(journal, T, A).claims == {"rec_1": "capture:c1"}
    [f] = run(journal, [fact("c1", "r1", amount=1000, at=10)], mapped, engine, 300)
    assert f["result"] == "mismatch", "the first final amount counts"


def test_only_missing_in_engine_opens_a_proposal():  # partner M8
    state = rc.JournalState(0)
    for result in sorted(rc.RESULTS):
        journal, approvals = FakeJournal(), FakeApprovals()
        f = {"tenant_id": T, "account": A, "key": "capture:c", "result": result, "fact_type": "capture",
             "fact_id": "c", "amount_minor": 1, "currency": "EGP"}
        if result == "missing_in_engine":
            f["proposal_id"] = rc.proposal_id(T, A, "capture", "c")
        rc.run_job(T, A, "payments", [f], state, 10, journal, approvals, NOOP, 10**9)
        assert bool(approvals.proposals) == (result == "missing_in_engine"), result
    with pytest.raises(rc.ReconcileError):
        rc.run_job(T, A, "payments", [{**f, "result": "mismatched"}], state, 10, FakeJournal(), FakeApprovals(),
                   NOOP, 0)


def test_overlapping_runs_cannot_both_claim_one_record():  # partner M1
    journal = FakeJournal()
    s1, s2 = rc.read_state(journal, T, A), rc.read_state(journal, T, A)
    f1 = classify([fact("c1", "r1")], {"r1": "rec_1"}, REC1, state=s1)
    f2 = classify([fact("c2", "r1")], {"r1": "rec_1"}, REC1, state=s2)
    rc.run_job(T, A, "payments", f1, s1, 10, journal, FakeApprovals(), NOOP, 0)
    with pytest.raises(rc.ReconcileError):
        rc.run_job(T, A, "payments", f2, s2, 10, journal, FakeApprovals(), NOOP, 0)
    assert [e["key"] for e in journal.entries(T, A)] == ["capture:c1"]


def test_wrong_amount_capture_does_not_claim_the_record():  # partner M2
    journal = FakeJournal()
    run(journal, [fact("c1", "r1", amount=1)], {"r1": "rec_1"}, REC1, 10)
    [f] = run(journal, [fact("c2", "r1")], {"r1": "rec_1"}, REC1, 20)
    assert f["result"] == "matched" and rc.read_state(journal, T, A).claims == {"rec_1": "capture:c2"}


def test_second_capture_in_a_later_window_stays_a_mismatch():
    journal = FakeJournal()
    for now, facts in ((100, [fact("c1", "r1")]), (200, [fact("c2", "r1")]), (300, [fact("c2", "r1")])):
        run(journal, facts, {"r1": "rec_1"}, REC1, now)
    assert [(e["key"], e["result"]) for e in journal.entries(T, A)] == [
        ("capture:c1", "matched"), ("capture:c2", "mismatch"), ("capture:c2", "mismatch")]
    assert [a["key"] for a in rc.aged_discrepancies(journal.entries(T, A), 10**6, 0)] == ["capture:c2"]
    claimed = rc.JournalState(0, {"rec_1": "capture:c1"})
    assert classify([], {"r1": "rec_1"}, REC1, now=10**6, state=claimed) == []


def test_run_job_refuses_findings_of_another_tenant_or_a_forged_proposal():
    findings = classify([fact("c3", "r3")], {}, {}, now=10_000)
    for args in (("OTHER", A), (T, "acctX")):
        journal, approvals = FakeJournal(), FakeApprovals()
        with pytest.raises(rc.ReconcileError):
            rc.run_job(*args, "payments", findings, EMPTY, 10_000, journal, approvals, NOOP, 0)
        assert journal.rows == {} and approvals.proposals == {}
    forged = [{**findings[0], "proposal_id": rc.proposal_id(T, A, "capture", "other")}]
    with pytest.raises(rc.ReconcileError):
        rc.run_job(T, A, "payments", forged, EMPTY, 10_000, FakeJournal(), FakeApprovals(), NOOP, 0)


def test_broken_chain_or_moved_head_stops_the_run():
    journal = FakeJournal()
    findings = run(journal, [fact("c1", "r1", amount=1)], {"r1": "rec_1"}, REC1, 10)
    with pytest.raises(rc.ReconcileError):
        journal.append(T, A, 0, {"key": "x"})  # a racing run with a stale head
    journal.rows[(T, A)][0]["entry"]["result"] = "matched"  # tampering
    with pytest.raises(rc.ReconcileError):
        rc.run_job(T, A, "payments", findings, rc.JournalState(1), 20, journal, FakeApprovals(), NOOP, 0)
    assert len(journal.rows[(T, A)]) == 1


def test_engine_side_discrepancy_clears_once_the_fact_matches():
    journal = FakeJournal()
    run(journal, [], {"r1": "rec_1"}, REC1, 100)
    run(journal, [fact("c1", "r1")], {"r1": "rec_1"}, REC1, 200)
    assert rc.aged_discrepancies(journal.entries(T, A), 10**6, 0) == []


# --- unknown business-operation outcomes and aged alerts -------------------------------------------------------
def run_ops(journal, keys, answer, now, alerts, max_age):
    state = rc.read_state(journal, T, A)
    rc.run_job(T, A, "business_operations", rc.unknown_outcome_findings(T, A, "business_operations", keys, state,
                                                                               answer), state, now, journal,
               FakeApprovals(), lambda *a: alerts.append(a), max_age)


def test_unknown_operations_and_aged_alerts():
    journal, alerts = FakeJournal(), []
    answers = {"k1": "completed", "k2": "unknown", "k3": "not_applied"}
    for now in (0, 86_400, 172_800):
        if now == 172_800:
            answers["k2"] = "completed"
        run_ops(journal, sorted(answers), answers.get, now, alerts, 86_400)
    entries = journal.entries(T, A)
    assert rc.aged_discrepancies(entries[:6], 86_400 + 1, 86_400) == [
        {"key": "op:k2", "result": "unknown_outcome", "since": 0, "age": 86_401}]
    assert rc.aged_discrepancies(entries, 400_000, 0) == []  # settled on the third run
    assert [a[0] for a in alerts] == ["unknown_outcome", "unknown_outcome"]
    late = []
    run_ops(journal, ["k9"], lambda k: "unknown", 200_000, late, 100)
    assert late[-1][0] == "unknown_outcome"  # fresh: no aged alert yet
    run_ops(journal, ["k9"], lambda k: "unknown", 200_101, late, 100)
    assert late[-1] == ("aged_discrepancy", {"tenant_id": T, "account": A, "key": "op:k9",
                                             "result": "unknown_outcome", "since": 200_000, "age": 101})


@pytest.mark.parametrize("status,result", [("completed", "settled"), ("not_applied", "settled"),
                                           ("in_progress", "pending"), ("unknown", "unknown_outcome"),
                                           ("not_found", "unknown_outcome")])
def test_unknown_outcome_status_map(status, result):
    assert rc.unknown_outcome_findings(T, A, "ops", ["k"], EMPTY, lambda k: status)[0]["result"] == result


@pytest.mark.parametrize("status,stored", [(None, "unexpected"), ("Completed", "unexpected"), ({}, "unexpected"),
                                           ("<script>", "unexpected"), (ConnectionError, "error")])
def test_unexpected_answer_is_a_discrepancy_for_that_key_only(status, stored):  # partner L4, N4
    def answer(k):
        if k == "ok":
            return "completed"
        if status is ConnectionError:
            raise ConnectionError("detail that must not be journaled")
        return status
    got = rc.unknown_outcome_findings(T, A, "ops", ["bad", "ok"], EMPTY, answer)
    assert [(f["key"], f["result"], f["status"]) for f in got] == [
        ("op:bad", "unknown_outcome", stored), ("op:ok", "settled", "completed")]


def test_in_progress_does_not_reset_the_age_clock():
    entries = [{"key": "op:k", "result": r, "at": t}
               for r, t in (("unknown_outcome", 0), ("pending", 50), ("unknown_outcome", 100))]
    assert rc.aged_discrepancies(entries, 200, 150)[0]["since"] == 0


# --- journal keys: a fact never writes under the name of something else (partner side's review of #1023, F7) ---
@pytest.mark.parametrize("ftype", ["op", "engine", "invalid", "op:x"])
def test_a_fact_whose_type_is_a_name_of_ours_is_a_mismatch_under_a_key_of_its_own(ftype):
    journal, alerts = FakeJournal(), []
    unknown = rc.unknown_outcome_findings(T, A, "R-PAY", ["k"], rc.JournalState(0), lambda k: "unknown")
    head = rc.run_job(T, A, "R-PAY", unknown, rc.JournalState(0), 0, journal, FakeApprovals(), NOOP, 10**9)
    got = classify([fact("k", "r1", ftype=ftype), fact("c1", "r1")], {"r1": "rec_1"}, REC1,
                   state=rc.read_state(journal, T, A))
    assert [f["result"] for f in got] == ["mismatch", "matched"], "the record is not taken by it"
    assert not {f["key"] for f in got} & {"op:k", "op:x:k", "engine:k"}
    rc.run_job(T, A, "R-PAY", got, rc.JournalState(head), 1, journal, FakeApprovals(), lambda *a: alerts.append(a), 10**9)
    assert rc.read_state(journal, T, A).open_ops == {"R-PAY": ["k"]}, "the open operation is still the only one"


def test_an_old_mismatch_of_a_fact_is_not_ended_by_the_record_of_the_same_name():
    entries = [{**f, "at": 0} for f in classify([fact("rec_1", "r9", ftype="engine")], {}, {})]
    entries += [{**f, "at": 1} for f in classify([fact("c1", "r1")], {"r1": "rec_1"}, REC1)]
    assert [a["result"] for a in rc.aged_discrepancies(entries, 10, 0)] == ["mismatch"]


def test_two_facts_never_share_a_key():
    got = classify([fact("b:c", "r1"), fact("c", "r1", ftype="capture:b")], {"r1": "rec_1"}, REC1)
    assert len({f["key"] for f in got}) == 2 and [f["result"] for f in got] == ["matched", "mismatch"]
