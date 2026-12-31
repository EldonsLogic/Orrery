"""ERP-013 slice 2b: the owner confirms near-duplicate names inside a part; every refusal says where.

Synthetic data only, Tier 3. Names below are invented.
"""
import json
import os
import sqlite3

import pytest
from services.discovery.prevalidate import prevalidate

from change_engine.importer import ImportFailure, OpeningImporter, SQLiteImportBackend
from change_engine.importer import backend as backend_module
from change_engine.importer.entry import call
from change_engine.importer.validation import prepare_parts, stage_part
from change_engine.tests.test_erp_013_offline_answers import session_body
from change_engine.tests.test_erp_013_opening_importer import batch
from change_engine.tests.test_erp_013_opening_parts import CLAIM, COMPANIES, code_of, part, post, posted, small

NAMES = ("محمد أحمد", "أحمد محمد")  # word order swapped: DSC-019 shows them for the owner's review
USER = {"user_id": "reviewer", "capabilities": ["opening_import", "opening_import_confirm"]}


def session():
    return {"user_id": USER["user_id"], "human": True, "tenant_id": "tenant-a",
            "companies": ["Synthetic Trading", "Other Co"], "capabilities": list(USER["capabilities"])}


@pytest.fixture
def store(tmp_path):
    USER.update(user_id="reviewer", capabilities=["opening_import", "opening_import_confirm"])
    backend = SQLiteImportBackend(str(tmp_path / "claim.db"), session=session, company_currencies=COMPANIES)
    yield backend
    backend.close()


def near_parts(extra=None, company="Synthetic Trading"):
    """small(), with part 2 holding two customers whose names the owner must look at."""
    parts = small()
    customers = [{"customer_code": "C1", "customer_name": NAMES[0]}, {"customer_code": "C2", "customer_name": NAMES[1]}]
    parts[1] = part({"Customer": customers + (extra or [])}, 2, 3, company=company)
    return parts


def confirm(importer, source, shown=None, **kwargs):
    shown = shown or importer.preview_part(source)
    args = {"confirmed_by": USER["user_id"], "part_hash": shown["part_hash"],
            "owner_confirmed_distinct": [g["id"] for g in shown["name_groups"]], **kwargs}
    return importer.confirm_part(source, **args)


def stage_confirmed(importer, parts):
    importer.stage(parts[0])
    confirm(importer, parts[1])
    importer.stage(parts[2])


# Item 1: today a part with near-duplicate names is refused at validation.py stage_part (before this slice,
# lines 611-614) with counts only, and the overall check refuses it again; the company was stuck.

def test_part_preview_shows_the_pairs_by_list_field_and_rows_never_the_names(store):
    importer = OpeningImporter(store)
    shown = importer.preview_part(near_parts()[1])
    assert not shown["ok"] and shown["errors"][0]["code"] == "IMP-REPORT"
    assert shown["errors"][0]["where"] == {"parts": [2]}
    assert [{k: g[k] for k in ("list", "field", "rows")} for g in shown["name_groups"]] == [
        {"list": "Customer", "field": "customer_name", "rows": [1, 2]}]
    assert len(shown["part_hash"]) == 64 and not any(n in json.dumps(shown, ensure_ascii=False) for n in NAMES)
    store._session = lambda: {**session(), "companies": ["Synthetic Trading"]}  # point 10: one company to fill in
    raw = call(importer, "preview_part", session_body(near_parts()[1]))
    assert raw["name_groups"] == shown["name_groups"] and raw["part_hash"] == shown["part_hash"]
    assert importer.preview_part(small()[1])["ok"] and importer.preview_part(small()[1])["name_groups"] == []


def test_confirmed_part_is_stored_with_who_and_when_and_the_claim_posts(store):
    importer = OpeningImporter(store)
    parts = near_parts()
    error = code_of(importer.stage, parts[1])
    assert (error.code, error.where) == ("IMP-REPORT", {"parts": [2]})
    importer.stage(parts[0])
    shown = importer.preview_part(parts[1])
    assert confirm(importer, parts[1], shown)["status"] == "staged"
    assert importer.stage(parts[1])["status"] == "already_staged"
    store._session = lambda: {**session(), "companies": ["Synthetic Trading"]}  # point 10: one company to fill in
    assert call(importer, "confirm_part", session_body(parts[1]), part_hash=shown["part_hash"],
                owner_confirmed_distinct=[shown["name_groups"][0]["id"]])["status"] == "already_staged"
    importer.stage(parts[2])
    row = store.conn.execute("SELECT staged_by, confirmed_groups_json, confirmed_by, confirmed_at "
                             "FROM import_claim_parts WHERE number=2").fetchone()
    assert (row[0], json.loads(row[1]), row[2]) == ("reviewer", [shown["name_groups"][0]["id"]], "reviewer")
    assert row[3] and row[3].endswith("Z")
    preview = importer.preview_parts(dict(CLAIM))
    assert preview["ok"] and preview["owner_confirmed_distinct"] == [shown["name_groups"][0]["id"]]
    assert post(importer)["status"] == "applied" and len(posted(store)) == 8


@pytest.mark.parametrize("change", ["subset", "superset", "other_id", "repeat", "hash", "none", "user"])
def test_confirmation_must_name_exactly_the_pairs_of_exactly_this_part(store, change):
    importer = OpeningImporter(store)
    source = near_parts([{"customer_code": "C3", "customer_name": "Gamma Trading"},
                         {"customer_code": "C4", "customer_name": "Trading Gamma"}])[1]
    shown = importer.preview_part(source)
    ids = [g["id"] for g in shown["name_groups"]]
    assert len(ids) == 2
    args = {"subset": {"owner_confirmed_distinct": ids[:1]},
            "superset": {"owner_confirmed_distinct": ids + ["0" * 64]},
            "other_id": {"owner_confirmed_distinct": [ids[0], "0" * 64]},
            "repeat": {"owner_confirmed_distinct": [ids[0], ids[0]]},
            "hash": {"part_hash": "0" * 64}, "none": {"owner_confirmed_distinct": []},
            "user": {"confirmed_by": "someone-else"}}[change]
    assert code_of(confirm, importer, source, shown, **args).code == "IMP-CONFIRM"
    assert store.conn.execute("SELECT COUNT(*) FROM import_claim_parts").fetchone()[0] == 0


def test_a_changed_part_one_more_pair_or_another_company_voids_the_confirmation(store):
    importer = OpeningImporter(store)
    shown = importer.preview_part(near_parts()[1])
    longer = near_parts([{"customer_code": "C3", "customer_name": "Gamma Trading"},
                         {"customer_code": "C4", "customer_name": "Trading Gamma"}])[1]
    for other in (longer, near_parts(company="Other Co")[1],
                  near_parts([{"customer_code": "C5", "customer_name": "Zeta"}])[1]):
        assert code_of(confirm, importer, other, shown).code == "IMP-CONFIRM"
    assert store.conn.execute("SELECT COUNT(*) FROM import_claim_parts").fetchone()[0] == 0


def test_confirming_needs_the_confirm_right_and_a_part_without_pairs_cannot_be_confirmed(store):
    importer = OpeningImporter(store)
    source = near_parts()[1]
    shown = importer.preview_part(source)
    USER["capabilities"] = ["opening_import"]
    assert code_of(confirm, importer, source, shown).code == "IMP-AUTH"
    USER["capabilities"] = ["opening_import", "opening_import_confirm"]
    plain = small()[1]
    plain_hash = importer.preview_part(plain)["part_hash"]
    assert code_of(importer.confirm_part, plain, confirmed_by="reviewer", part_hash=plain_hash,
                   owner_confirmed_distinct=[shown["name_groups"][0]["id"]]).code == "IMP-CONFIRM"


def test_exact_twins_are_refused_before_any_pair_is_shown_and_can_never_be_confirmed(store):
    importer = OpeningImporter(store)
    twins = part({"Customer": [{"customer_name": "Cash Store"}, {"customer_name": "Ｃａｓｈ Store"}]}, 2, 3)
    shown = importer.preview_part(twins)
    assert shown["errors"][0]["code"] == "IMP-DUPLICATE" and "name_groups" not in shown
    assert shown["errors"][0]["duplicate"] == {"list": "Customer", "rows": [1, 2], "parts": [2, 2]}
    error = code_of(importer.confirm_part, twins, confirmed_by="reviewer", part_hash="0" * 64,
                    owner_confirmed_distinct=["0" * 64])
    assert error.code == "IMP-DUPLICATE"
    # A twin of a stored master (one-part batch posted earlier) is refused the same way.
    stored = batch({"Customer": [{"customer_name": "Cash Store"}]})
    preview = importer.preview(stored)
    importer.apply(stored, confirmed_by="reviewer", plan_hash=preview["plan_hash"])
    alone = part({"Customer": [{"customer_name": "Ｃａｓｈ Store"}]}, 2, 3, batch_id="opening-2")
    assert importer.preview_part(alone)["errors"][0]["duplicate"] == {
        "list": "Customer", "rows": [1], "existing": True, "parts": [2]}


def test_withdraw_voids_the_confirmation_even_for_the_same_part(store):
    importer = OpeningImporter(store)
    parts = near_parts()
    stage_confirmed(importer, parts)
    importer.withdraw_parts(dict(CLAIM))
    assert code_of(importer.stage, parts[1]).code == "IMP-REPORT"


def test_a_tampered_stored_confirmation_is_refused_by_the_overall_check(store):
    importer = OpeningImporter(store)
    stage_confirmed(importer, near_parts())
    store.conn.execute("UPDATE import_claim_parts SET confirmed_groups_json='[]' WHERE number=2")
    error = importer.preview_parts(dict(CLAIM))["errors"][0]
    assert (error["code"], error["where"]) == ("IMP-REPORT", {"parts": [2]})
    store.conn.execute("UPDATE import_claim_parts SET confirmed_groups_json=NULL WHERE number=2")
    assert code_of(importer.apply_parts, dict(CLAIM), confirmed_by="reviewer", plan_hash="0" * 64).code == "IMP-REPORT"
    assert posted(store) == []


def test_the_approval_covers_the_confirmation_and_claims_without_pairs_keep_their_hash():
    sources, currency = near_parts(), (lambda t, c: "SAR")
    ids = [g["id"] for g in stage_part(sources[1], 10_000, currency)["groups"]]

    def hashed(confirmed_by, groups=ids):
        conf = [None, {"groups": groups, "confirmed_by": confirmed_by}, None]
        plan, result = prepare_parts(sources, 10_000, lambda e, k: None, currency, confirmations=conf)
        return plan, result["plan_hash"]
    plan, first = hashed("reviewer")
    assert plan["part_name_confirmations"] == [{"part": 2, "groups": ids, "confirmed_by": "reviewer"}]
    assert hashed("owner-2")[1] != first
    with pytest.raises(ImportFailure) as exc:
        hashed("reviewer", groups=[])
    assert exc.value.code == "IMP-REPORT"
    plain = small()
    a = prepare_parts(plain, 10_000, lambda e, k: None, currency)
    b = prepare_parts(plain, 10_000, lambda e, k: None, currency, confirmations=[None, None, None])
    assert a[1]["plan_hash"] == b[1]["plan_hash"] and "part_name_confirmations" not in a[0]


def test_one_part_confirmation_records_when_and_its_preview_shows_rows_not_names(store):
    importer = OpeningImporter(store)
    source = batch({"Customer": [{"customer_code": "C1", "customer_name": NAMES[0]},
                                 {"customer_code": "C2", "customer_name": NAMES[1]}]})
    preview = importer.preview(source)
    assert [{k: g[k] for k in ("list", "field", "rows")} for g in preview["name_groups"]] == [
        {"list": "Customer", "field": "customer_name", "rows": [1, 2]}]
    assert not any(n in json.dumps(preview, ensure_ascii=False) for n in NAMES)
    importer.confirm(source, confirmed_by="reviewer", plan_hash=preview["plan_hash"],
                     owner_confirmed_distinct=[g["id"] for g in preview["name_groups"]])
    row = store.conn.execute("SELECT confirmed_by, confirmed_at FROM import_distinct_confirmations").fetchone()
    assert row[0] == "reviewer" and row[1].endswith("Z")


# Item 2 (Eldon D4, D13): the list, the row and the field; an invisible sign is named as such.

@pytest.mark.parametrize("cell,where_extra,invisible", [
    ("Al\u200bpha", {}, True), ("Alpha\u2800", {}, True), ("Al\u200fpha", {}, True), ("\u200f", {}, True),
    ("=Alpha", {}, False)])
def test_text_refusal_names_list_row_field_and_an_invisible_sign(store, cell, where_extra, invisible):
    source = batch({"Customer": [{"customer_code": "C1", "customer_name": "Alpha"},
                                 {"customer_code": "C2", "customer_name": cell}]})
    error = OpeningImporter(store).preview(source)["errors"][0]
    expected = {"list": "Customer", "rows": [2], "field": "customer_name", **({"invisible": True} if invisible else {})}
    assert error["where"] == expected
    assert ("invisible sign" in error["messages"]["en"]) is invisible
    assert cell not in json.dumps(error, ensure_ascii=False)


def test_field_refusals_never_echo_a_key_or_value_of_the_customer(store):
    importer = OpeningImporter(store)
    secret = batch({"Customer": [{"customer_code": "C1", "secret-column": "x"}]})
    assert importer.preview(secret)["errors"][0]["where"] == {"list": "Customer", "rows": [1]}
    source = batch()
    source["datasets"]["AR"][1]["amount"] = "0.205"
    error = importer.preview(source)["errors"][0]
    assert (error["code"], error["where"]) == ("IMP-PRECISION", {"list": "AR", "rows": [2], "field": "amount"})
    assert "stock line" not in error["messages"]["en"]
    source = batch()
    del source["datasets"]["AR"][0]["amount"]
    assert importer.preview(source)["errors"][0]["where"] == {"list": "AR", "rows": [1], "field": "amount"}
    assert importer.preview(batch(posting_date="2026-02-30"))["errors"][0]["where"] == {"field": "posting_date"}
    source = batch()
    source["datasets"]["AR"][1]["customer"] = "C9"
    assert importer.preview(source)["errors"][0]["where"] == {"list": "AR", "rows": [2], "field": "customer"}
    source = batch()
    source["datasets"]["AR"][1]["amount"] = "0.19"  # account 1200 says 0.2 in the trial balance, row 2
    source["prevalidation"] = batch(datasets=source["datasets"])["prevalidation"]
    error = importer.preview(source)["errors"][0]
    assert (error["code"], error["where"]) == ("IMP-RECONCILE", {"list": "TrialBalance", "rows": [2], "field": "debit"})


def test_a_part_refusal_names_its_part(store):
    importer = OpeningImporter(store)
    bad = part({"Customer": [{"customer_code": "C1", "customer_name": "Al\u200dpha"}]}, 2, 3)
    error = code_of(importer.stage, bad)
    assert error.where == {"list": "Customer", "rows": [1], "field": "customer_name", "invisible": True, "parts": [2]}


# Item 3: who sent each part; missing parts; a busy store; the waiting set's batch id for its company only.

def test_who_sent_each_part_is_kept_and_a_repeat_by_someone_else_does_not_overwrite_it(store):
    importer = OpeningImporter(store)
    parts = small()
    importer.stage(parts[0])
    USER["user_id"] = "colleague"
    assert importer.stage(parts[0])["status"] == "already_staged"
    importer.stage(parts[1])
    rows = store.conn.execute("SELECT number, staged_by FROM import_claim_parts ORDER BY number").fetchall()
    assert [tuple(r) for r in rows] == [(1, "reviewer"), (2, "colleague")]


def test_missing_parts_are_named_and_a_busy_store_is_not_a_wrong_file(store, monkeypatch):
    importer = OpeningImporter(store)
    importer.stage(small()[0])
    error = importer.preview_parts(dict(CLAIM))["errors"][0]
    assert (error["code"], error["where"]) == ("IMP-PARTS", {"missing": [2, 3]})

    def busy(*_args):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(store, "claim_parts", busy)
    assert importer.preview_parts(dict(CLAIM))["errors"][0]["code"] == "IMP-WRITE"
    assert code_of(importer.apply_parts, dict(CLAIM), confirmed_by="reviewer", plan_hash="0" * 64).code == "IMP-WRITE"


def test_a_waiting_set_gives_its_batch_id_to_its_company_and_to_nobody_else(store, tmp_path):
    importer = OpeningImporter(store)
    importer.stage(small()[0])
    other_claim = dict(CLAIM, batch_id="opening-2")
    waiting = {"batch_id": "opening-1"}
    assert importer.preview_parts(other_claim)["errors"][0]["where"] == waiting
    for fn, kwargs in ((importer.apply_parts, {"confirmed_by": "reviewer", "plan_hash": "0" * 64}),
                       (importer.withdraw_parts, {})):
        error = code_of(fn, other_claim, **kwargs)
        assert (error.code, error.where) == ("IMP-PARTS-WAITING", waiting)
    assert code_of(importer.stage, part(small()[0]["datasets"], 1, 2, batch_id="opening-2")).where == waiting
    one_part = batch(batch_id="opening-2")
    assert code_of(importer.apply, one_part, confirmed_by="reviewer",
                   plan_hash=importer.preview(one_part)["plan_hash"]).where == waiting
    # Another company of the tenant reusing the claim's batch id learns nothing about it.
    reuse = batch(company="Other Co")
    error = code_of(importer.apply, reuse, confirmed_by="reviewer", plan_hash=importer.preview(reuse)["plan_hash"])
    assert (error.code, error.where) == ("IMP-CONFLICT", None)
    # Another tenant with the same company name sees no claim at all.
    other = SQLiteImportBackend(str(tmp_path / "claim.db"), company_currencies={("tenant-b", "Synthetic Trading"): "SAR"},
                                session=lambda: dict(session(), tenant_id="tenant-b"))
    try:
        error = OpeningImporter(other).preview_parts(dict(CLAIM, tenant_id="tenant-b"))["errors"][0]
        assert (error["code"], error.get("where")) == ("IMP-PARTS", None)
    finally:
        other.close()


def test_a_posted_set_under_another_batch_id_is_not_reported_as_waiting(store):
    importer = OpeningImporter(store)
    for source in small():
        importer.stage(source)
    post(importer)
    error = importer.preview_parts(dict(CLAIM, batch_id="opening-2"))["errors"][0]
    assert (error["code"], error.get("where")) == ("IMP-PARTS", None)


# Item 4: the row limit boundary (Low of the #932 fix-check) and D8's rest.

def test_exactly_max_rows_is_accepted_and_one_more_is_refused(store):
    importer = OpeningImporter(store, max_rows=6)
    four = part({"Account": [{"account_number": "1100", "account_type": "Receivable"},
                             {"account_number": "3000", "account_type": "Other"}],
                 "TrialBalance": [{"account": "1100", "account_type": "Receivable", "debit": "10.00", "credit": "0"},
                                  {"account": "3000", "account_type": "Other", "debit": "0", "credit": "10.00"}]}, 1, 2)
    two = part({"Customer": [{"customer_code": "C1", "customer_name": "Alpha"}],
                "AR": [{"customer": "C1", "amount": "10.00", "due_date": "2026-03-31"}]}, 2, 2)
    three = part({"Customer": [{"customer_code": "C1", "customer_name": "Alpha"},
                               {"customer_code": "C2", "customer_name": "Beta"}],
                  "AR": [{"customer": "C1", "amount": "10.00", "due_date": "2026-03-31"}]}, 2, 2)
    importer.stage(four)
    assert code_of(importer.stage, three).code == "IMP-LIMIT"
    assert importer.stage(two)["status"] == "staged"
    assert post(importer)["status"] == "applied"


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root ignores file modes")
def test_read_only_store_that_passes_the_marker_but_needs_a_migration_fails_closed(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    SQLiteImportBackend(str(path)).close()
    old = sqlite3.connect(path)
    old.execute("ALTER TABLE import_claim_parts DROP COLUMN staged_by")  # a store of the #932 head
    old.commit()
    old.close()
    path.chmod(0o444)
    opened = []
    real_connect = sqlite3.connect
    monkeypatch.setattr(backend_module.sqlite3, "connect",
                        lambda *a, **k: opened.append(real_connect(*a, **k)) or opened[-1])
    with pytest.raises(ImportFailure) as exc:
        SQLiteImportBackend(str(path))
    assert exc.value.code == "IMP-RECOVERY"
    with pytest.raises(sqlite3.ProgrammingError):
        opened[-1].execute("SELECT 1")


def test_confirm_right_is_checked_again_on_the_detached_copy(store, monkeypatch):
    importer = OpeningImporter(store)
    source = near_parts()[1]
    shown = importer.preview_part(source)
    calls = []
    real = store.identity

    def right_lost_after_first_look():  # the session changes between the first check and the detached one
        calls.append(1)
        identity = real()
        if len(calls) > 1:
            identity["capabilities"] = ["opening_import"]
        return identity
    monkeypatch.setattr(store, "identity", right_lost_after_first_look)
    assert code_of(confirm, importer, source, shown).code == "IMP-AUTH"
    assert store.conn.execute("SELECT COUNT(*) FROM import_claim_parts").fetchone()[0] == 0


def test_a_reported_name_that_no_row_holds_fails_closed():
    from change_engine.importer.validation import _shown_groups
    rows = {"Customer": [{"customer_code": "C1", "customer_name": NAMES[0]}]}
    group = {"id": "0" * 64, "entity": "Customer", "kind": "party", "rule": "r", "members": list(NAMES)}
    with pytest.raises(ImportFailure) as exc:
        _shown_groups([group], rows)
    assert exc.value.code == "IMP-REPORT"


# Eldon item 9 (approval of #932): the exact-retry lookup must not see a posting that is not saved yet.

def test_a_retry_during_a_posting_whose_save_fails_is_not_already_applied(store, monkeypatch):
    import threading
    importer = OpeningImporter(store)
    source = batch()
    plan_hash = importer.preview(source)["plan_hash"]
    first_in, second_read, results = threading.Event(), threading.Event(), {}
    real_commit, real_journal, main = store.commit_batch, store.journal, threading.get_ident()

    def save_fails_after_the_diary_line(*args, **kwargs):
        real_commit(*args, **kwargs)  # the diary line is written, not yet saved
        first_in.set()
        second_read.wait(10)  # the second call has looked at the diary once
        raise sqlite3.OperationalError("disk I/O error")

    def journal(*args):
        found = real_journal(*args)
        if threading.get_ident() == main and first_in.is_set():
            second_read.set()
        return found
    monkeypatch.setattr(store, "commit_batch", save_fails_after_the_diary_line)
    monkeypatch.setattr(store, "journal", journal)
    # The reference store's currency read waits for its lock and hides the race; a backend need not (a live
    # one may keep the currency elsewhere), so the read here takes no lock.
    monkeypatch.setattr(store, "company_currency", lambda tenant, company: "SAR")

    def first():
        try:
            importer.apply(source, confirmed_by="reviewer", plan_hash=plan_hash)
        except ImportFailure as exc:
            results["first"] = exc.code
    thread = threading.Thread(target=first)
    thread.start()
    assert first_in.wait(5)
    monkeypatch.setattr(store, "commit_batch", real_commit)
    try:
        results["second"] = importer.apply(source, confirmed_by="reviewer", plan_hash=plan_hash)["status"]
    except ImportFailure as exc:
        results["second"] = exc.code
    thread.join(5)
    assert results["first"] == "IMP-WRITE"
    journal = store.journal("tenant-a", "opening-1")
    assert results["second"] == "applied" and journal and journal["status"] == "applied"
    assert len(store.records("tenant-a", "Synthetic Trading")) == 10


# Eldon 38 (#941): one name under two codes, or under a code and without one, is a pair to show (rule same_name).
# Shown and refused until the owner confirms, as Eldon recommended on 2026-12-24 (Q-556); his answer follows.

SAME = {"both": [{"customer_code": "C1", "customer_name": "Alpha"}, {"customer_code": "C2", "customer_name": "Alpha"}],
        "one": [{"customer_code": "C1", "customer_name": "Alpha"}, {"customer_code": "C2", "customer_name": "Gamma"},
                {"customer_name": "Alpha"}],
        "item": [{"customer_code": "C1", "customer_name": "Alpha"}, {"customer_code": "C2", "customer_name": "Gamma"}]}
SAME_ROWS = {"both": ("Customer", [1, 2]), "one": ("Customer", [1, 3]), "item": ("Item", [1, 2])}


def same_parts(case):
    parts = small()
    datasets = {"Customer": SAME[case]}
    if case == "item":
        datasets["Item"] = [{"item_code": "I1", "item_name": "Steel Bolt"}, {"item_code": "I2", "item_name": "Steel Bolt"}]
    parts[1] = part(datasets, 2, 3)
    return parts


@pytest.mark.parametrize("case", ["both", "one", "item"])
def test_one_name_under_two_codes_in_a_part_is_shown_refused_and_posts_once_confirmed(store, case):
    importer = OpeningImporter(store)
    parts = same_parts(case)
    shown = importer.preview_part(parts[1])
    entity, rows = SAME_ROWS[case]
    assert [{k: g[k] for k in ("list", "rows")} for g in shown["name_groups"]] == [{"list": entity, "rows": rows}]
    assert shown["errors"][0]["code"] == "IMP-REPORT" and "Steel" not in json.dumps(shown)
    assert code_of(importer.stage, parts[1]).code == "IMP-REPORT"
    importer.stage(parts[0])
    assert confirm(importer, parts[1], shown)["status"] == "staged"
    importer.stage(parts[2])
    assert post(importer)["status"] == "applied"


def test_one_name_without_any_code_stays_a_twin_and_is_never_shown_as_a_pair(store):
    twins = part({"Customer": [{"customer_name": "Alpha"}, {"customer_name": "Alpha"}]}, 2, 3)
    error = OpeningImporter(store).preview_part(twins)["errors"][0]
    assert error["code"] == "IMP-DUPLICATE" and error["duplicate"] == {"list": "Customer", "rows": [1, 2], "parts": [2, 2]}


def test_one_name_twice_next_to_another_spelling_is_one_group_not_two(store):
    rows = [{"customer_code": "C1", "customer_name": "Alpha"}, {"customer_code": "C2", "customer_name": "Alpha"},
            {"customer_code": "C3", "customer_name": "alpha"}]
    shown = OpeningImporter(store).preview_part(part({"Customer": rows}, 2, 3))
    assert [g["rows"] for g in shown["name_groups"]] == [[1, 2, 3]]


def test_a_supplied_report_naming_a_same_name_group_is_still_refused(store):
    rows = [{"customer_code": "C1", "customer_name": "Alpha"}, {"customer_code": "C2", "customer_name": "Alpha"},
            {"customer_code": "C3", "customer_name": NAMES[0]}, {"customer_code": "C4", "customer_name": NAMES[1]}]
    source = part({"Customer": rows}, 2, 3)
    source["prevalidation"] = prevalidate(rows, {"required": {"*": []}, "fields": {"party": "customer_name"}}).to_dict()
    assert OpeningImporter(store).preview_part(source)["name_groups"]  # the honest report passes the checks
    for member in source["prevalidation"]["name_groups"]["party"][0]["members"]:
        member["name"] = "Alpha"  # the report checks hold the caller to DSC-019's own groups, as before
    shown = OpeningImporter(store).preview_part(source)
    assert shown["errors"][0]["code"] == "IMP-REPORT" and "name_groups" not in shown


@pytest.mark.parametrize("entity", ["Customer", "Item"])
def test_one_name_under_two_codes_in_one_file_is_shown_refused_and_posts_once_confirmed(store, entity):
    importer = OpeningImporter(store)
    source = batch()
    if entity == "Customer":
        source["datasets"]["Customer"][1]["customer_name"] = "Synthetic buyer"
    else:
        source["datasets"]["Item"] = [{"item_code": "I1", "item_name": "Steel Bolt"},
                                      {"item_code": "I2", "item_name": "Steel Bolt"}]
    source = batch(source["datasets"])
    preview = importer.preview(source)
    assert [{k: g[k] for k in ("list", "rows")} for g in preview["name_groups"]] == [{"list": entity, "rows": [1, 2]}]
    assert code_of(importer.apply, source, confirmed_by="reviewer", plan_hash=preview["plan_hash"]).code == "IMP-REPORT"
    importer.confirm(source, confirmed_by="reviewer", plan_hash=preview["plan_hash"],
                     owner_confirmed_distinct=[g["id"] for g in preview["name_groups"]])
    final = importer.preview(source)
    assert final["ok"] and final["owner_confirmed_distinct"] == [g["id"] for g in preview["name_groups"]]
    assert importer.apply(source, confirmed_by="reviewer", plan_hash=final["plan_hash"])["status"] == "applied"


def test_a_confirmed_same_name_pair_does_not_cover_other_rows(store):
    importer = OpeningImporter(store)
    datasets = batch()["datasets"]
    datasets["Customer"][1]["customer_name"] = "Synthetic buyer"
    source = batch(datasets)
    preview = importer.preview(source)
    importer.confirm(source, confirmed_by="reviewer", plan_hash=preview["plan_hash"],
                     owner_confirmed_distinct=[g["id"] for g in preview["name_groups"]])
    datasets["Customer"].append({"customer_code": "C3", "customer_name": "Synthetic buyer"})
    longer = batch(datasets)
    again = importer.preview(longer)
    assert not again["ok"] and [g["rows"] for g in again["name_groups"]] == [[1, 2, 3]]
    assert code_of(importer.apply, longer, confirmed_by="reviewer", plan_hash=again["plan_hash"]).code == "IMP-REPORT"


# Eldon 16 (#941): the calls for parts name the field of a bad batch number and of a bad part header.

def test_parts_calls_name_the_batch_id_and_part_fields(store):
    importer = OpeningImporter(store)
    hidden = dict(small()[0], batch_id="opening\u200b-1")
    error = code_of(importer.stage, hidden)
    assert error.where == {"field": "batch_id", "invisible": True}
    bad = dict(small()[0], part={"number": 4, "of": 3})
    error = code_of(importer.stage, bad)
    assert (error.code, error.where) == ("IMP-SCHEMA", {"field": "part"})
    assert importer.preview_parts(dict(CLAIM, batch_id="\u200f"))["errors"][0]["where"] == {
        "field": "batch_id", "invisible": True}


# Eldon 29 (#941): only control signs, signs that do not show and blank-looking symbols are called invisible.

@pytest.mark.parametrize("cell,code,invisible", [
    ("Al\u0600pha", "IMP-FORMULA", False),  # the Arabic number sign shows
    ("Al\u0007pha", "IMP-FORMULA", True),  # a real control sign
    ("Al\u200bpha", "IMP-FORMULA", True),  # a zero-width sign
    ("Al\u2800pha", "IMP-SCHEMA", True),  # a blank-looking symbol
])
def test_only_signs_that_do_not_show_are_called_invisible(store, cell, code, invisible):
    source = batch({"Customer": [{"customer_code": "C1", "customer_name": cell}]})
    error = OpeningImporter(store).preview(source)["errors"][0]
    assert error["code"] == code and error["where"].get("invisible", False) is invisible
    assert error["where"]["field"] == "customer_name"


# Eldon 32 (#941): a trial balance line with both a debit and a credit names the credit.

def test_a_trial_balance_line_with_debit_and_credit_names_the_credit(store):
    datasets = batch()["datasets"]
    datasets["TrialBalance"][0]["credit"] = "0.1"
    error = OpeningImporter(store).preview(batch(datasets))["errors"][0]
    assert (error["code"], error["where"]) == ("IMP-SCHEMA", {"list": "TrialBalance", "rows": [1], "field": "credit"})


def test_two_items_with_an_empty_name_give_no_group():
    """Eldon's second Low point on #941: the empty-name guard of `_same_names` turns red without it."""
    from change_engine.importer.upstream import _same_names

    raw = [{"item_code": "I1", "item_name": ""}, {"item_code": "I2", "item_name": ""}]
    assert _same_names("Item", raw, {"Item": {"item": "item_name"}}, set()) == []
    raw.append({"item_code": "I3", "item_name": "Steel Bolt"})
    raw.append({"item_code": "I4", "item_name": "Steel Bolt"})
    assert _same_names("Item", raw, {"Item": {"item": "item_name"}}, set()) == [("item", "same_name", ["Steel Bolt"])]
