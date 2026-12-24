"""ERP-013 slice B: `ImportBackend` inside the engine site, all or nothing in one database transaction.

Masters become engine documents with the calling user's own rights; an opening posts through the engine's
own documents only (opening journal entry, opening sales and purchase invoices, opening stock
reconciliation): we never write a ledger, stock or payment-ledger row and never compute or repair a figure.
After posting and before the one commit, the ledger is read back per account and must equal the approved
trial balance, with the temporary opening account at zero; otherwise everything rolls back.

Switched off: `LIVE_POSTING_ALLOWED` stays False until slice C (bench evidence) is recorded and ADR-0039 is
Accepted. Until then the class can only be built for a bench run (`bench_evidence=True` on a dev or test
engine), and capabilities come only from the trusted test session, never from engine roles (ADR-0039).
Engine behaviour this relies on is cited in importer/README.md (pinned engine source, file and line).
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime
from logging.handlers import RotatingFileHandler

from ..tenant_id import is_valid_tenant_id
from .errors import ImportFailure
from .live_store import LIVE_POSTING_ALLOWED, T, LiveStateStore, key_sha  # noqa: F401 (the switch, read in live_store)
from .validation import KEYS, _key_value, _spelling, canonical

DOCTYPES = {"Customer": "Customer", "Supplier": "Supplier", "Item": "Item", "Warehouse": "Warehouse",
            "Account": "Account"}
# our field -> (engine field, engine document the value must name, where an empty value comes from)
FIELDS = {
    "Customer": {"customer_name": ("customer_name", None, None), "tax_id": ("tax_id", None, None),
                 "customer_type": ("customer_type", None, "Company"),
                 "customer_group": ("customer_group", "Customer Group", ("Selling Settings", "customer_group")),
                 "territory": ("territory", "Territory", ("Selling Settings", "territory"))},
    "Supplier": {"supplier_name": ("supplier_name", None, None), "tax_id": ("tax_id", None, None),
                 "supplier_type": ("supplier_type", None, "Company"),
                 "supplier_group": ("supplier_group", "Supplier Group", ("Buying Settings", "supplier_group"))},
    "Item": {"item_code": ("item_code", None, None), "item_name": ("item_name", None, None),
             "item_group": ("item_group", "Item Group", ("Stock Settings", "item_group")),
             "stock_uom": ("stock_uom", "UOM", ("Stock Settings", "stock_uom"))},
    "Warehouse": {"warehouse_name": ("warehouse_name", None, None)},
    "Account": {"account_number": ("account_number", None, None), "account_name": ("account_name", None, None)},
}
SITE_WIDE = {"Item": "item_code", "Customer": "customer_name", "Supplier": "supplier_name"}
ACCOUNT_TYPES = {"Receivable": "Receivable", "Payable": "Payable", "Stock": "Stock", "Other": ""}
DEFAULT_PARENT = {"Receivable": "default_receivable_account", "Payable": "default_payable_account",
                  "Stock": "default_inventory_account"}
UPDATABLE_PARENT = {"Account": ("parent_account",), "Warehouse": ("parent_warehouse",)}
# Without a value of its own the engine gives the name this field (#967 N1: item.py:206-207 for the item name).
FALLBACK = {("Account", "account_name"): "account_number", ("Item", "item_name"): "item_code"}
# #952 Low 4: free text the engine may store otherwise (tags taken out, spaces trimmed): compared after each save.
# Choice and link fields are left out: the engine keeps its own spelling of those (document.py:2567, :2600).
KEPT_AS_SENT = {"customer_name", "supplier_name", "tax_id", "item_code", "item_name", "warehouse_name",
                "account_number", "account_name"}
# #1024 Eldon M1: the engine document's `creation`, kept in `engine_json` under this key (never one of our fields,
# never in the audit). A rename keeps it (rename_doc.py moves links only); a new document of the same name has another.
CREATION = "_creation"
# #952 M3: the engine's own reason for a refusal, for the operator only, in a file of the site (never the database,
# which the rollback takes back, and never the owner's answer). One JSON line per refusal, rotated.
OPERATOR_LOG = "change_engine_import.log"
_OPERATOR_LOGS = {}


def operator_log(f):
    """The site's operator log (sites/<site>/logs/change_engine_import.log, 1 MB x 10 files)."""
    path = os.path.abspath(f.get_site_path("logs", OPERATOR_LOG))
    log = _OPERATOR_LOGS.get(path)
    if log is None:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        log = logging.getLogger(f"change_engine.importer.operator:{path}")
        log.setLevel(logging.INFO)
        log.propagate = False
        handler = RotatingFileHandler(path, maxBytes=1_000_000, backupCount=10, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        log.addHandler(handler)
        _OPERATOR_LOGS[path] = log
    return log


def _blank(value):
    """An empty engine value and a missing one are the same."""
    return None if value in (None, "") else value


def _stamp(value):
    """#1024 M1: a `creation` as one exact text to the microsecond, from the engine's string (`now()`) or a datetime
    read back; None when missing or unreadable (and None never matches)."""
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.strip())
        except ValueError:
            return None
    if isinstance(value, datetime) and value.tzinfo is None:
        return value.isoformat(sep=" ", timespec="microseconds")
    return None


def _kept_creation(record):
    """The `creation` we kept for this record of ours; None for a row stored without it (layout 1, or before #1024)."""
    try:
        return _stamp(json.loads(record["engine_json"]).get(CREATION)) if record.get("engine_json") else None
    except (TypeError, ValueError, AttributeError):
        return None


def _engine_field(entity, field):
    return FIELDS[entity][field][0] if field in FIELDS[entity] else field


def _engine_prior(entity, doc):
    """Our fields as the engine document holds them now: every field an update may write (FIELDS, account type,
    parents); the account type in our words, a parent as the engine names it."""
    prior = {field: doc.get(spec[0]) for field, spec in FIELDS[entity].items()}
    if entity == "Account":
        engine_type = doc.get("account_type") or ""
        prior["account_type"] = next((ours for ours, theirs in ACCOUNT_TYPES.items() if theirs == engine_type),
                                     engine_type)
        prior["parent_account"] = doc.get("parent_account")
    elif entity == "Warehouse":
        prior["parent_warehouse"] = doc.get("parent_warehouse")
    return prior


class FrappeImportBackend(LiveStateStore):
    """Runs inside a site request or bench script; `session` is trusted server configuration."""

    def __init__(self, session, *, bench_evidence: bool = False, frappe_module=None):
        self.refuse_when_off(bench_evidence)  # before the engine is imported
        if frappe_module is None:
            import frappe as frappe_module
        super().__init__(frappe_module, bench_evidence=bench_evidence)  # the switch is checked there (L2)
        self._session = session
        self._reset()

    def _reset(self):
        self._pending = {}  # lines held by a failed or finished transaction never reach the next one
        self._priors = {}  # (entity, key) -> the engine document's values just before our update (item 4)
        self._posts = {}  # (entity, key) -> the engine document's values just after our update (#967 M1)
        self._saved = []  # (doctype, name) saved in this transaction, for the search entries after the commit
        self._batch_id = None  # #952 M3: for the operator log (begin_batch)
        self._same_names = {}  # #952 M4: customer name -> business keys of one group the owner confirmed
        self._creations = {}  # #1024 M1: (entity, engine name) -> its `creation` as read (locked) in this transaction

    def begin_batch(self, batch_id, same_names):
        """Called by the engine before the writes of one batch (one file or one claim in parts)."""
        self._batch_id, self._same_names = batch_id, dict(same_names)

    # -- identity and reads ---------------------------------------------------------------------------
    def identity(self) -> dict:
        """The trusted session for the signed-in engine user only; a mismatch grants nothing."""
        try:
            session = self._session() if self._session else {}
            site_tenant = self.frappe.conf.get("tenant_id")
            # One site is one tenant (ERP-039): a session for another tenant, or a site without an id, gets nothing.
            if (not isinstance(session, dict) or session.get("user_id") != self.frappe.session.user
                    or not is_valid_tenant_id(site_tenant) or session.get("tenant_id") != site_tenant):
                return {}
            identity = dict(session)
            identity.setdefault("capabilities", [])  # engine roles are never mapped here (ADR-0039)
            return identity
        except Exception:
            raise ImportFailure("IMP-AUTH") from None

    def company_currency(self, tenant_id, company):
        return self.frappe.db.get_value("Company", company, "default_currency") or None

    def _record(self, tenant_id, company, entity, key):
        return self._one(f"SELECT docname, row_json, engine_json FROM `{T}records` WHERE tenant_id=%s AND company=%s "
                         "AND entity=%s AND key_sha=%s", (tenant_id, company, entity, key_sha(key)))

    def master(self, tenant_id, company, entity, key):
        """Our own folded key (Q-556), never the engine's name lookup, whose collation merges twins."""
        if entity not in DOCTYPES:
            raise ImportFailure("IMP-REFERENCE")
        row = self._record(tenant_id, company, entity, key)
        return json.loads(row["row_json"]) if row else None

    def _docname(self, tenant_id, company, target, value):
        """Engine name of the master a detail row names, spelled exactly (the importer already checked one)."""
        for field in KEYS[target]:
            row = self._record(tenant_id, company, target, canonical([field, _key_value(field, value)]))
            if row:
                if _spelling(field, json.loads(row["row_json"]).get(field, "")) == _spelling(field, value):
                    self._same_document(target, row, None)  # the caller adds list, row and field (`at`)
                    return row["docname"]
        raise ImportFailure("IMP-REFERENCE")

    def _creation_now(self, entity, docname):
        """The `creation` of the engine document named `docname`, read with a lock in our transaction (a plain read
        would use the snapshot and miss a replacement made meanwhile); None when there is no such document, or when
        the one found is written otherwise (#1024 N1: the books match names regardless of capitals, and a rename
        that changes only capitals is allowed, so the name read back must equal ours exactly)."""
        if (entity, docname) not in self._creations:
            rows = self.frappe.db.sql(f"SELECT creation, name FROM `tab{DOCTYPES[entity]}` WHERE name=%s"
                                      + (" FOR UPDATE" if self._depth else ""), (docname,))
            exact = len(rows) == 1 and rows[0][1] == docname
            self._creations[(entity, docname)] = _stamp(rows[0][0]) if exact else None
        return self._creations[(entity, docname)]

    def _same_document(self, entity, record, where):
        """#1024 M1: our record names the engine document we made, or the import is refused (renamed, deleted or
        replaced by a new document of the same name). A row kept without `creation` is refused the same way: which
        document is ours can no longer be told, and filling it in from today's document could approve the stranger."""
        kept = _kept_creation(record)
        if kept is None or self._creation_now(entity, record["docname"]) != kept:
            raise ImportFailure("IMP-RECORD-CHANGED", where=where)

    # -- masters ----------------------------------------------------------------------------------
    def _engine_call(self, where, fn):
        """An engine refusal becomes ours, with list and row; never an engine name or a value.

        B2 item 3: the engine's refusals carry no row or field we could trust (only its own message text, which
        is never parsed or shown), so the refusal says which of the two it cannot name instead of guessing.
        """
        where = {**where, "not_named": ["field"] if "rows" in where else ["rows", "field"]}
        try:
            return fn()
        except ImportFailure:
            raise
        except Exception as exc:
            self._tell_operator(where, exc)
            if isinstance(exc, self.frappe.PermissionError):
                raise ImportFailure("IMP-AUTH", where=where) from None
            if isinstance(exc, self.frappe.DuplicateEntryError):
                raise ImportFailure("IMP-DUPLICATE", where=where) from None
            if self._busy(exc):  # #967 Eldon Low 5: a lock wait or an edit in the same seconds
                raise ImportFailure("IMP-BUSY", where={k: v for k, v in where.items() if k != "not_named"}) from None
            raise ImportFailure("IMP-WRITE", where=where) from None

    def record_failure(self, tenant_id, batch_id, plan_hash, code, *, user_id):
        """#1024 (Eldon's addition to IMP-BUSY): a failure row that waited for the lock is lost; the operator log says so.
        #1024 N3: after IMP-BUSY no failure row is tried (it would wait for the same lock again); the line goes to the
        operator log instead."""
        if code == "IMP-BUSY":  # #1045 L3: the line names who tried (the user id only), as the row would have
            self._tell_operator({}, ImportFailure(code), batch=batch_id, said="busy: failure row not tried",
                                user=user_id)
            return
        try:
            super().record_failure(tenant_id, batch_id, plan_hash, code, user_id=user_id)
        except ImportFailure as exc:
            if exc.code == "IMP-BUSY":
                self._tell_operator({}, exc, batch=batch_id, said=f"failure row not written ({code})", user=user_id)
            raise

    def _tell_operator(self, where, exc, *, batch=None, said=None, user=None):
        """#952 M3: batch, list, rows and the engine's own error, one escaped line (no forged lines); never fails.

        The error text can hold names from the file; whole rows, tokens and tax numbers are never added here.
        `user` (a lost failure row only, #1045 L3): the user id the row would have held, nothing else."""
        try:
            said = said or str(exc) or " ".join(
                str(m) for m in (getattr(self.frappe.local, "message_log", None) or [])[-3:])
            line = {"batch": batch or self._batch_id, "list": where.get("list"), "rows": where.get("rows"),
                    "error": type(exc).__name__, "text": said[:2000]}
            if user is not None:
                line["user"] = str(user)
            operator_log(self.frappe).info(json.dumps(line, ensure_ascii=True, sort_keys=True))
        except Exception:
            pass

    def _link(self, entity, field, value, where):
        engine_field, doctype, default = FIELDS[entity][field]
        if value in (None, "") and isinstance(default, tuple):
            value = self.frappe.db.get_single_value(*default)
        elif value in (None, ""):
            value = default
        if doctype and (not value or not self.frappe.db.exists(doctype, value)):
            raise ImportFailure("IMP-REFERENCE", where={**where, "field": field})
        return engine_field, value

    def _group_account(self, company, row, where):
        given = row.get("parent_account")
        if given:
            names = self.frappe.db.sql("SELECT name FROM `tabAccount` WHERE company=%s AND is_group=1 AND "
                                       "(account_name=%s OR account_number=%s)", (company, given, given))
            if len(names) != 1:
                raise ImportFailure("IMP-REFERENCE", where={**where, "field": "parent_account"})
            return names[0][0]
        default = DEFAULT_PARENT.get(row.get("account_type"))
        leaf = default and self.frappe.db.get_value("Company", company, default)
        parent = leaf and self.frappe.db.get_value("Account", leaf, "parent_account")
        if not parent:
            raise ImportFailure("IMP-REFERENCE", where={**where, "field": "parent_account"})
        return parent

    def _value(self, company, entity, field, row, where):
        """The engine value an import of `row` gives `field` (our name), resolved now."""
        if (entity, field) in FALLBACK:
            return row.get(field) or row.get(FALLBACK[entity, field])
        if entity == "Account" and field == "parent_account":
            return self._group_account(company, row, where)
        if entity == "Warehouse" and field == "parent_warehouse":
            if not row.get(field):
                return None
            parent = self.frappe.db.sql("SELECT name FROM `tabWarehouse` WHERE company=%s AND is_group=1 AND "
                                        "warehouse_name=%s", (company, row[field]))
            if len(parent) != 1:
                raise ImportFailure("IMP-REFERENCE", where={**where, "field": field})
            return parent[0][0]
        return self._link(entity, field, row.get(field), where)[1]

    def _master_values(self, company, entity, row, where):
        """Engine values for a new master; the type, stock flag and company are set here only (M2)."""
        values = {}
        for field, (engine_field, _, default) in FIELDS[entity].items():
            if field in row or isinstance(default, (tuple, str)):
                values[engine_field] = self._value(company, entity, field, row, where)
        if entity == "Customer" and row.get("customer_code"):
            values["customer_details"] = row["customer_code"]  # #967 Eldon 15: our code on the customer card
        elif entity == "Item":
            values["is_stock_item"] = 1
        elif entity == "Warehouse":
            values["company"] = company
            if row.get("parent_warehouse"):
                values["parent_warehouse"] = self._value(company, entity, "parent_warehouse", row, where)
        elif entity == "Account":
            values.update(company=company, account_type=ACCOUNT_TYPES[row["account_type"]],
                          parent_account=self._value(company, entity, "parent_account", row, where),
                          account_name=self._value(company, entity, "account_name", row, where))
        return values

    def _changes(self, company, entity, row, previous, where):
        """#967 M1: an update writes only what this file changes against the last import (`previous`, our stored
        row), a cleared field included (its default, or none); a field it repeats is never written again."""
        changes = {}
        for field in (*FIELDS[entity], *UPDATABLE_PARENT.get(entity, ())):
            if (entity, field) in FALLBACK:
                moved = (row.get(field) or row.get(FALLBACK[entity, field])) != (
                    previous.get(field) or previous.get(FALLBACK[entity, field]))
            else:
                moved = _blank(row.get(field)) != _blank(previous.get(field))
            if moved:
                changes[field] = self._value(company, entity, field, row, where)
        return changes

    def _hand_changed(self, company, entity, field, doc, new, previous, kept, where) -> bool:
        """The books hold neither what they held after our last write of this field (`kept`, #967 Eldon M2: the
        engine's own spelling and the values it fills in are never "by hand") nor what this file gives it.
        Without `kept`: what the last import gave it; an earlier value that no longer resolves counts as changed."""
        now = _blank(doc.get(_engine_field(entity, field)))
        if now == _blank(new):
            return False
        if kept is not None and field in kept:
            return now != _blank(kept[field])
        try:
            return now != _blank(self._value(company, entity, field, previous, where))
        except ImportFailure:
            return True

    def _equal_names(self, tenant_id, company, entity, key, row, where, own=None):
        """Items and parties are site-wide in the engine: another record holding this name (an item: this code) is
        refused, never duplicated or shared; a supplier always (supplier.py:108-111, its name is the supplier name).
        #952 M4 (Q-556, both founders): a customer is let in when this row and every customer holding the name are
        our own records of one group of equal names that the owner confirmed in this batch (`begin_batch`). Exact
        names only: a name equal only in capitals stays refused. #967 Eldon M4: a rename by file is checked too."""
        field = SITE_WIDE.get(entity)
        value = row.get(field) if field else None
        if not value:
            return
        holders = {(r[0], _stamp(r[1])) for r in self.frappe.db.sql(
            f"SELECT name, creation FROM `tab{entity}` WHERE `{field}`=%s", (value,)) if r[0] != own}
        if not holders:
            return
        keys = self._same_names.get(value, ()) if entity == "Customer" else ()
        # #1024 M1: a holder is ours only if name and `creation` both match a record of ours (a new "Alpha" is not)
        ours = {(r["docname"], c) for k in keys if (r := self._record(tenant_id, company, entity, k))
                and (c := _kept_creation(r)) is not None}
        if key not in keys or not holders <= ours:
            # #1045 L2: a holder with the `creation` of a record of ours and our name in other capitals is our document
            # renamed in capitals only: the reason is the changed record, not a twin. Either way nothing is booked.
            if any(c == mine and n != docname and n.casefold() == docname.casefold()
                   for n, c in holders for docname, mine in ours):
                raise ImportFailure("IMP-RECORD-CHANGED", where={**where, "field": field})
            raise ImportFailure("IMP-DUPLICATE", where={**where, "field": field})

    @staticmethod
    def _kept_as_sent(entity, doc, values, where):
        """#952 Low 4: free text the engine stored otherwise than sent (tags taken out, spaces trimmed) is refused."""
        for field, (engine_field, _, _) in FIELDS[entity].items():
            if (field in KEPT_AS_SENT and engine_field in values
                    and _blank(doc.get(engine_field)) != _blank(values[engine_field])):
                raise ImportFailure("IMP-STORED-DIFFERENT", where={**where, "field": field})

    def _write_master(self, tenant_id, company, entity, key, row, where):
        known = self._record(tenant_id, company, entity, key)
        if known:  # an update of a master this importer made for this company, with its prior value audited
            previous = json.loads(known["row_json"])
            kept = json.loads(known["engine_json"]) if known.get("engine_json") else None
            changes = self._changes(company, entity, row, previous, where)

            named = {**where, "field": next((f for f in KEYS[entity] if row.get(f)), KEYS[entity][0])}

            def update():
                try:
                    doc = self.frappe.get_doc(DOCTYPES[entity], known["docname"])
                except getattr(self.frappe, "DoesNotExistError", ()):
                    raise ImportFailure("IMP-RECORD-CHANGED", where=named) from None  # #1024 M1: renamed or deleted
                doc.check_permission("write")  # the caller's own rights before anything of the document is read
                self._same_document(entity, known, named)  # #1024 M1: still the document we made
                # Item 4: the prior value for the audit is the engine document as read in this transaction.
                self._priors[(entity, key)] = _engine_prior(entity, doc)
                for field, new in changes.items():  # #967 M1: never overwrite a value set by hand, silently
                    if self._hand_changed(company, entity, field, doc, new, previous, kept, where):
                        raise ImportFailure("IMP-HAND-CHANGED", where={**where, "field": field})
                if SITE_WIDE.get(entity) in changes:  # #967 Eldon M4: a rename by file onto a name already held
                    self._equal_names(tenant_id, company, entity, key, row, where, own=doc.name)
                if changes:
                    written = {_engine_field(entity, field): new for field, new in changes.items()}
                    doc.update(written)
                    doc.save()
                    self._kept_as_sent(entity, doc, written, where)
                self._posts[(entity, key)] = _engine_prior(entity, doc)
                return doc.name
            name = self._engine_call(where, update)
            if changes:
                self._saved.append((DOCTYPES[entity], name))
            post = self._posts[(entity, key)]  # #967 Eldon M2: renewed only for the fields written now
            kept = {**(kept or {}), **{field: post[field] for field in changes}}
            self._run(f"UPDATE `{T}records` SET row_json=%s, engine_json=%s WHERE tenant_id=%s AND company=%s "
                      "AND entity=%s AND key_sha=%s",
                      (canonical(row), canonical(kept), tenant_id, company, entity, key_sha(key)))
            return name
        values = self._master_values(company, entity, row, where)
        self._equal_names(tenant_id, company, entity, key, row, where)

        def insert():
            doc = self.frappe.get_doc({"doctype": DOCTYPES[entity], **values}).insert()
            self._kept_as_sent(entity, doc, values, where)
            return doc
        doc = self._engine_call(where, insert)
        created = self._creation_now(entity, doc.name)  # #1024 M1: read back as stored, so later reads compare equal
        if created is None:
            raise ImportFailure("IMP-WRITE", where=where)
        self._saved.append((DOCTYPES[entity], doc.name))
        self._run(f"INSERT INTO `{T}records` VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                  (tenant_id, company, entity, key_sha(key), key, doc.name,
                   json.dumps(row, sort_keys=True, ensure_ascii=False),
                   canonical({**_engine_prior(entity, doc), CREATION: created})))
        return doc.name

    def write(self, tenant_id, company, entity, key, row):
        """Masters at once (details link to them); opening lines are held until commit_batch posts them."""
        counts = self._pending.setdefault("_count", {})
        counts[entity] = counts.get(entity, 0) + 1
        where = {"list": entity, "rows": [counts[entity]]}
        if entity in DOCTYPES:
            self._write_master(tenant_id, company, entity, key, row, where)
        else:
            self._pending.setdefault(entity, []).append((counts[entity], row))

    # -- the opening ----------------------------------------------------------------------------
    def commit_batch(self, plan, plan_hash, user_id):
        try:
            vouchers = self._post_opening(plan) if any(k != "_count" for k in self._pending) else []
            self._journal_rows(plan, plan_hash, user_id, vouchers)
        finally:
            self._pending = {}

    def _temporary_account(self, company):
        names = self.frappe.get_all("Account", filters={"company": company, "account_type": "Temporary",
                                                        "is_group": 0}, pluck="name")
        if len(names) != 1:
            raise ImportFailure("IMP-TEMPORARY-ACCOUNT", where={"list": "TrialBalance"})  # #967 Eldon Low 2
        return names[0]

    def _post_opening(self, plan):
        from .live_post import post_opening
        return post_opening(self, plan, self._pending)

    def _audit_before(self, change):
        """Item 4: for an update, the engine document's values before our write (same transaction) over our record.

        Fields the engine holds for us (FIELDS) come from the engine; our own keys (codes, parent names) from
        our record. A master made in this batch has no prior value (None)."""
        prior = self._priors.get((change["entity"], change["key"]))
        if change["before"] is None or prior is None:
            return change["before"]
        return {**change["before"], **prior}

    def _audit_after(self, change):
        """#967 M1: a field this file did not write keeps the engine's value, so the audit says what the books hold."""
        post = self._posts.get((change["entity"], change["key"]))
        if change["before"] is None or post is None:
            return change["after"]
        return {**change["after"], **post}

    def _after_commit(self):
        """Item 5: the search entries of what this commit saved, queued only now (best effort, never money)."""
        for doctype, name in self._saved:
            try:
                self._search_entry(self.frappe.get_doc(doctype, name))
            except Exception:
                return  # the books are committed; the engine's own search rebuild covers the rest

    @staticmethod
    def _search_entry(doc):
        from frappe.utils.global_search import update_global_search

        update_global_search(doc)

    def _before_commit(self):
        """No background job is left to start after the commit (queued with enqueue_after_commit)."""
        for fn in list(getattr(self.frappe.db.after_commit, "_functions", ())):
            if getattr(fn, "__qualname__", "").endswith("enqueue.<locals>.enqueue_call"):  # background_jobs.py:155
                raise ImportFailure("IMP-RECOVERY")
