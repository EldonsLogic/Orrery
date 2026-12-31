"""ERP-013 slice 2: one opening claim in several parts (Q-550 option (a)); synthetic data, Tier 3."""
import json
import subprocess
import sys
import threading
from decimal import Decimal

import pytest

from change_engine.importer import ImportFailure, OpeningImporter, SQLiteImportBackend
from change_engine.importer.entry import call
from change_engine.importer.validation import prepare, prepare_parts
from change_engine.tests.test_erp_013_offline_answers import session_body, stock_batch
from change_engine.tests.test_erp_013_opening_importer import apply, batch

CLAIM = {"tenant_id": "tenant-a", "company": "Synthetic Trading", "batch_id": "opening-1"}
COMPANIES = {("tenant-a", "Synthetic Trading"): "SAR", ("tenant-a", "Other Co"): "SAR"}


def session():
    return {"user_id": "reviewer", "human": True, "tenant_id": "tenant-a",
            "companies": ["Synthetic Trading", "Other Co"], "roles": ["Accounts Manager"]}


@pytest.fixture
def store(monkeypatch, tmp_path):
    monkeypatch.setenv("CHANGE_ENGINE_ENV", "test")
    backend = SQLiteImportBackend(str(tmp_path / "claim.db"), session=session, company_currencies=COMPANIES)
    yield backend
    backend.close()


def reopen(tmp_path):
    return SQLiteImportBackend(str(tmp_path / "claim.db"), session=session, company_currencies=COMPANIES)


def part(datasets, number, of, **changes):
    source = batch(datasets, **changes)
    source["part"] = {"number": number, "of": of}
    return source


def opening(customers=1000, per_part=200):
    """Accounts and trial balance in part 1; each part's AR rows point at the next part's customers."""
    count = customers // per_part
    codes = [f"C{i:04d}" for i in range(customers)]
    amounts = [f"{i % 97 + 1}.{i % 100:02d}" for i in range(customers)]
    total = format(sum(Decimal(a) for a in amounts), "f")
    parts = []
    for p in range(count):
        here = slice(p * per_part, (p + 1) * per_part)
        there = range(((p + 1) % count) * per_part, ((p + 1) % count + 1) * per_part)
        datasets = {"Customer": [{"customer_code": c, "customer_name": f"Buyer {c[1:]}"} for c in codes[here]],
                    "AR": [{"customer": codes[i], "amount": amounts[i], "due_date": "2026-03-31"} for i in there]}
        if p == 0:
            datasets["Account"] = [{"account_number": "1100", "account_type": "Receivable"},
                                   {"account_number": "3000", "account_type": "Other"}]
            datasets["TrialBalance"] = [
                {"account": "1100", "account_type": "Receivable", "debit": total, "credit": "0"},
                {"account": "3000", "account_type": "Other", "debit": "0", "credit": total}]
        parts.append(part(datasets, p + 1, count))
    return parts, total


def small(**edits):
    """Three small parts: accounts and TB, customers, AR rows."""
    tb = {"debit": "30.00", "credit": "30.00", "ar1": "10.00", "ar2": "20.00", **edits}
    return [
        part({"Account": [{"account_number": "1100", "account_type": "Receivable"},
                          {"account_number": "3000", "account_type": "Other"}],
              "TrialBalance": [{"account": "1100", "account_type": "Receivable", "debit": tb["debit"], "credit": "0"},
                               {"account": "3000", "account_type": "Other", "debit": "0", "credit": tb["credit"]}]},
             1, 3),
        part({"Customer": [{"customer_code": "C1", "customer_name": "Alpha"},
                           {"customer_code": tb.get("c2", "C2"), "customer_name": "Gamma"}]}, 2, 3),
        part({"AR": [{"customer": "C1", "amount": tb["ar1"], "due_date": "2026-03-31"}, {"customer": tb.get("ar2_to", "C2"), "amount": tb["ar2"], "due_date": "2026-03-31"}]},
             3, 3),
    ]


def stage_all(importer, parts):
    return [importer.stage(p) for p in parts]


def post(importer):
    preview = importer.preview_parts(dict(CLAIM))
    assert preview["ok"], preview
    return importer.apply_parts(dict(CLAIM), confirmed_by="reviewer", plan_hash=preview["plan_hash"])


def code_of(fn, *args, **kwargs):
    with pytest.raises(ImportFailure) as exc:
        fn(*args, **kwargs)
    return exc.value


def posted(backend, company="Synthetic Trading"):
    return backend.records("tenant-a", company)


# 1,000 customers in five parts, one posting.

def test_thousand_customers_in_parts_post_once(store):
    importer, (parts, total) = OpeningImporter(store), opening()
    for n, p in enumerate(parts[:-1], 1):
        result = importer.stage(p)
        assert (result["status"], result["staged"]) == ("staged", list(range(1, n + 1)))
    assert importer.preview_parts(dict(CLAIM))["errors"][0]["code"] == "IMP-PARTS"
    assert code_of(importer.apply_parts, dict(CLAIM), confirmed_by="reviewer", plan_hash="0" * 64).code == "IMP-PARTS"
    assert posted(store) == []
    assert importer.stage(parts[-1])["missing"] == []
    preview = importer.preview_parts(dict(CLAIM))
    for who, plan_hash in (("someone", preview["plan_hash"]), ("reviewer", "0" * 64)):
        assert code_of(importer.apply_parts, dict(CLAIM), confirmed_by=who, plan_hash=plan_hash).code == "IMP-CONFIRM"
    assert preview["counts"] == {"Account": 2, "AR": 1000, "Customer": 1000, "TrialBalance": 2}
    assert preview["totals"]["ar"] == preview["totals"]["debit"] == total
    assert post(importer)["status"] == "applied"
    rows = posted(store)
    ar = [r["row"] for r in rows if r["entity"] == "AR"]
    assert len(ar) == 1000 and sum(1 for r in rows if r["entity"] == "Customer") == 1000
    assert format(sum(Decimal(r["amount"]) for r in ar), "f") == total
    assert {r["account"] for r in ar} == {"1100"}
    assert post(OpeningImporter(store))["status"] == "already_applied"
    assert posted(store) == rows


def test_part_over_the_per_entity_limits_is_refused(store):
    importer = OpeningImporter(store)
    names = [{"customer_code": f"C{i:04d}", "customer_name": f"Buyer {i:04d}"} for i in range(210)]
    assert code_of(importer.stage, part({"Customer": names}, 1, 2)).code == "IMP-LIMIT"
    rows = [{"customer_code": f"C{i:04d}"} for i in range(251)]
    assert code_of(importer.stage, part({"Customer": rows}, 1, 2)).code == "IMP-LIMIT"
    narrow, parts = OpeningImporter(store, max_rows=5), small()  # each part fits, the claim of 8 rows does not
    assert narrow.stage(parts[0])["status"] == "staged"  # 4 rows
    assert code_of(narrow.stage, parts[1]).code == "IMP-LIMIT"  # Eldon 26: 4 stored + 2 refused before storing
    with store.transaction():
        assert sorted(store.claim_parts("tenant-a", "Synthetic Trading")["parts"]) == [1]
    importer.withdraw_parts(dict(CLAIM))
    stage_all(importer, parts)  # a store filled under a wider limit
    assert narrow.stage(parts[0])["status"] == "already_staged"  # a repeat is not counted again
    assert narrow.preview_parts(dict(CLAIM))["errors"][0]["code"] == "IMP-LIMIT"  # the overall check stays


# Part identity: once, never changed, same claim context.

def test_same_part_again_is_accepted_once(store):
    importer, parts = OpeningImporter(store), small()
    assert importer.stage(parts[0])["status"] == "staged"
    assert importer.stage(parts[0])["status"] == "already_staged"
    with store.transaction():
        assert sorted(store.claim_parts("tenant-a", "Synthetic Trading")["parts"]) == [1]


@pytest.mark.parametrize("change,code", [
    ({"posting_date": "2026-01-02"}, "IMP-CONFLICT"),
    ({"company": "Other Co"}, "IMP-CONFLICT"),
    ({"currency": "AED"}, "IMP-CURRENCY"),
    ({"batch_id": "opening-2"}, "IMP-PARTS-WAITING"),
    ("count", "IMP-CONFLICT"),
    ("content", "IMP-CONFLICT"),
])
def test_part_for_another_context_or_with_other_content_is_refused(store, change, code):
    importer, later = OpeningImporter(store), small()[2]
    stage_all(importer, small()[:2])
    if change == "content":
        importer.stage(later)
        later = small(ar1="11.00")[2]  # part 3 again with another amount
    elif change == "count":
        later["part"]["of"] = 4
    else:
        later.update(change)
    assert code_of(importer.stage, later).code == code
    assert posted(store) == [] and posted(store, "Other Co") == []


@pytest.mark.parametrize("header", [
    {"number": 0, "of": 3}, {"number": 4, "of": 3}, {"number": 1, "of": 1}, {"number": 1, "of": 41},
    {"number": True, "of": 3}, {"number": 1}, {"number": 1, "of": 3, "x": 1}, [1, 3],
])
def test_bad_part_header_is_refused(store, header):
    source = small()[0]
    source["part"] = header
    assert code_of(OpeningImporter(store).stage, source).code == "IMP-SCHEMA"


def test_one_part_path_refuses_a_part_header(store):
    source = small()[0]
    assert OpeningImporter(store).preview(source)["errors"][0]["code"] == "IMP-SCHEMA"


def test_missing_part_posts_nothing(store):
    importer, parts = OpeningImporter(store), small()
    stage_all(importer, [parts[0], parts[2]])
    assert importer.preview_parts(dict(CLAIM))["errors"][0]["code"] == "IMP-PARTS"
    assert code_of(importer.apply_parts, dict(CLAIM), confirmed_by="reviewer", plan_hash="0" * 64).code == "IMP-PARTS"
    assert posted(store) == []


# One overall check across all parts.

@pytest.mark.parametrize("edits,code", [
    ({"credit": "29.99"}, "IMP-BALANCE"),
    ({"ar2": "19.99"}, "IMP-RECONCILE"),
    ({"ar2_to": "C9"}, "IMP-REFERENCE"),
    ({"ar2_to": "C1"}, "IMP-DUPLICATE"),
])
def test_overall_check_runs_across_parts(store, edits, code):
    importer = OpeningImporter(store)
    stage_all(importer, small(**edits))  # each part passes on its own
    preview = importer.preview_parts(dict(CLAIM))
    assert preview["errors"][0]["code"] == code
    assert code_of(importer.apply_parts, dict(CLAIM), confirmed_by="reviewer", plan_hash="0" * 64).code == code
    assert posted(store) == []


def test_twin_across_parts_names_parts_and_rows(store):
    importer = OpeningImporter(store)
    parts = small()
    parts[0]["datasets"]["Customer"] = [{"customer_code": "X1"}, {"customer_code": "C2"}]
    parts[0]["prevalidation"] = batch(parts[0]["datasets"])["prevalidation"]
    stage_all(importer, parts)
    error = importer.preview_parts(dict(CLAIM))["errors"][0]
    assert error["duplicate"] == {"list": "Customer", "rows": [2, 2], "parts": [1, 2]}


def test_overall_check_refuses_parts_out_of_order():
    sources = small()
    with pytest.raises(ImportFailure) as exc:
        prepare_parts([sources[1], sources[0], sources[2]], 10_000, lambda e, k: None, lambda t, c: "SAR")
    assert exc.value.code == "IMP-CONFLICT"


def test_part_with_near_duplicate_names_is_refused(store):
    source = part({"Customer": [{"customer_code": "C1", "customer_name": "محمد أحمد"},
                                {"customer_code": "C2", "customer_name": "أحمد محمد"}]}, 1, 2)
    error = code_of(OpeningImporter(store).stage, source)
    assert error.code == "IMP-REPORT" and error.report_counts["duplicate_groups"] == 1


# The approval covers the whole set.

def test_withdraw_unlocks_a_refused_claim_and_voids_the_old_approval(store):
    importer = OpeningImporter(store)
    stage_all(importer, small(credit="29.99"))
    assert importer.preview_parts(dict(CLAIM))["errors"][0]["code"] == "IMP-BALANCE"
    assert importer.withdraw_parts(dict(CLAIM))["status"] == "withdrawn"
    trail = store.conn.execute("SELECT user_id, digests_json FROM import_claim_withdrawals").fetchall()
    assert [(t[0], len(json.loads(t[1]))) for t in trail] == [("reviewer", 3)]
    assert code_of(importer.withdraw_parts, dict(CLAIM)).code == "IMP-PARTS"
    stage_all(importer, small())
    old = importer.preview_parts(dict(CLAIM))["plan_hash"]
    importer.withdraw_parts(dict(CLAIM))
    stage_all(importer, small(ar1="15.00", ar2="15.00"))  # part 3 changed after the approval
    assert code_of(importer.apply_parts, dict(CLAIM), confirmed_by="reviewer", plan_hash=old).code == "IMP-CONFIRM"
    assert posted(store) == [] and post(importer)["status"] == "applied"


def test_claim_without_opening_rows_is_refused(store):
    importer = OpeningImporter(store)
    stage_all(importer, [part({"Customer": [{"customer_code": f"C{n}"}]}, n, 2) for n in (1, 2)])
    assert importer.preview_parts(dict(CLAIM))["errors"][0]["code"] == "IMP-SCHEMA"
    importer.withdraw_parts(dict(CLAIM))
    assert apply(importer, batch())["status"] == "applied"


def test_part_changed_in_storage_after_approval_is_refused(store):
    importer = OpeningImporter(store)
    stage_all(importer, small())
    plan_hash = importer.preview_parts(dict(CLAIM))["plan_hash"]
    with store.transaction():
        raw = store.conn.execute("SELECT source_json FROM import_claim_parts WHERE number=3").fetchone()[0]
        store.conn.execute("UPDATE import_claim_parts SET source_json=? WHERE number=3",
                           (raw.replace('"Alpha"', '"Beta"').replace('"10.00"', '"10.0"'),))
    assert code_of(importer.apply_parts, dict(CLAIM), confirmed_by="reviewer", plan_hash=plan_hash).code == "IMP-RECOVERY"
    assert posted(store) == []


# Stops: nothing posted or everything; a repeat finishes or refuses clearly.

def test_stop_between_parts_and_between_check_and_posting(store, tmp_path):
    parts = small()
    stage_all(OpeningImporter(store), parts[:2])
    store.close()
    again = reopen(tmp_path)
    assert posted(again) == []
    OpeningImporter(again).stage(parts[2])
    plan_hash = OpeningImporter(again).preview_parts(dict(CLAIM))["plan_hash"]
    again.close()
    last = reopen(tmp_path)
    try:
        result = OpeningImporter(last).apply_parts(dict(CLAIM), confirmed_by="reviewer", plan_hash=plan_hash)
        assert result["status"] == "applied" and len(posted(last)) == 8
    finally:
        last.close()


@pytest.mark.parametrize("where", ["write", "commit_batch", "claim_opening"])
def test_failure_during_posting_leaves_nothing_then_retry_posts(store, monkeypatch, where):
    importer = OpeningImporter(store)
    stage_all(importer, small())
    real, calls = getattr(store, where), []

    def broken(*args, **kwargs):
        calls.append(1)
        if where != "write" or len(calls) == 5:
            raise RuntimeError("synthetic stop")
        return real(*args, **kwargs)

    monkeypatch.setattr(store, where, broken)
    assert code_of(post, importer).code == "IMP-WRITE"
    assert posted(store) == [] and store.journal("tenant-a", "opening-1") is None
    monkeypatch.setattr(store, where, real)
    assert post(importer)["status"] == "applied" and len(posted(store)) == 8


CRASH = """
import os, sys
os.environ["CHANGE_ENGINE_ENV"] = "test"
from change_engine.importer import OpeningImporter, SQLiteImportBackend
from change_engine.tests.test_erp_013_opening_parts import COMPANIES, CLAIM, opening, session
store = SQLiteImportBackend(sys.argv[1], session=session, company_currencies=COMPANIES)
importer = OpeningImporter(store)
for p in opening()[0]:
    importer.stage(p)
plan_hash = importer.preview_parts(dict(CLAIM))["plan_hash"]
real, seen = store.write, []
def write(*a):
    seen.append(1)
    if len(seen) == 1500:
        os._exit(3)  # the process dies in the middle of the posting
    real(*a)
store.write = write
importer.apply_parts(dict(CLAIM), confirmed_by="reviewer", plan_hash=plan_hash)
"""


def test_process_killed_during_posting_posts_nothing(store, tmp_path):
    store.close()
    done = subprocess.run([sys.executable, "-c", CRASH, str(tmp_path / "claim.db")], capture_output=True)
    assert done.returncode == 3, done.stderr.decode()[-500:]
    again = reopen(tmp_path)
    try:
        assert posted(again) == [] and again.journal("tenant-a", "opening-1") is None
        assert post(OpeningImporter(again))["status"] == "applied"
        assert sum(1 for r in posted(again) if r["entity"] == "AR") == 1000
    finally:
        again.close()


def race(*calls):
    """Start the calls at the same moment on separate connections; return statuses or refusal codes."""
    out, gate = [], threading.Barrier(len(calls))

    def run(fn):
        gate.wait()
        try:
            out.append(fn()["status"])
        except ImportFailure as exc:
            out.append(exc.code)

    threads = [threading.Thread(target=run, args=(fn,)) for fn in calls]
    [t.start() for t in threads]
    [t.join() for t in threads]
    return sorted(out)


def test_two_callers_at_once_one_wins(store, tmp_path):
    stage_all(OpeningImporter(store), small())
    plan_hash = OpeningImporter(store).preview_parts(dict(CLAIM))["plan_hash"]
    a, b = OpeningImporter(reopen(tmp_path)), OpeningImporter(reopen(tmp_path))
    applies = [lambda i=i: i.apply_parts(dict(CLAIM), confirmed_by="reviewer", plan_hash=plan_hash) for i in (a, b)]
    assert race(*applies) == ["already_applied", "applied"]
    assert len(posted(store)) == 8
    [i.backend.close() for i in (a, b)]


def test_two_stagers_of_one_part_one_wins(store, tmp_path):
    a, b = OpeningImporter(reopen(tmp_path)), OpeningImporter(reopen(tmp_path))
    assert race(lambda: a.stage(small()[2]), lambda: b.stage(small(ar1="11.00")[2])) == ["IMP-CONFLICT", "staged"]
    other = [dict(small()[0], company="Other Co", batch_id=b_id) for b_id in ("claim-x", "claim-y")]
    assert race(lambda: a.stage(other[0]), lambda: b.stage(other[1])) == ["IMP-PARTS-WAITING", "staged"]
    [i.backend.close() for i in (a, b)]


# The one-part opening is unchanged and the two paths hold the company in turn.

PINNED = {  # source_digest and plan_hash of HEAD e6c521f2, before this slice; "default" re-pinned for point 6 only
    # because its AR and AP lines now carry their due dates (a new field changes the source); "stock" has no such
    # line and keeps the e6c521f2 values, which shows the hashing itself did not change.
    "default": ("7998b9bd350cdb4e69c290c077fe933980cb428cc7fda034f61dc1d876a807ed",
                "cd4c3026248204999a66f34075c3af05fa5ab0b368c756a6ce18389fd916a8b5"),
    "stock": ("01a167485c54523a517c9977b545fa8f557133259fed293f494b3644ca3a89f3",
              "ae5586af0de4fd7c7c2c433416354efb92d258cb843684d10002e871429aa078"),
}


@pytest.mark.parametrize("name", sorted(PINNED))
def test_one_part_fingerprints_are_unchanged(name):
    source = batch() if name == "default" else stock_batch()
    plan, result = prepare(source, 10_000, lambda e, k: None, lambda t, c: "SAR", lambda *a: [])
    assert (plan["source_digest"], result["plan_hash"]) == PINNED[name]


def test_one_part_and_parts_hold_the_company_in_turn(store):
    importer = OpeningImporter(store)
    importer.stage(small()[0])
    for one_part in (batch(batch_id="single"), batch()):  # batch() reuses the claim's batch_id
        assert code_of(apply, importer, one_part).code == "IMP-PARTS-WAITING"
    with pytest.raises(ImportFailure), store.transaction():
        store.claim_opening("tenant-a", "Synthetic Trading", "single")  # the store refuses it too
    other = batch(company="Other Co", batch_id="single")
    assert apply(importer, other)["status"] == "applied"
    with store.transaction():  # the posted claim alone refuses staging, without its records
        store.conn.execute("DELETE FROM import_records WHERE company='Other Co'")
    assert code_of(importer.stage, dict(small()[0], company="Other Co", batch_id="o2")).code == "IMP-OPENING-CONFLICT"


def test_staging_and_withdraw_after_posting_are_refused(store):
    importer = OpeningImporter(store)
    stage_all(importer, small())
    post(importer)
    assert code_of(importer.stage, small()[0]).code == "IMP-CONFLICT"
    assert code_of(importer.withdraw_parts, dict(CLAIM)).code == "IMP-CONFLICT"


def test_raw_body_entry_runs_the_part_stages(store):
    importer = OpeningImporter(store)
    store._session = lambda: {**session(), "companies": ["Synthetic Trading"]}  # point 10: one company to fill in
    for p in small():
        assert call(importer, "stage", session_body(p))["status"] == "staged"
    preview = call(importer, "preview_parts", session_body(CLAIM))
    assert preview["ok"] and call(importer, "preview_parts", b"{")["errors"][0]["code"] == "IMP-SCHEMA"
    assert importer.preview_parts(dict(CLAIM, part=1))["errors"][0]["code"] == "IMP-SCHEMA"
    assert call(importer, "apply_parts", session_body(CLAIM), plan_hash=preview["plan_hash"])["status"] == "applied"


# PR #932 review round 1 (H1, L1) and Eldon D19, D20 in parts.

MASTERS_ONLY = {"Customer": [{"customer_code": "M1", "customer_name": "Masters only"}]}


def other_co_user(tmp_path):
    """A second user of the same tenant who may only act for Other Co."""
    return SQLiteImportBackend(str(tmp_path / "claim.db"), company_currencies=COMPANIES, session=lambda: {
        "user_id": "other-user", "human": True, "tenant_id": "tenant-a",
        "companies": ["Other Co"], "roles": ["Accounts Manager"]})


def apply_as(importer, source):
    """Preview, then apply as the store's own user."""
    return importer.apply(source, confirmed_by=importer.backend.identity()["user_id"],
                          plan_hash=importer.preview(source)["plan_hash"])


def ordinary_reuse(importer):
    """The refusal for a batch id already posted with another plan."""
    apply_as(importer, batch(MASTERS_ONLY, company="Other Co", batch_id="used"))
    return code_of(apply_as, importer, batch({"Customer": [{"customer_code": "M2"}]}, company="Other Co", batch_id="used"))


# H1: a reused batch id must not lock a company's opening.

def test_batch_id_of_a_staged_claim_is_refused_for_another_company_without_saying_why(store, tmp_path):
    OpeningImporter(store).stage(small()[0])  # Synthetic Trading, part 1 of 3, opening-1
    with other_co_user(tmp_path) as other_store:
        other = OpeningImporter(other_store)
        refused = code_of(apply_as, other, batch(company="Other Co"))  # an opening under opening-1
        reuse = ordinary_reuse(other)
        assert refused.to_dict() == reuse.to_dict() and refused.code == "IMP-CONFLICT"
        assert {r["entity"] for r in posted(store, "Other Co")} == {"Customer"}  # only the "used" masters
        assert apply_as(other, batch(company="Other Co", batch_id="other-1"))["status"] == "applied"  # claim rolled back
    importer = OpeningImporter(store)
    stage_all(importer, small()[1:])
    assert post(importer)["status"] == "applied"


@pytest.mark.parametrize("staged", [2, 3])
def test_masters_only_batch_under_a_staged_claims_id_is_refused_and_withdraw_still_works(store, staged):
    importer = OpeningImporter(store)
    stage_all(importer, small()[:staged])
    assert code_of(apply, importer, batch(MASTERS_ONLY)).code == "IMP-CONFLICT"  # same company, opening-1
    assert posted(store) == [] and store.journal("tenant-a", "opening-1") is None
    assert importer.withdraw_parts(dict(CLAIM))["status"] == "withdrawn"
    stage_all(importer, small())
    assert post(importer)["status"] == "applied"


def test_withdraw_is_refused_only_when_this_claim_posted(store):
    importer = OpeningImporter(store)
    stage_all(importer, small())
    with store.transaction():  # a store written before the fix: another company posted under opening-1
        store.conn.execute("INSERT INTO import_batches (tenant_id, batch_id, company, plan_hash, confirmed_by, status)"
                           " VALUES ('tenant-a', 'opening-1', 'Other Co', ?, 'x', 'applied')", ("0" * 64,))
        store.conn.execute("INSERT INTO import_openings VALUES ('tenant-a', 'Other Co', 'opening-1')")
    assert importer.withdraw_parts(dict(CLAIM))["status"] == "withdrawn"
    assert importer.stage(dict(small()[0], batch_id="opening-2"))["status"] == "staged"


def test_staging_under_a_batch_id_in_use_says_nothing_about_its_holder(store, tmp_path):
    OpeningImporter(store).stage(small()[0])
    with other_co_user(tmp_path) as other_store:
        other = OpeningImporter(other_store)
        held = code_of(other.stage, dict(small()[0], company="Other Co"))  # opening-1, held by Synthetic's claim
        apply_as(other, batch(MASTERS_ONLY, company="Other Co", batch_id="used"))
        journal = code_of(other.stage, dict(small()[0], company="Other Co", batch_id="used"))
        assert held.to_dict() == journal.to_dict() and held.code == "IMP-CONFLICT"


# L1: the preview says names are compared inside each part only.

def test_preview_of_parts_says_names_are_compared_per_part(store):
    importer = OpeningImporter(store)
    stage_all(importer, small())
    assert importer.preview_parts(dict(CLAIM))["name_check"] == "per_part"
    assert "name_check" not in importer.preview(batch(batch_id="single", company="Other Co"))


# Eldon D20 in parts: the refused price row names its part.

def test_stock_price_refusal_in_parts_names_the_part_and_row(store):
    importer = OpeningImporter(store)
    whole = stock_batch()["datasets"]
    stock = [{"item_code": "I1", "warehouse": "W1", "qty": "3", "amount": "60.00"},
             {"item_code": "I2", "warehouse": "W1", "qty": "3000000000", "amount": "40.00"}]
    stage_all(importer, [
        part({"Account": whole["Account"], "TrialBalance": whole["TrialBalance"]}, 1, 2),
        part({"Item": [{"item_code": "I1"}, {"item_code": "I2"}], "Warehouse": whole["Warehouse"], "Stock": stock}, 2, 2),
    ])
    error = importer.preview_parts(dict(CLAIM))["errors"][0]
    assert (error["code"], error["where"]) == ("IMP-PRECISION", {"list": "Stock", "rows": [2], "field": "qty", "parts": [2]})
    failure = code_of(importer.apply_parts, dict(CLAIM), confirmed_by="reviewer", plan_hash="0" * 64)
    assert failure.where == {"list": "Stock", "rows": [2], "field": "qty", "parts": [2]} and posted(store) == []


# Eldon D19 in parts.

def test_twin_lines_across_parts_get_the_line_text(store):
    importer = OpeningImporter(store)
    stage_all(importer, small(ar2_to="C1"))
    error = importer.preview_parts(dict(CLAIM))["errors"][0]
    assert error["duplicate"]["list"] == "AR" and error["messages"]["en"].startswith("Two lines are")
    assert error["ar_review"] == "unreviewed_arabic"


# PR #932 fix round 2: Eldon 26, 50, 12.

# Eldon 26: the row limit is checked when a part arrives, under the store's write lock.

def test_row_limit_counts_stored_parts_sent_with_the_rows_wrapper(store):
    narrow, parts = OpeningImporter(store, max_rows=7), small()
    parts[1]["datasets"]["Customer"] = {"rows": parts[1]["datasets"]["Customer"]}  # 2 rows, one dict
    assert narrow.stage(parts[1])["status"] == "staged"
    assert narrow.stage(parts[0])["status"] == "staged"  # 2 + 4 rows
    assert code_of(narrow.stage, parts[2]).code == "IMP-LIMIT"  # 6 + 2 > 7
    with store.transaction():
        assert sorted(store.claim_parts("tenant-a", "Synthetic Trading")["parts"]) == [1, 2]


def test_two_parts_sent_at_once_cannot_both_pass_the_row_limit(store, tmp_path):
    parts = small()
    OpeningImporter(store).stage(parts[0])  # 4 rows; 2 more fit in 7, 4 more do not
    a, b = OpeningImporter(reopen(tmp_path), max_rows=7), OpeningImporter(reopen(tmp_path), max_rows=7)
    assert race(lambda: a.stage(parts[1]), lambda: b.stage(parts[2])) == ["IMP-LIMIT", "staged"]
    [i.backend.close() for i in (a, b)]


# Eldon 50 (a): two tenants with the same company name and batch id never touch each other's claim.

def tenant_b(tmp_path):
    return SQLiteImportBackend(str(tmp_path / "claim.db"), company_currencies={("tenant-b", "Synthetic Trading"): "SAR"},
                               session=lambda: {"user_id": "b-user", "human": True, "tenant_id": "tenant-b",
                                                "companies": ["Synthetic Trading"], "roles": ["Accounts Manager"]})


def test_two_tenants_with_the_same_company_and_batch_id_keep_their_claims_apart(store, tmp_path):
    importer = OpeningImporter(store)
    stage_all(importer, small())
    b_claim = dict(CLAIM, tenant_id="tenant-b")
    with tenant_b(tmp_path) as b_store:
        other = OpeningImporter(b_store)
        assert code_of(other.withdraw_parts, dict(b_claim)).code == "IMP-PARTS"
        assert other.preview_parts(dict(b_claim))["errors"][0]["code"] == "IMP-PARTS"
        assert other.stage(dict(small()[0], tenant_id="tenant-b"))["status"] == "staged"
        assert other.withdraw_parts(dict(b_claim))["status"] == "withdrawn"
        assert apply_as(other, batch(tenant_id="tenant-b"))["status"] == "applied"  # an opening under opening-1
        b_rows = b_store.records("tenant-b", "Synthetic Trading")
        assert {r["entity"] for r in b_rows} >= {"TrialBalance", "AR"}
    assert importer.preview_parts(dict(CLAIM))["ok"]
    assert importer.withdraw_parts(dict(CLAIM))["status"] == "withdrawn"
    stage_all(importer, small())
    assert post(importer)["status"] == "applied" and len(posted(store)) == 8
    assert store.records("tenant-b", "Synthetic Trading") == b_rows


# Eldon 50 (b): a posted claim's approval does not answer for another company.

def test_posted_claim_hash_sent_for_another_company_is_refused(store):
    importer = OpeningImporter(store)
    stage_all(importer, small())
    plan_hash = importer.preview_parts(dict(CLAIM))["plan_hash"]
    assert post(importer)["status"] == "applied"
    other = dict(CLAIM, company="Other Co")
    assert code_of(importer.apply_parts, other, confirmed_by="reviewer", plan_hash=plan_hash).code == "IMP-CONFLICT"
    assert posted(store, "Other Co") == []


# Eldon 12: a waiting set is named as waiting; a posted opening keeps IMP-OPENING-CONFLICT.

def test_waiting_set_has_its_own_sentence_and_tells_other_companies_nothing(store, tmp_path):
    importer = OpeningImporter(store)
    importer.stage(small()[0])
    error = code_of(importer.stage, dict(small()[0], batch_id="opening-2")).to_dict()
    assert error["messages"]["en"] == ("An opening in parts is waiting for this company. Nothing of it has been posted. "
                                       "Send the missing parts and post it, or withdraw it first.")
    assert error["ar_review"] == "unreviewed_arabic" and error["messages"]["ar"]
    with other_co_user(tmp_path) as other_store:
        other = OpeningImporter(other_store)
        assert code_of(other.stage, dict(small()[0], batch_id="opening-2")).code == "IMP-AUTH"
        assert apply_as(other, batch(company="Other Co", batch_id="other-1"))["status"] == "applied"


def test_posted_opening_in_parts_keeps_the_opening_conflict(store):
    importer = OpeningImporter(store)
    stage_all(importer, small())
    assert post(importer)["status"] == "applied"
    assert code_of(apply, importer, batch(batch_id="single")).code == "IMP-OPENING-CONFLICT"
    assert code_of(importer.stage, dict(small()[0], batch_id="opening-2")).code == "IMP-OPENING-CONFLICT"
