"""ERP-013 slice B together with CMP-046 (#916): the install hooks and the opening invoices of a UAE company.

Offline, on the stand-in of the engine in test_erp_013_live_adapter.py: nothing here proves engine behaviour
(test_erp_013_live_bench.py does that on a real bench, with a Saudi company). The stand-in document runs the
two CMP-046 hooks registered in hooks.py on Sales Invoice (validate on insert and on the save that posts, then
before_submit, before the ledger is booked); the record-event hooks are left out. Synthetic data only.

On a UAE company CMP-046 refuses the importer's opening invoices (fail closed): the importer fills none of the
facts, and the rule for opening invoices is a later slice. The caller sees only IMP-WRITE with list and row
(and, since slice B2 item 3, that the field is not named).
"""
from __future__ import annotations

import importlib
import sys
from types import ModuleType, SimpleNamespace

import pytest

from change_engine import hooks
from change_engine.importer import ImportFailure
from change_engine.importer import live_schema
from change_engine.patches import cmp_046_uae_invoice_facts as patch_module
from change_engine.print_formats import uae_invoice_facts as facts
from change_engine.print_formats.document_labels import DOCUMENT_LABELS
from change_engine.tests.test_erp_013_live_adapter import Doc, pending, posting_backend, posting_engine

FACTS_MODULE = "change_engine.print_formats.uae_invoice_facts"
SCHEMA_HOOK = "change_engine.importer.live_schema.ensure_tables"
PLAN = {"tenant_id": "t_erp013a", "batch_id": "b1", "company": "Co", "posting_date": "2026-01-01",
        "currency_precision": 2, "source_digest": "s" * 64, "pending_plan_hash": None, "master_changes": []}


def _label(code):
    return DOCUMENT_LABELS[code][1]


# -- after_install runs both entries --------------------------------------------------------------------
class InstallDB:
    def __init__(self, log, created):
        self.log, self.created = log, created

    def table_exists(self, doctype):
        return doctype == "Sales Invoice"

    def updatedb(self, doctype):
        self.log.append(("updatedb", doctype))

    def has_column(self, doctype, field):
        return field in self.created

    def sql_ddl(self, query):
        self.log.append(("ddl", query.split("`")[1]))

    def sql(self, query, *args, **kwargs):
        self.log.append(("sql", " ".join(query.split())))
        if query.startswith("SHOW COLUMNS"):  # #1024 item 10: a table made now has the layout-2 column
            return [("engine_json",)]

    def commit(self):
        self.log.append(("commit",))


def _install_engine(monkeypatch):
    log, created = [], {}

    def create_custom_fields(fields, update=False):
        assert update is True and list(fields) == ["Sales Invoice"]
        created.update({row["fieldname"]: SimpleNamespace(**row) for row in fields["Sales Invoice"]})
        log.append(("create_custom_fields", tuple(created)))

    engine = ModuleType("frappe")
    engine.db = InstallDB(log, created)
    engine.local = SimpleNamespace(site="t-erp013-uae.localhost")
    engine.clear_cache = lambda doctype=None: None
    engine.get_meta = lambda doctype: SimpleNamespace(get_field=created.get)
    custom_field = ModuleType("frappe.custom.doctype.custom_field.custom_field")
    custom_field.create_custom_fields = create_custom_fields
    for name in ("frappe.custom", "frappe.custom.doctype", "frappe.custom.doctype.custom_field"):
        monkeypatch.setitem(sys.modules, name, ModuleType(name))
    monkeypatch.setitem(sys.modules, "frappe.custom.doctype.custom_field.custom_field", custom_field)
    monkeypatch.setitem(sys.modules, "frappe", engine)
    return log


def _resolve(path):
    module, name = path.rsplit(".", 1)
    return getattr(importlib.import_module(module), name)


def test_after_install_runs_the_uae_invoice_facts_and_the_importer_tables_in_that_order(monkeypatch):
    """Both entries stay; the fields are checked before the importer's hook commits, and both run for real."""
    assert hooks.after_install[-3:] == [f"{patch_module.PATCH}.execute", SCHEMA_HOOK, "change_engine.outgoing_mail.enforce_settings"]
    assert hooks.after_migrate == [SCHEMA_HOOK, "change_engine.outgoing_mail.enforce_settings"]
    log = _install_engine(monkeypatch)
    ran = []
    for path in hooks.after_install:
        if path in (f"{patch_module.PATCH}.execute", SCHEMA_HOOK):
            _resolve(path)()
        ran.append(path)  # the two older entries have their own tests
    assert ran == hooks.after_install
    steps = [entry[0] for entry in log]
    assert steps.index("create_custom_fields") < steps.index("updatedb") < steps.index("ddl")
    assert log[steps.index("create_custom_fields")][1] == facts.INSTALLED_FIELDS
    made = {entry[1] for entry in log if entry[0] == "ddl"}
    assert made == {f"ce_import_{name}" for name in ("lock", "meta", "records", "batches", "openings", "master_changes",
                                                     "distinct_confirmations", "claims", "claim_parts",
                                                     "claim_withdrawals", "failures")}
    assert log[-1] == ("commit",)
    sqls = [entry[1] for entry in log if entry[0] == "sql"]
    assert "INSERT IGNORE INTO `ce_import_lock`" in sqls[0]
    # Slice B2: an empty store is stamped with its versions after the lock row, before the commit.
    stamps = [q for q in sqls if q.startswith("INSERT INTO `ce_import_meta`")]
    assert len(stamps) == len(live_schema.STORE_VERSIONS) and sqls[-len(stamps):] == stamps


# -- an opening invoice on a site where CMP-046 is installed --------------------------------------------
class Meta:
    """The site ran the CMP-046 patch at install (above): the Sales Invoice holds the seven fields."""

    def has_field(self, field):
        return field in facts.INSTALLED_FIELDS


class EngineRefusal(Exception):
    pass


class FactsDoc(Doc):
    meta = Meta()

    def _hooks(self, event):
        path = hooks.doc_events.get(self.doctype, {}).get(event)
        if isinstance(path, str) and path.startswith(FACTS_MODULE + "."):  # CMP-046's own hooks only
            _resolve(path)(self, event)

    def get_doc_before_save(self):
        return self._stored

    def insert(self):
        self.docstatus, self._stored = 0, None
        self._hooks("validate")
        return super().insert()

    def _submit(self):
        self._stored = SimpleNamespace(**{k: getattr(self, k, None) for k in (*facts.INSTALLED_FIELDS, "customer")})
        self.docstatus = 1
        self._hooks("validate")
        self._hooks("before_submit")
        super()._submit()  # books the ledger only once the hooks let it post


def _engine(monkeypatch, country):
    f = posting_engine()
    f.thrown = []
    plain = f.db.get_value

    def get_value(doctype, name=None, field=None, *args, **kwargs):
        if (doctype, field) == ("Company", "country"):
            assert name == "Co"
            return country
        return plain(doctype, name, field, *args, **kwargs)

    def throw(message, *args, **kwargs):
        f.thrown.append(message)
        raise EngineRefusal(message)

    def get_doc(values):
        doc = FactsDoc(engine=f, flags=SimpleNamespace(), **values)
        f.made.append(doc)
        return doc

    f.db.get_value, f.throw, f.get_doc = get_value, throw, get_doc
    f.msgprint = lambda message: None
    f.has_permission = lambda *args, **kwargs: True
    monkeypatch.setitem(sys.modules, "frappe", f)  # the hooks import the engine module
    return f


def _apply(backend):
    with backend.transaction():
        backend._pending = pending()
        backend.commit_batch(PLAN, "h" * 64, "u")


@pytest.mark.parametrize("country", ["United Arab Emirates", "AE"])
def test_a_uae_companys_opening_invoice_is_refused_with_cmp_046s_reasons_and_the_import_rolls_back(
        monkeypatch, country):
    f = _engine(monkeypatch, country)
    backend = posting_backend(monkeypatch, f)
    with pytest.raises(ImportFailure) as exc:
        _apply(backend)
    # The importer's answer: list and row, never the engine's words.
    assert (exc.value.code, exc.value.where) == ("IMP-WRITE", {"list": "AR", "rows": [1], "not_named": ["field"]})
    assert _label("uae_supply_date_missing") not in str(exc.value.to_dict())
    # CMP-046's own refusal, in the catalogue's words: the facts the importer does not give.
    assert len(f.thrown) == 1
    text = f.thrown[0]
    for code in ("uae_supply_date_missing", "uae_buyer_registration_missing", "uae_special_cases_missing"):
        assert _label(code) in text
    assert _label("uae_invoice_facts_not_installed") not in text
    blank = [facts.FLAG_FIELDS["reverse_charge"], facts.FLAG_FIELDS["implementing_state_supply"]]
    answered = [facts.FLAG_FIELDS["raised_by_buyer"], facts.FLAG_FIELDS["agent_supply"]]  # validate filled "No"
    assert all(_label(facts.LABEL_KEYS[field]) in text for field in blank)
    assert all(_label(facts.LABEL_KEYS[field]) not in text for field in answered)
    # All or nothing: the invoice was made as a draft, nothing posted, no ledger row, no batch row, no commit.
    assert [doc.doctype for doc in f.made] == ["Sales Invoice"] and f.submitted == [] and f.db.gl == []
    assert "COMMIT" not in f.db.log and f.db.log[-1] == "ROLLBACK"
    assert not any("ce_import_batches" in q and q.startswith("INSERT") for q in f.db.log)
    assert backend._pending == {}


@pytest.mark.parametrize("country", ["Saudi Arabia", "Egypt", "SA", "EG"])
def test_a_saudi_or_egyptian_companys_opening_posts_with_cmp_046_installed(monkeypatch, country):
    f = _engine(monkeypatch, country)
    backend = posting_backend(monkeypatch, f)
    _apply(backend)
    assert f.thrown == []
    assert f.submitted == ["Sales Invoice", "Purchase Invoice", "Stock Reconciliation", "Journal Entry"]
    assert f.db.log.count("COMMIT") == 1 and f.db.log[-1] == "COMMIT"
    assert any(q.startswith("INSERT INTO `ce_import_batches`") for q in f.db.log)
    invoice = f.made[0]
    assert all(getattr(invoice, field, None) in (None, "") for field in facts.ANSWER_FIELDS)  # nothing filled


def test_without_the_before_submit_hook_the_uae_opening_would_post(monkeypatch):
    """The refusal above comes from CMP-046's hook through hooks.py, not from the stand-in."""
    events = dict(hooks.doc_events["Sales Invoice"])
    events.pop("before_submit")
    monkeypatch.setitem(hooks.doc_events, "Sales Invoice", events)
    f = _engine(monkeypatch, "United Arab Emirates")
    _apply(posting_backend(monkeypatch, f))
    assert f.thrown == [] and f.db.log[-1] == "COMMIT"
