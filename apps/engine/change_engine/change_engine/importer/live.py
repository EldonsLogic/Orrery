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


def _blank(value):
    """An empty engine value and a missing one are the same."""
    return None if value in (None, "") else value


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
        return self._one(f"SELECT docname, row_json FROM `{T}records` WHERE tenant_id=%s AND company=%s "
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
                    return row["docname"]
        raise ImportFailure("IMP-REFERENCE")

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
        except self.frappe.PermissionError:
            raise ImportFailure("IMP-AUTH", where=where) from None
        except self.frappe.DuplicateEntryError:
            raise ImportFailure("IMP-DUPLICATE", where=where) from None
        except Exception:
            raise ImportFailure("IMP-WRITE", where=where) from None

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
        if entity == "Account" and field == "account_name":
            return row.get("account_name") or row.get("account_number")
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
        if entity == "Item":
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
            if entity == "Account" and field == "account_name":
                moved = ((row.get("account_name") or row.get("account_number"))
                         != (previous.get("account_name") or previous.get("account_number")))
            else:
                moved = _blank(row.get(field)) != _blank(previous.get(field))
            if moved:
                changes[field] = self._value(company, entity, field, row, where)
        return changes

    def _hand_changed(self, company, entity, field, doc, new, previous, where) -> bool:
        """The books hold neither what the last import gave this field nor what this file gives it: changed by
        hand since. An earlier value that no longer resolves (a group deleted since) counts as changed."""
        now = _blank(doc.get(_engine_field(entity, field)))
        if now == _blank(new):
            return False
        try:
            return now != _blank(self._value(company, entity, field, previous, where))
        except ImportFailure:
            return True

    def _write_master(self, tenant_id, company, entity, key, row, where):
        known = self._record(tenant_id, company, entity, key)
        if known:  # an update of a master this importer made for this company, with its prior value audited
            previous = json.loads(known["row_json"])
            changes = self._changes(company, entity, row, previous, where)

            def update():
                doc = self.frappe.get_doc(DOCTYPES[entity], known["docname"])
                doc.check_permission("write")  # the caller's own rights before anything of the document is read
                # Item 4: the prior value for the audit is the engine document as read in this transaction.
                self._priors[(entity, key)] = _engine_prior(entity, doc)
                for field, new in changes.items():  # #967 M1: never overwrite a value set by hand, silently
                    if self._hand_changed(company, entity, field, doc, new, previous, where):
                        raise ImportFailure("IMP-HAND-CHANGED", where={**where, "field": field})
                if changes:
                    doc.update({_engine_field(entity, field): new for field, new in changes.items()})
                    doc.save()
                self._posts[(entity, key)] = _engine_prior(entity, doc)
                return doc.name
            name = self._engine_call(where, update)
            if changes:
                self._saved.append((DOCTYPES[entity], name))
            self._run(f"UPDATE `{T}records` SET row_json=%s WHERE tenant_id=%s AND company=%s AND entity=%s "
                      "AND key_sha=%s", (canonical(row), tenant_id, company, entity, key_sha(key)))
            return name
        values = self._master_values(company, entity, row, where)
        site_wide = SITE_WIDE.get(entity)
        if site_wide and row.get(site_wide) and self.frappe.db.exists(entity, {site_wide: row[site_wide]}):
            # Items and parties are site-wide in the engine (a party name gets a " - 1" twin, customer.py:129-136):
            # one this importer did not make for this company is refused, never duplicated or shared.
            raise ImportFailure("IMP-DUPLICATE", where={**where, "field": site_wide})
        name = self._engine_call(where, lambda: self.frappe.get_doc({"doctype": DOCTYPES[entity], **values}).insert().name)
        self._saved.append((DOCTYPES[entity], name))
        self._run(f"INSERT INTO `{T}records` VALUES (%s,%s,%s,%s,%s,%s,%s)",
                  (tenant_id, company, entity, key_sha(key), key, name, json.dumps(row, sort_keys=True,
                                                                                   ensure_ascii=False)))
        return name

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
            raise ImportFailure("IMP-REFERENCE", where={"list": "TrialBalance"})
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
