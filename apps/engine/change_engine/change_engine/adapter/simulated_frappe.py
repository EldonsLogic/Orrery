"""In-process Frappe Framework + MariaDB runtime simulator for offline ERP-012 tests & CI conformance.

Models site-isolated databases, information_schema.COLUMNS, tabCustom Field, tabProperty Setter,
tabChange Engine Audit, tabChange Engine Blueprint State, tabUser, tabEmail Queue, tabWorkflow,
tabReport, DocPerm / permlevel enforcement in frappe.get_list, and MariaDB GET_LOCK / RELEASE_LOCK.

Used ONLY when explicitly requested via simulated factories (e.g. ``make_frappe_adapter(simulated=True)``
or ``make_frappe_harness()`` in CI). Production ``FrappeRuntimeBackend`` fails closed if real ``frappe``
is absent.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from types import SimpleNamespace
from typing import Any


class SimulatedPermissionError(PermissionError):
    """Equivalent to frappe.PermissionError for T36 and DocPerm checks."""


class SimulatedIncorrectSitePath(RuntimeError):
    """Equivalent to frappe.IncorrectSitePath: the site has no folder, so it does not exist (ERP-022)."""


class SimulatedUnknownColumn(RuntimeError):
    """Equivalent to the database's error 1054 (unknown column): the engine refuses a read that names a column its table
    does not have (ERP-008 S2, B1 of review 6567903311 on #1207)."""


# ERP-008 S2: the columns of the engine's two permission-rule tables at the pinned version (frappe v15.131.0, commit
# 60bcacf2d515f87b31365c9c236740c1d9d938bb, frappe/core/doctype/custom_docperm/custom_docperm.json and
# frappe/core/doctype/docperm/docperm.json: their fields plus the standard columns of a child table). A read of any other
# column is refused, as the engine refuses it. Other tables are not checked (their rows here hold only what tests seed).
_RULE_TABLE_COLUMNS = frozenset({
    "name", "creation", "modified", "modified_by", "owner", "docstatus", "idx", "parent", "parentfield", "parenttype",
    "role", "if_owner", "permlevel", "read", "write", "create", "delete", "submit", "cancel", "amend", "report", "export",
    "import", "share", "print", "email", "select",
})
ENGINE_TABLE_COLUMNS = {"Custom DocPerm": _RULE_TABLE_COLUMNS, "DocPerm": _RULE_TABLE_COLUMNS}


class SimulatedColumnDesc(dict):
    def __init__(self, name: str, type: str, default: Any = None, index: int = 0, unique: int = 0) -> None:
        super().__init__(name=name, type=type, default=default, index=int(bool(index)), unique=int(bool(unique)))

    def __getattr__(self, item: str) -> Any:
        try:
            return self[item]
        except KeyError as exc:
            raise AttributeError(item) from exc


def _std_columns() -> list[SimulatedColumnDesc]:
    return [
        SimulatedColumnDesc("name", "varchar(140)"),
        SimulatedColumnDesc("creation", "datetime(6)"),
        SimulatedColumnDesc("modified", "datetime(6)"),
        SimulatedColumnDesc("modified_by", "varchar(140)"),
        SimulatedColumnDesc("owner", "varchar(140)"),
        SimulatedColumnDesc("docstatus", "int(1)", default="0"),
        SimulatedColumnDesc("idx", "int(8)", default="0"),
    ]


_CORE_DOCTYPES: dict[str, dict[str, Any]] = {
    "Customer": {
        "issingle": 0,
        "fields": [
            {"fieldname": "customer_name", "fieldtype": "Data", "permlevel": 0},
            {"fieldname": "customer_type", "fieldtype": "Select", "permlevel": 0},
            {"fieldname": "tax_id", "fieldtype": "Data", "permlevel": 0},
        ],
        "perms": {
            "System Manager": {"read": 1, "write": 1, "create": 1},
            "owner": {"read": 1, "write": 1, "create": 1},
            "Sales User": {"read": 1, "write": 1, "create": 1},
            "sales_rep": {"read": 1, "write": 1, "create": 1},
            "accountant": {"read": 1, "write": 1},
        },
    },
    "Item": {
        "issingle": 0,
        "fields": [
            {"fieldname": "item_code", "fieldtype": "Data", "permlevel": 0, "unique": 1},
            {"fieldname": "item_name", "fieldtype": "Data", "permlevel": 0},
            {"fieldname": "stock_uom", "fieldtype": "Link", "permlevel": 0},
            {"fieldname": "valuation_rate", "fieldtype": "Currency", "permlevel": 0},
            {"fieldname": "standard_rate", "fieldtype": "Currency", "permlevel": 0},
        ],
        "perms": {
            "System Manager": {"read": 1, "write": 1, "create": 1},
            "owner": {"read": 1, "write": 1, "create": 1},
            "Sales User": {"read": 1},
            "sales_rep": {"read": 1},
            "warehouse_keeper": {"read": 1},
            "Stock User": {"read": 1, "write": 1, "create": 1},
        },
    },
    "Sales Order": {
        "issingle": 0,
        "fields": [
            {"fieldname": "customer", "fieldtype": "Link", "permlevel": 0},
            {"fieldname": "transaction_date", "fieldtype": "Date", "permlevel": 0},
            {"fieldname": "grand_total", "fieldtype": "Currency", "permlevel": 0},
            {"fieldname": "workflow_state", "fieldtype": "Link", "permlevel": 0},
        ],
        "perms": {
            "System Manager": {"read": 1, "write": 1, "create": 1, "submit": 1},
            "owner": {"read": 1, "write": 1, "create": 1, "submit": 1},
            "Sales User": {"read": 1, "write": 1, "create": 1},
            "sales_rep": {"read": 1, "write": 1, "create": 1, "submit": 1},
        },
    },
    "Sales Order Item": {
        "issingle": 0,
        "fields": [{"fieldname": "item_code", "fieldtype": "Link", "permlevel": 0}, {"fieldname": "qty", "fieldtype": "Float", "permlevel": 0}],
        "perms": {"System Manager": {"read": 1, "write": 1, "create": 1}},
    },
    "Sales Invoice": {
        "issingle": 0,
        "fields": [
            {"fieldname": "customer", "fieldtype": "Link", "permlevel": 0},
            {"fieldname": "posting_date", "fieldtype": "Date", "permlevel": 0},
            {"fieldname": "grand_total", "fieldtype": "Currency", "permlevel": 0},
            {"fieldname": "outstanding_amount", "fieldtype": "Currency", "permlevel": 0},
        ],
        "perms": {
            "System Manager": {"read": 1, "write": 1, "create": 1, "submit": 1},
            "owner": {"read": 1, "write": 1, "create": 1, "submit": 1},
            "accountant": {"read": 1, "write": 1, "create": 1, "submit": 1},
            "Accounts User": {"read": 1, "write": 1, "create": 1, "submit": 1},
        },
    },
    "Sales Invoice Item": {
        "issingle": 0,
        "fields": [{"fieldname": "item_code", "fieldtype": "Link", "permlevel": 0}],
        "perms": {"System Manager": {"read": 1, "write": 1, "create": 1}},
    },
    "GL Entry": {
        "issingle": 0,
        "fields": [
            {"fieldname": "account", "fieldtype": "Link", "permlevel": 0},
            {"fieldname": "debit", "fieldtype": "Currency", "permlevel": 0},
            {"fieldname": "credit", "fieldtype": "Currency", "permlevel": 0},
        ],
        "perms": {"System Manager": {"read": 1}},
    },
    "Warehouse": {"issingle": 0, "fields": [{"fieldname": "warehouse_name", "fieldtype": "Data", "permlevel": 0}], "perms": {"System Manager": {"read": 1, "write": 1, "create": 1}}},
    "Company": {"issingle": 0, "fields": [{"fieldname": "company_name", "fieldtype": "Data", "permlevel": 0}, {"fieldname": "country", "fieldtype": "Link", "permlevel": 0}, {"fieldname": "default_currency", "fieldtype": "Link", "permlevel": 0}, {"fieldname": "tax_id", "fieldtype": "Data", "permlevel": 0}], "perms": {"System Manager": {"read": 1, "write": 1, "create": 1}}},
    "Stock Settings": {"issingle": 1, "fields": [{"fieldname": "valuation_method", "fieldtype": "Select", "permlevel": 0}, {"fieldname": "allow_negative_stock", "fieldtype": "Check", "permlevel": 0}], "perms": {"System Manager": {"read": 1, "write": 1}}},
    "System Settings": {"issingle": 1, "fields": [{"fieldname": "rounding_method", "fieldtype": "Select", "permlevel": 0}, {"fieldname": "language", "fieldtype": "Link", "permlevel": 0}, {"fieldname": "time_zone", "fieldtype": "Select", "permlevel": 0}, {"fieldname": "country", "fieldtype": "Link", "permlevel": 0}], "perms": {"System Manager": {"read": 1, "write": 1}}},
    "Accounts Settings": {"issingle": 1, "fields": [{"fieldname": "enable_immutable_ledger", "fieldtype": "Check", "permlevel": 0}], "perms": {"System Manager": {"read": 1, "write": 1}}},
    "Role": {"issingle": 0, "fields": [{"fieldname": "role_name", "fieldtype": "Data", "permlevel": 0}, {"fieldname": "disabled", "fieldtype": "Check", "permlevel": 0}], "perms": {"System Manager": {"read": 1, "write": 1, "create": 1}}},
    "User": {"issingle": 0, "fields": [{"fieldname": "email", "fieldtype": "Data", "permlevel": 0}, {"fieldname": "enabled", "fieldtype": "Check", "permlevel": 0}], "perms": {"System Manager": {"read": 1, "write": 1, "create": 1}}},
    "Custom Field": {"issingle": 0, "fields": [{"fieldname": "dt", "fieldtype": "Link", "permlevel": 0}, {"fieldname": "fieldname", "fieldtype": "Data", "permlevel": 0}], "perms": {"System Manager": {"read": 1, "write": 1, "create": 1}}},
    "Property Setter": {"issingle": 0, "fields": [{"fieldname": "doc_type", "fieldtype": "Link", "permlevel": 0}, {"fieldname": "field_name", "fieldtype": "Data", "permlevel": 0}, {"fieldname": "property", "fieldtype": "Data", "permlevel": 0}, {"fieldname": "value", "fieldtype": "Text", "permlevel": 0}], "perms": {"System Manager": {"read": 1, "write": 1, "create": 1}}},
    "Workflow": {"issingle": 0, "fields": [{"fieldname": "workflow_name", "fieldtype": "Data", "permlevel": 0}, {"fieldname": "document_type", "fieldtype": "Link", "permlevel": 0}, {"fieldname": "is_active", "fieldtype": "Check", "permlevel": 0}], "perms": {"System Manager": {"read": 1, "write": 1, "create": 1}}},
    "Workflow State": {"issingle": 0, "fields": [{"fieldname": "workflow_state_name", "fieldtype": "Data", "permlevel": 0}, {"fieldname": "style", "fieldtype": "Data", "permlevel": 0}], "perms": {"System Manager": {"read": 1, "write": 1, "create": 1}}},
    "Workflow Action Master": {"issingle": 0, "fields": [{"fieldname": "workflow_action_name", "fieldtype": "Data", "permlevel": 0}], "perms": {"System Manager": {"read": 1, "write": 1, "create": 1}}},
    "Report": {"issingle": 0, "fields": [{"fieldname": "report_name", "fieldtype": "Data", "permlevel": 0}, {"fieldname": "ref_doctype", "fieldtype": "Link", "permlevel": 0}, {"fieldname": "disabled", "fieldtype": "Check", "permlevel": 0}], "perms": {"System Manager": {"read": 1, "write": 1, "create": 1}}},
    "ToDo": {"issingle": 0, "fields": [{"fieldname": "description", "fieldtype": "Text", "permlevel": 0}], "perms": {"System Manager": {"read": 1, "write": 1, "create": 1}}},
    "Note": {"issingle": 0, "fields": [{"fieldname": "title", "fieldtype": "Data", "permlevel": 0}], "perms": {"System Manager": {"read": 1, "write": 1, "create": 1}}},
}

# BPL-031: built-in document types the mapping contract names (golden path and purchasing); entity.add adds fields to
# them and never creates them, so a simulated site must hold them like a real one.
for _builtin in ("Delivery Note", "Delivery Note Item", "Supplier", "Price List", "Item Price", "Purchase Order",
                 "Purchase Order Item", "Purchase Receipt", "Purchase Receipt Item", "Purchase Invoice", "Purchase Invoice Item"):
    _CORE_DOCTYPES.setdefault(_builtin, {"issingle": 0, "fields": [], "perms": {"System Manager": {"read": 1, "write": 1, "create": 1}}})

# ERP-030: the sales documents carry the engine's discount basis with its shipped default.
for _selling in ("Quotation", "Sales Order", "Delivery Note", "Sales Invoice"):
    _CORE_DOCTYPES.setdefault(_selling, {"issingle": 0, "fields": [], "perms": {"System Manager": {"read": 1, "write": 1, "create": 1}}})
    _CORE_DOCTYPES[_selling]["fields"].append(
        {"fieldname": "apply_discount_on", "fieldtype": "Select", "permlevel": 0, "default": "Grand Total",
         "options": "\nGrand Total\nNet Total"})

# BPL-068: the line types are child (table) types on the engine (istable=1, shipped ERPNext JSON); meta carries the flag.
for _child in ("Sales Order Item", "Sales Invoice Item", "Delivery Note Item", "Purchase Order Item", "Purchase Receipt Item",
               "Purchase Invoice Item"):
    _CORE_DOCTYPES[_child]["istable"] = 1

_FIELDTYPE_TO_SQL = {
    "Data": "varchar(140)",
    "Small Text": "text",
    "Text": "text",
    "Int": "int(11)",
    "Float": "decimal(21,9)",
    "Currency": "decimal(21,9)",
    "Percent": "decimal(21,9)",
    "Check": "int(1)",
    "Date": "date",
    "Datetime": "datetime(6)",
    "Select": "varchar(140)",
    "Link": "varchar(140)",
    "Phone": "varchar(140)",
}


class SimulatedDocument:
    """Simulated Frappe Document with insert/save/update/as_dict."""

    def __init__(self, site_db: "SimulatedSiteDB", data: dict[str, Any], is_new: bool = False) -> None:
        object.__setattr__(self, "_site_db", site_db)
        object.__setattr__(self, "_data", copy.deepcopy(data))
        object.__setattr__(self, "_is_new", is_new)

    def __getattr__(self, item: str) -> Any:
        data = object.__getattribute__(self, "_data")
        if item in data:
            return data[item]
        return None

    def __setattr__(self, item: str, value: Any) -> None:
        data = object.__getattribute__(self, "_data")
        data[item] = value

    def update(self, values: dict[str, Any]) -> None:
        data = object.__getattribute__(self, "_data")
        data.update(copy.deepcopy(values))

    def as_dict(self) -> dict[str, Any]:
        return copy.deepcopy(object.__getattribute__(self, "_data"))

    def insert(self, ignore_permissions: bool = False) -> "SimulatedDocument":
        site_db: SimulatedSiteDB = object.__getattribute__(self, "_site_db")
        data: dict[str, Any] = object.__getattribute__(self, "_data")
        if not ignore_permissions:
            site_db.runtime.require_perm(data["doctype"], "create")
        site_db.upsert_doc(data, is_insert=True)
        object.__setattr__(self, "_is_new", False)
        return self

    def save(self, ignore_permissions: bool = False) -> "SimulatedDocument":
        site_db: SimulatedSiteDB = object.__getattribute__(self, "_site_db")
        data: dict[str, Any] = object.__getattribute__(self, "_data")
        if not ignore_permissions:
            site_db.runtime.require_perm(data["doctype"], "write")
        site_db.upsert_doc(data, is_insert=False)
        object.__setattr__(self, "_is_new", False)
        return self


class SimulatedSiteDB:
    """Isolated per-tenant database state modeling MariaDB + Frappe metadata."""

    def __init__(self, site_name: str, runtime: "SimulatedFrappeRuntime") -> None:
        self.site_name = site_name
        self.runtime = runtime
        self.locks: set[str] = set()
        self.lock_wait_timeout: int = 5
        self.ddl_statements: list[str] = []
        self.doctype_meta: dict[str, dict[str, Any]] = copy.deepcopy(_CORE_DOCTYPES)
        self.table_columns: dict[str, list[SimulatedColumnDesc]] = {}
        self.rows: dict[str, dict[str, dict[str, Any]]] = {}
        self.singles: dict[str, dict[str, Any]] = {
            "Stock Settings": {"valuation_method": "FIFO", "allow_negative_stock": 0},
            "System Settings": {"rounding_method": "Banker's Rounding (legacy)", "language": "en", "time_zone": "UTC", "country": "United States"},
            "Accounts Settings": {"enable_immutable_ledger": 0},
        }
        self.auth_table: dict[str, str] = {}
        self.email_queue: list[dict[str, Any]] = []
        self.cleared_caches: list[str] = []
        self._ticks = 0
        self.db_utc_offset_seconds = 0  # the database session's time zone offset (`NOW()` minus `UTC_TIMESTAMP()`)
        self._init_core_tables()

    def now(self) -> datetime:
        """The database's `NOW(6)`: one clock in UTC, strictly increasing, one second a reading, shown in the database
        session's time zone (`db_utc_offset_seconds`). BPL-033 fix round 1."""
        self._ticks += 1
        return datetime(2026, 1, 1) + timedelta(seconds=self._ticks + int(self.db_utc_offset_seconds or 0))

    def site_now(self) -> datetime:
        """The engine's own clock for `creation`: the same reading shown in the site's time zone (System Settings), as
        the engine stamps it, with microseconds (DATETIME(6), fix round 2)."""
        utc = self.now() - timedelta(seconds=int(self.db_utc_offset_seconds or 0)) + timedelta(microseconds=self._ticks)
        zone = ZoneInfo(self.singles["System Settings"].get("time_zone") or "UTC")
        return utc.replace(tzinfo=timezone.utc).astimezone(zone).replace(tzinfo=None)

    def _init_core_tables(self) -> None:
        for dt, spec in self.doctype_meta.items():
            if spec.get("issingle"):
                continue
            tbl = f"tab{dt}"
            cols = _std_columns()
            for f in spec.get("fields", []):
                ftype = _FIELDTYPE_TO_SQL.get(f["fieldtype"], "varchar(140)")
                cols.append(SimulatedColumnDesc(f["fieldname"], ftype, default=f.get("default")))
            self.table_columns[tbl] = cols
            self.rows.setdefault(tbl, {})
        for extra_tbl in (
            "tabDocType",
            "tabCustom Field",
            "tabProperty Setter",
            "tabWorkflow",
            "tabWorkflow State",
            "tabWorkflow Action Master",
            "tabReport",
            "tabRole",
            "tabUser",
            "tabEmail Queue",
            "tabChange Engine Audit",
            "tabChange Engine Blueprint State",
            "tabChange Engine Policy",
            "tabChange Engine Policy Audit",
        ):
            self.table_columns.setdefault(extra_tbl, _std_columns())
            self.rows.setdefault(extra_tbl, {})

    def _table_name(self, doctype: str) -> str:
        return doctype if doctype.startswith("tab") else f"tab{doctype}"

    def _doc_name(self, doctype: str, data: dict[str, Any]) -> str:
        if data.get("name"):
            return str(data["name"])
        if doctype == "Custom Field":
            return f"{data['dt']}-{data['fieldname']}"
        if doctype == "Property Setter":
            return f"{data['doc_type']}-{data.get('field_name') or 'main'}-{data['property']}"  # the engine's autoname
        if doctype == "User":
            return str(data.get("email") or data.get("name"))
        if doctype == "Role":
            return str(data.get("role_name") or data.get("name"))
        if doctype == "Workflow":
            return str(data.get("workflow_name") or data.get("name"))
        if doctype == "Workflow State":
            return str(data.get("workflow_state_name") or data.get("name"))
        if doctype == "Workflow Action Master":
            return str(data.get("workflow_action_name") or data.get("name"))
        if doctype == "Report":
            return str(data.get("report_name") or data.get("name"))
        if doctype == "Company":
            return str(data.get("company_name") or data.get("name") or "Company")
        if doctype == "Warehouse":
            return str(data.get("warehouse_name") or data.get("name") or "Warehouse")
        if doctype == "DocType":
            return str(data.get("name"))
        return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:12]

    def upsert_doc(self, data: dict[str, Any], is_insert: bool) -> dict[str, Any]:
        dt = data["doctype"]
        if dt in self.singles:
            rec = self.singles[dt]
            for k, v in data.items():
                if k != "doctype":
                    rec[k] = v
            return copy.deepcopy(rec)

        name = self._doc_name(dt, data)
        tbl = f"tab{dt}"
        self.rows.setdefault(tbl, {})
        if dt == "Report":
            # BPL-033: the store's primary key compares by its collation; another spelling of a stored report is it
            stored = stored_report_name(self.rows[tbl], name)
            if stored is not None and stored != name:
                if is_insert:
                    raise RuntimeError(f"(1062, \"Duplicate entry '{name}' for key 'PRIMARY'\")")
                name = stored
        doc = copy.deepcopy(data)
        doc["name"] = name
        self.table_columns.setdefault(tbl, _std_columns())

        if dt in ("Report", "Workflow") and not doc.get("modified"):
            # BPL-033 slice 3 fix round 2 (Eldon's change 1): the engine's `as_dict` holds `creation` and `modified` as
            # datetimes (DATETIME(6)). Stamped once, at insert (a saved row carries its own), so tests that compare whole
            # rows stay equal; the engine moves `modified` on every save.
            doc["modified"] = self.site_now()
            doc.setdefault("creation", doc["modified"])
        if dt == "Custom Field":
            prev = self.rows[tbl].get(name)
            doc["creation"] = prev.get("creation") if prev is not None else self.site_now()
            target_dt = doc["dt"]
            target_tbl = f"tab{target_dt}"
            fname = doc["fieldname"]
            ftype = doc.get("fieldtype", "Data")
            sql_t = _FIELDTYPE_TO_SQL.get(ftype, "varchar(140)")
            self.table_columns.setdefault(target_tbl, _std_columns())
            if not any(c.name == fname for c in self.table_columns[target_tbl]):
                stmt = f"ALTER TABLE `{target_tbl}` ADD COLUMN `{fname}` {sql_t}"
                self.ddl_statements.append(stmt)
                self.table_columns[target_tbl].append(SimulatedColumnDesc(fname, sql_t))
        elif dt == "DocType":
            self._check_defaults([SimpleNamespace(**f) for f in doc.get("fields") or []])  # fix round 3 (N1): before any write
            target_dt = name
            target_tbl = f"tab{target_dt}"
            fields = doc.get("fields") or []
            self.doctype_meta[target_dt] = {
                "issingle": int(bool(doc.get("issingle", 0))),
                "istable": int(bool(doc.get("istable", 0))),
                "fields": copy.deepcopy(fields),
                "perms": {"System Manager": {"read": 1, "write": 1, "create": 1}, "owner": {"read": 1, "write": 1, "create": 1}},
            }
            if not self.doctype_meta[target_dt]["issingle"]:
                cols = list(self.table_columns.get(target_tbl, _std_columns()))
                for f in fields:
                    fn = f.get("fieldname")
                    if fn and not any(c.name == fn for c in cols):
                        cols.append(SimulatedColumnDesc(fn, _FIELDTYPE_TO_SQL.get(f.get("fieldtype", "Data"), "varchar(140)")))
                self.table_columns[target_tbl] = cols
                self.rows.setdefault(target_tbl, {})
        elif dt == "User":
            if doc.get("new_password"):
                self.auth_table[name] = "hashed"
            if doc.get("send_welcome_email"):
                self.email_queue.append({"recipient": name, "subject": "Welcome"})
            doc.setdefault("enabled", 1)
            doc.setdefault("roles", [])

        if dt in ("Custom Field", "Property Setter"):
            self._check_illegal_default(tbl, name, doc)
        self.rows[tbl][name] = doc
        return doc

    def _check_illegal_default(self, tbl: str, name: str, doc: dict[str, Any]) -> None:
        """BPL-033 fix round 2: the engine's own default check (`check_illegal_default`, frappe v15.131.0
        core/doctype/doctype/doctype.py:1370-1391), run as the engine runs it when a Custom Field is inserted or a Property
        Setter is saved (`validate_fields_for_doctype`): on every field of the type as it would read afterwards (fix round
        3, N1: the engine checks the whole type, doctype.py:1235-1250, 1734). A refused save raises and stores nothing; a
        Check default the engine cannot read (`"True"`) passes and reads as 0, as `cint` reads it."""
        prev = self.rows[tbl].get(name)
        self.rows[tbl][name] = doc
        try:
            fields = SimulatedMeta(self, doc["dt"] if tbl == "tabCustom Field" else doc["doc_type"]).fields
        finally:
            if prev is None:
                del self.rows[tbl][name]
            else:
                self.rows[tbl][name] = prev
        self._check_defaults(fields)

    @staticmethod
    def _check_defaults(fields: list[Any]) -> None:
        """The engine's rule on each field; a DocType insert runs it on the fields it carries (fix round 3, N1)."""
        for field in fields:
            fieldtype, default, options = (getattr(field, k, None) for k in ("fieldtype", "default", "options"))
            if fieldtype == "Check" and engine_cint(default or "0") not in (0, 1):
                raise ValueError("Default for 'Check' type of field must be either '0' or '1'")
            if fieldtype == "Select" and default:
                if not options:
                    raise ValueError("Options must be set before setting the default value.")
                if default not in str(options).split("\n"):
                    raise ValueError("Default value must be in the list of options.")


def engine_cint(value: Any) -> int:
    """The engine's `cint`: an integer, or 0 for anything it cannot read as one (`"True"` reads as 0)."""
    try:
        return int(float(value))
    except Exception:  # noqa: BLE001 - as the engine's `cint` (frappe v15.131.0 utils/data.py): "inf" reads as 0 too
        return 0


def stored_report_name(rows: dict[str, Any], name: Any) -> str | None:
    """BPL-033 (accents): the stored Report name the engine's store finds for ``name``. The real store compares report
    names by its column's collation (`utf8mb4_unicode_ci` on the pinned MariaDB: accents, letter case, width, trailing
    spaces and more); here the exact name first, then `report_name_fold`, which agrees with it on the pairs measured
    there (it is wider in places and narrower in others, ADR-0161 "Not covered")."""
    from change_engine.guarded_apply.report_engine import report_name_fold

    if not isinstance(name, str):
        return None
    if name in rows:
        return name
    key = report_name_fold(name)
    return next((n for n in rows if report_name_fold(n) == key), None)


class SimulatedFrappeDB:
    """Exposed as ``frappe.db`` on SimulatedFrappeRuntime."""

    def __init__(self, runtime: "SimulatedFrappeRuntime") -> None:
        self._rt = runtime

    @property
    def _site(self) -> SimulatedSiteDB:
        return self._rt.current_site_db()

    def table_exists(self, doctype: str, cached: bool = True) -> bool:
        # `cached`: the engine reads past its table cache when False; one session here, no cache to skip
        tbl = doctype if doctype.startswith("tab") else f"tab{doctype}"
        return tbl in self._site.table_columns

    def get_table_columns_description(self, table_name: str) -> list[SimulatedColumnDesc]:
        tbl = table_name if table_name.startswith("tab") else f"tab{table_name}"
        return list(self._site.table_columns.get(tbl, _std_columns()))

    def exists(self, doctype: str, name_or_filters: Any = None) -> Any:
        site = self._site
        if doctype in site.singles:
            return doctype
        tbl = f"tab{doctype}"
        rows = site.rows.get(tbl, {})
        if isinstance(name_or_filters, dict):
            for n, r in rows.items():
                if all(r.get(k) == v for k, v in name_or_filters.items()):
                    return n
            return None
        if doctype == "Report":
            return stored_report_name(rows, name_or_filters)  # BPL-033: the store's collation
        return name_or_filters if name_or_filters in rows else None

    def get_value(self, doctype: str, filters: Any, fieldname: Any = "name", as_dict: bool = False,
                  for_update: bool = False) -> Any:
        site = self._site  # `for_update`: the engine's locking read; one session here, nothing to lock
        if doctype in site.singles:
            rec = site.singles[doctype]
            if isinstance(fieldname, list):
                return {f: rec.get(f) for f in fieldname} if as_dict else tuple(rec.get(f) for f in fieldname)
            return rec.get(fieldname)
        tbl = f"tab{doctype}"
        rows = site.rows.get(tbl, {})
        match = None
        if isinstance(filters, dict):
            for r in rows.values():
                if all(r.get(k) == v for k, v in filters.items()):
                    match = r
                    break
        else:
            match = rows.get(stored_report_name(rows, str(filters)) if doctype == "Report" else str(filters))
        if match is None:
            return None
        if isinstance(fieldname, list):
            if as_dict:
                return {f: match.get(f) for f in fieldname}
            return tuple(match.get(f) for f in fieldname)
        return match.get(fieldname)

    def get_values(self, doctype: str, filters: dict[str, Any], fieldname: list[str], for_update: bool = False) -> list[tuple]:
        """Every matching row as a tuple of `fieldname` (the engine's `db.get_values`; `for_update`: one session here)."""
        rows = self._site.rows.get(f"tab{doctype}", {}).values()
        return [tuple(r.get(f) for f in fieldname) for r in rows if all(r.get(k) == v for k, v in filters.items())]

    def set_value(self, doctype: str, name: str, fieldname: str, value: Any) -> None:
        site = self._site
        if doctype in site.singles:
            site.singles[doctype][fieldname] = value
            return
        tbl = f"tab{doctype}"
        if name in site.rows.get(tbl, {}):
            site.rows[tbl][name][fieldname] = value

    def sql_ddl(self, query: str) -> None:
        self.sql(query)

    def sql(self, query: str, params: Any = None, as_dict: bool = False) -> Any:
        site = self._site
        q = " ".join(query.strip().split())
        q_upper = q.upper()
        p = tuple(params) if isinstance(params, (list, tuple)) else ()

        if q_upper == "SELECT 1":
            return [(1,)]

        if "FROM INFORMATION_SCHEMA.COLUMNS" in q_upper and "'TABREPORT'" in q_upper:
            return [("utf8mb4", "utf8mb4_unicode_ci")]  # BPL-033: what the pinned bench reads (test_23)
        if q_upper.startswith("SELECT CONVERT(%S USING"):
            # BPL-033: `same_report_names` asks the store whether pairs of report names are one, by its collation
            from change_engine.guarded_apply.report_engine import report_name_fold

            return [tuple(int(report_name_fold(a) == report_name_fold(b)) for a, b in zip(p[::2], p[1::2]))]

        if "GET_LOCK(" in q_upper:
            lock_key = str(p[0])
            if lock_key in site.locks:
                return [(0,)]
            site.locks.add(lock_key)
            return [(1,)]

        if "IS_USED_LOCK(" in q_upper:
            return [(1 if str(p[0]) in site.locks else 0,)]

        if "RELEASE_LOCK(" in q_upper:
            lock_key = str(p[0])
            site.locks.discard(lock_key)
            return [(1,)]

        if q_upper.startswith("SELECT @@SESSION.LOCK_WAIT_TIMEOUT"):
            return [(site.lock_wait_timeout,)]

        if q_upper.startswith("SET SESSION LOCK_WAIT_TIMEOUT"):
            m = re.search(r"=\s*(\d+)", q)
            if m:
                site.lock_wait_timeout = int(m.group(1))
            return ()

        if q_upper.startswith("CREATE TABLE IF NOT EXISTS"):
            m = re.match(r"CREATE TABLE IF NOT EXISTS `([^`]+)`", q, flags=re.IGNORECASE)
            if m:
                tbl = m.group(1)
                site.table_columns.setdefault(tbl, _std_columns())
                site.rows.setdefault(tbl, {})
            return ()

        if "`TABCHANGE ENGINE ENTITY FIELD`" in q_upper:  # BPL-031 review: fields an entity.add creates (rows keyed by pair)
            tbl = site.rows.setdefault("tabChange Engine Entity Field", {})
            where_status = (re.findall(r"STATUS = '(\w+)'", q_upper) or [""])[-1].lower()  # the filter, after any SET
            if q_upper.startswith("INSERT"):
                dt, fn = p
                tbl.setdefault(f"{dt}\x00{fn}", {"doctype": dt, "fieldname": fn, "status": re.search(r"'(\w+)'\)\s*$", q).group(1)})
                return ()
            if q_upper.startswith("UPDATE"):
                row = tbl.get(f"{p[0]}\x00{p[1]}")
                if row is not None and row["status"] == where_status:
                    row["status"] = re.search(r"SET STATUS = '(\w+)'", q_upper).group(1).lower()
                return ()
            if q_upper.startswith("DELETE"):
                row = tbl.get(f"{p[0]}\x00{p[1]}")
                if row is not None and row["status"] == where_status:
                    del tbl[f"{p[0]}\x00{p[1]}"]
                return ()
            if q_upper.startswith("SELECT"):
                return [(r["fieldname"],) for r in tbl.values() if r["doctype"] == p[0] and r["status"] == where_status]

        if "FROM INFORMATION_SCHEMA.COLUMNS" in q_upper:
            table_name = p[0] if p else ""
            cols = site.table_columns.get(table_name, [])
            if len(p) >= 2:
                col_name = p[1]
                cols = [c for c in cols if c.name == col_name]
            if "IS_NULLABLE" in q_upper:
                return [(c.name, c.type, "YES", c.default) for c in cols]
            if "COLUMN_NAME, COLUMN_TYPE, COLUMN_DEFAULT" in q_upper:
                return [(c.name, c.type, c.default) for c in cols]
            return [(c.name, c.type) for c in cols]

        if "FROM `TABCUSTOM FIELD`" in q_upper:
            dt, fn = p[0], p[1]
            row = next(
                (r for r in site.rows["tabCustom Field"].values() if r.get("dt") == dt and r.get("fieldname") == fn),
                None,
            )
            if row is None:
                return []
            if as_dict:
                return [copy.deepcopy(row)]
            return [(row["name"], row.get("fieldtype"))]

        if "FROM `TABDOCFIELD`" in q_upper:  # BPL-048: one row per field a type's own definition declares
            parent, fn = p[0], p[1]
            fields = site.doctype_meta.get(parent, {}).get("fields", [])
            col = re.match(r"SELECT `(\w+)` FROM", query)  # BPL-033 fix round 1: one column of the row, as declared
            return [((f.get(col.group(1)) if col else f["fieldname"]),) for f in fields if f.get("fieldname") == fn]

        if q_upper.startswith("DELETE FROM `TABPROPERTY SETTER`"):
            rows = site.rows["tabProperty Setter"]
            if len(p) == 3:
                dt, fn, prop = p
                doomed = [k for k, r in rows.items() if r.get("doc_type") == dt and r.get("field_name") == fn and r.get("property") == prop]
            else:
                dt, prop = p
                doomed = [k for k, r in rows.items() if r.get("doc_type") == dt and not r.get("field_name") and r.get("property") == prop]
            for k in doomed:
                del rows[k]
            return ()

        if "FROM `TABPROPERTY SETTER`" in q_upper:
            rows = site.rows["tabProperty Setter"].values()
            if len(p) == 3:
                dt, fn, prop = p
                hit = [r for r in rows if r.get("doc_type") == dt and r.get("field_name") == fn and r.get("property") == prop]
            else:
                dt, prop = p
                hit = [r for r in rows if r.get("doc_type") == dt and not r.get("field_name") and r.get("property") == prop]
            if not hit:
                return []
            r = hit[0]
            return [copy.deepcopy(r)] if as_dict else [(r["name"], r.get("value"), r.get("property_type", "Data"))]

        if "`TABCHANGE ENGINE AUDIT`" in q_upper:
            tbl = site.rows["tabChange Engine Audit"]
            if q_upper.startswith("INSERT INTO"):
                dep_id = p[0]
                rec = {
                    "name": dep_id,
                    "deployment_id": p[1],
                    "idempotency_key": p[2],
                    "payload_hash": p[3],
                    "site_id": p[4],
                    "doctype": p[5],
                    "fieldname": p[6],
                    "base_revision_hash": p[7],
                    "ddl_plan_statements": p[8],
                    "status": p[9],
                    "outcome_json": p[10] if len(p) > 10 else None,  # BPL-033 slice E: the door's intent names its user
                    "created_at": site.now() if "NOW(6)" in q_upper else None,
                }
                rec["updated_at"] = rec["created_at"]
                tbl[dep_id] = rec
                return ()
            if q_upper.startswith("UPDATE"):
                status, outcome_json, dep_id = p
                if dep_id in tbl:
                    tbl[dep_id]["status"] = status
                    tbl[dep_id]["outcome_json"] = outcome_json
                    if "UPDATED_AT = NOW(6)" in q_upper:
                        tbl[dep_id]["updated_at"] = site.now()
                return ()
            if q_upper.startswith("SELECT DEPLOYMENT_ID, STATUS, OUTCOME_JSON") and "FIELDNAME = %S" not in q_upper:
                # BPL-033 slice 4: the rows `_report_ours` reads (a site and a type)
                *site_ids, dt = p
                cols = ("deployment_id", "status", "outcome_json", "site_id")
                return [tuple(r.get(c) for c in cols) for r in tbl.values()
                        if r.get("site_id") in site_ids and r.get("doctype") == dt]
            main = ("EVIDENCE_BASELINE", "EVIDENCE_DDL_DISPATCH", "EVIDENCE_DDL_COMPLETED")
            if q_upper.startswith("SELECT STATUS, OUTCOME_JSON") and "ORDER BY CREATED_AT DESC" in q_upper:
                # BPL-033 slice B: `_report_rows_newest_first` (the compare with our last write), one page of it
                page, offset = (int(x) for x in re.search(r"LIMIT (\d+) OFFSET (\d+)", q_upper).groups())
                rows = sorted((r for r in tbl.values() if r.get("site_id") in p and not r.get("fieldname")
                               and r.get("status") in ("APPLIED", "ROLLED_BACK") and r.get("status") not in main),
                              key=lambda r: (r.get("created_at") or datetime.min, r.get("deployment_id") or ""), reverse=True)
                return [(r.get("status"), r.get("outcome_json")) for r in rows[offset:offset + page]]
            if q_upper.startswith("SELECT CREATED_AT FROM") and "WHERE DEPLOYMENT_ID = %S" in q_upper:
                # #1167 L5: `later_report_deployments` reads its own row's time (main rows only)
                return [(r.get("created_at"),) for r in tbl.values()
                        if r.get("deployment_id") == p[0] and r.get("status") not in main]
            if q_upper.startswith("SELECT DEPLOYMENT_ID, OUTCOME_JSON, STATUS") and "DEPLOYMENT_ID <> %S" in q_upper:
                # #1167 L5: `later_report_deployments` (the other rows of the site from that time on)
                *site_ids, dep_id, since = p
                return [(r.get("deployment_id"), r.get("outcome_json"), r.get("status")) for r in tbl.values()
                        if r.get("site_id") in site_ids and r.get("deployment_id") != dep_id
                        and r.get("status") in ("APPLIED", "PREPARED", "RECOVERY_REQUIRED")
                        and (r.get("created_at") or datetime.min) >= since]
            if q_upper.startswith("SELECT DEPLOYMENT_ID, OUTCOME_JSON, STATUS"):
                # BPL-033 slice B: `report_named_by_adapter` (ids of the adapter's shape, `LIKE 'dep_rep_%'` without case)
                *site_ids, like = p
                return [(r.get("deployment_id"), r.get("outcome_json"), r.get("status")) for r in tbl.values()
                        if r.get("site_id") in site_ids and not r.get("fieldname")
                        and r.get("status") in ("APPLIED", "PREPARED", "RECOVERY_REQUIRED")
                        and str(r.get("deployment_id") or "").lower().startswith(like.rstrip("%").lower())]
            if q_upper.startswith("SELECT DEPLOYMENT_ID, STATUS, OUTCOME_JSON"):
                # BPL-033 fix round 2: the rows `_adapter_placed` reads (its SQL is run on sqlite in the slice's tests)
                *site_ids, dt, fn = p
                cols = ("deployment_id", "status", "outcome_json", "site_id", "doctype", "fieldname")
                return [tuple(r.get(c) for c in cols) for r in tbl.values()
                        if r.get("site_id") in site_ids and r.get("doctype") == dt and r.get("fieldname") == fn]
            if "SELECT COUNT(*)" in q_upper:
                if "IN ('RECOVERY_REQUIRED', 'PREPARED')" in q_upper:
                    cnt = sum(1 for r in tbl.values() if r.get("status") in ("RECOVERY_REQUIRED", "PREPARED"))
                elif len(p) == 2:
                    site_id, dt = p
                    cnt = sum(
                        1 for r in tbl.values()
                        if r.get("site_id") == site_id and r.get("doctype") == dt and r.get("status") == "RECOVERY_REQUIRED"
                    )
                else:
                    cnt = sum(1 for r in tbl.values() if r.get("status") == "RECOVERY_REQUIRED")
                return [(cnt,)]
            if "SELECT PAYLOAD_HASH, OUTCOME_JSON" in q_upper:
                *site_ids, idemp = p  # ``site_id IN (...)``: the identity and its read-only legacy alias
                for r in tbl.values():
                    if r.get("site_id") in site_ids and r.get("idempotency_key") == idemp and r.get("outcome_json"):
                        return [(r["payload_hash"], r["outcome_json"])]
                return []
            if "WHERE DEPLOYMENT_ID = %S" in q_upper:
                dep_id = p[0]
                r = tbl.get(dep_id)
                if not r:
                    return []
                return [copy.deepcopy(r)] if as_dict else [tuple(r.values())]

        if "`TABCHANGE ENGINE BLUEPRINT STATE`" in q_upper:
            tbl = site.rows["tabChange Engine Blueprint State"]
            if q_upper.startswith("INSERT INTO"):
                tenant_id = p[0]
                tbl[tenant_id] = {
                    "tenant_id": tenant_id,
                    "state": p[1],
                    "site_class": p[2],
                    "engine_target_json": p[3],
                    "blueprint_id": p[4],
                    "country_pack": p[5],
                    "applied_json": p[6],
                    "applied_ids_json": p[7],
                    "history_json": p[8],
                    "sync_version": p[9],
                    "config_json": p[10],
                    "retained_json": p[11],
                    "write_token": p[12],
                }
                return ()
            if "WHERE TENANT_ID = %S" in q_upper:
                r = tbl.get(p[0])
                if not r:
                    return []
                return [copy.deepcopy(r)] if as_dict else [tuple(r.values())]
            if q_upper.startswith("DELETE FROM"):
                tbl.clear()
                return ()

        alter = re.match(r"ALTER TABLE `([^`]+)` ALTER COLUMN `([^`]+)` SET DEFAULT '([^']*)'$", q)  # ERP-030
        if alter:
            next(c for c in site.table_columns[alter[1]] if c.name == alter[2])["default"] = f"'{alter[3]}'"
            return ()

        if "`TABCHANGE ENGINE POLICY" in q_upper:  # ERP-030: the stored site rules and their audit (policy_store.py)
            if q_upper.startswith("INSERT INTO"):
                tbl, columns = re.match(r"INSERT INTO `([^`]+)` \(([^)]+)\)", q, flags=re.IGNORECASE).groups()
                row = dict(zip([c.strip() for c in columns.split(",")], p, strict=True))
                rows = site.rows[tbl]
                # As MariaDB: a clash on the primary key `name` (checked first) or on uq_site_policy (site_id,
                # policy_id) updates only the listed columns of the row it hit; a plain INSERT that clashes fails.
                hit = rows.get(row["name"])
                if hit is None and tbl == "tabChange Engine Policy":
                    hit = next((r for r in rows.values()
                                if (r["site_id"], r["policy_id"]) == (row["site_id"], row["policy_id"])), None)
                if hit is None:
                    rows[row["name"]] = row
                elif "ON DUPLICATE KEY UPDATE" in q_upper:
                    for col, src in re.findall(r"(\w+) = VALUES\((\w+)\)", q):
                        hit[col] = row[src]
                else:
                    raise RuntimeError(f"(1062, \"Duplicate entry '{row['name']}' for key 'PRIMARY'\")")
                return ()
            if "WHERE SITE_ID = %S AND POLICY_ID = %S" in q_upper:
                return [copy.deepcopy(r) for r in site.rows["tabChange Engine Policy"].values()
                        if (r["site_id"], r["policy_id"]) == p]
            if q_upper.startswith("SELECT SITE_ID, COUNT(*)"):  # ERP-022: rows under other site ids (a moved site)
                own, *rest = p
                doctype = rest.pop(0) if "AND DOCTYPE = %S" in q_upper else None
                policy_id = rest.pop(0) if "AND POLICY_ID = %S" in q_upper else None
                counts: dict[str, int] = {}
                for r in site.rows.get("tabChange Engine Policy", {}).values():
                    if r["site_id"] != own and doctype in (None, r["doctype"]) and policy_id in (None, r["policy_id"]):
                        counts[r["site_id"]] = counts.get(r["site_id"], 0) + 1
                return [{"site_id": k, "n": n} if as_dict else (k, n) for k, n in sorted(counts.items())]

        # ERP-008 S2 (#1207): a `full` sync reads every shadow user of the site in one query (`shadow_users_on_site`).
        # As MariaDB's default collation: LIKE ignores case, `%` is any run, `_` any one character. The roles a user holds
        # are its `roles` rows here (the engine's `tabHas Role` children with parenttype User).
        if q == ("SELECT u.`name`, u.`enabled`, COUNT(r.`name`) FROM `tabUser` u LEFT JOIN `tabHas Role` r "
                 "ON r.`parent` = u.`name` AND r.`parenttype` = 'User' WHERE u.`name` LIKE %s GROUP BY u.`name`, u.`enabled`"):
            like = re.compile("".join(".*" if c == "%" else "." if c == "_" else re.escape(c) for c in str(p[0])),
                              flags=re.IGNORECASE | re.DOTALL)
            return [(name, row.get("enabled"), len(row.get("roles") or []))
                    for name, row in sorted(site.rows.get("tabUser", {}).items()) if like.fullmatch(str(name))]

        # ERP-008 S2 (M1): `sync_members` disables the users it wrote, with no cache step, after a failed cache clear
        if q == "UPDATE `tabUser` SET `enabled` = 0 WHERE `name` = %s":
            row = site.rows.get("tabUser", {}).get(str(p[0]))
            if row is not None:
                row["enabled"] = 0
            return ()

        # ERP-008 S2 fix round 2: a role write whose commit raised sets every rule row of that role to all zero
        m_zero = re.fullmatch(r"UPDATE `tabCustom DocPerm` SET ((?:`\w+` = 0, )*`\w+` = 0) WHERE `role` = %s", q)
        if m_zero:
            cols = re.findall(r"`(\w+)` = 0", m_zero.group(1))
            unknown = set(cols) - ENGINE_TABLE_COLUMNS["Custom DocPerm"]
            if unknown:
                raise SimulatedUnknownColumn(sorted(unknown))
            for row in site.rows.get("tabCustom DocPerm", {}).values():
                if row.get("role") == str(p[0]):
                    row.update(dict.fromkeys(cols, 0))
            return ()

        # Generic entity column read/write for tab<DocType> (data_probe & column queries)
        m_sel = re.match(r"SELECT `([^`]+)` FROM `([^`]+)` WHERE `name` = %s", q, flags=re.IGNORECASE)
        if m_sel:
            col, tbl = m_sel.group(1), m_sel.group(2)
            row = site.rows.get(tbl, {}).get(str(p[0]))
            if not row or col not in row:
                return []
            return [(row[col],)]

        m_ins = re.match(
            r"INSERT INTO `([^`]+)` \(`name`, `([^`]+)`\) VALUES \(%s, %s\) ON DUPLICATE KEY UPDATE",
            q,
            flags=re.IGNORECASE,
        )
        if m_ins:
            tbl, col = m_ins.group(1), m_ins.group(2)
            row_id, val = str(p[0]), p[1]
            site.rows.setdefault(tbl, {}).setdefault(row_id, {"name": row_id})[col] = val
            return ()

        return ()

    # The simulator has no real transaction: nothing is ever pending (Frappe's own counter of uncommitted writes).
    transaction_writes = 0

    def commit(self) -> None:
        return None

    def rollback(self) -> None:
        return None


def _sort_fields(fields: list[dict[str, Any]], field_order: Any) -> list[dict[str, Any]]:
    """BPL-033 slice 5 B: the engine's own field sort (frappe v15.131.0 model/meta.py:476-541 `sort_fields` and :916-938),
    copied rule for rule: a type-level `field_order` setter first; a native field after the one before it; a custom
    field after its `insert_after`, or at the top when it has none."""
    names = {f["fieldname"]: f for f in fields}
    order: list[str] = []
    if field_order:
        order = [n for n in json.loads(field_order) if n in names]
        if len(order) == len(fields):
            return [names[n] for n in order]
        if fields and fields[0]["fieldname"] not in order:
            prepend: list[str] = []
            found = False
            for n, fd in names.items():
                if fd.get("is_custom_field"):
                    break
                if n in order:
                    found = True
                    break
                prepend.append(n)
            order = prepend + order if found else prepend
    existing = set(order) if order else False
    after: dict[str, list[str]] = {}
    for i, fd in enumerate(fields):
        n = fd["fieldname"]
        if existing and n in existing:
            continue
        if not fd.get("is_custom_field"):
            if existing:
                after.setdefault(fields[i - 1]["fieldname"], []).append(n)
            else:
                order.append(n)
        elif fd.get("insert_after"):
            after.setdefault(fd["insert_after"], []).append(n)
        else:
            order.insert(0, n)
    retry = True
    while retry:
        retry = False
        for anchor in list(after):
            if anchor not in order:
                continue
            at = order.index(anchor)
            for n in after.pop(anchor):
                at += 1
                order.insert(at, n)
            retry = True
    for rest in after.values():
        order.extend(rest)
    return [names[n] for n in order]


class SimulatedMeta:
    def __init__(self, site: SimulatedSiteDB, doctype: str) -> None:
        self._site = site
        self.name = doctype
        spec = site.doctype_meta.get(doctype, {"issingle": 0, "fields": []})
        self.issingle = spec.get("issingle", 0)
        self.istable = int(spec.get("istable", 0) or 0)
        self._fields = self._build_fields(spec.get("fields", []), doctype)

    def _build_fields(self, base_fields: list[dict[str, Any]], doctype: str) -> list[SimpleNamespace]:
        by_name: dict[str, dict[str, Any]] = {}
        for f in base_fields:
            by_name[f["fieldname"]] = dict(f)
        for r in self._site.rows.get("tabCustom Field", {}).values():
            if r.get("dt") == doctype:
                by_name[r["fieldname"]] = {**r, "is_custom_field": 1}
        field_order = None
        for r in self._site.rows.get("tabProperty Setter", {}).values():
            if r.get("doc_type") == doctype and r.get("doctype_or_field") == "DocType" and r.get("property") == "field_order":
                field_order = r.get("value")
            elif r.get("doc_type") == doctype and r.get("field_name") in by_name:
                prop = r["property"]
                val = r["value"]
                if prop in ("permlevel", "hidden", "reqd", "read_only"):
                    val = int(val)
                by_name[r["field_name"]][prop] = val
        return [SimpleNamespace(**fd) for fd in _sort_fields(list(by_name.values()), field_order)]

    @property
    def fields(self) -> list[SimpleNamespace]:
        return self._fields

    def get_field(self, fieldname: str) -> SimpleNamespace | None:
        for f in self._fields:
            if getattr(f, "fieldname", None) == fieldname:
                return f
        return None


class SimulatedFrappeRuntime:
    """Thread/instance-local Frappe runtime simulator supporting multi-site isolation."""

    PermissionError = SimulatedPermissionError
    IncorrectSitePath = SimulatedIncorrectSitePath

    def __init__(self) -> None:
        self.sites: dict[str, SimulatedSiteDB] = {}
        self.local = SimpleNamespace(site=None)
        self.session = SimpleNamespace(user="Administrator")
        self.db = SimulatedFrappeDB(self)

    def current_site_db(self) -> SimulatedSiteDB:
        site_name = self.local.site
        if not site_name:
            raise RuntimeError(f"Unknown or unconnected site: {site_name}")
        if site_name not in self.sites:  # as the engine: a site with no folder does not exist
            raise SimulatedIncorrectSitePath(f"Unknown or unconnected site: {site_name}")
        return self.sites[site_name]

    def ensure_site(self, site_name: str) -> SimulatedSiteDB:
        if site_name not in self.sites:
            self.sites[site_name] = SimulatedSiteDB(site_name, self)
        return self.sites[site_name]

    def init(self, site: str, sites_path: str | None = None) -> None:
        self.local.site = site

    def connect(self, site: str | None = None) -> None:
        if site:
            self.local.site = site
        if self.local.site not in self.sites:
            raise SimulatedIncorrectSitePath(f"Site not initialized: {self.local.site}")

    def destroy(self) -> None:
        self.local.site = None
        self.session.user = "Administrator"

    def set_user(self, user: str) -> None:
        self.session.user = user

    def get_roles(self, user: str | None = None) -> list[str]:
        target = user or self.session.user
        if target == "Administrator":
            return ["System Manager", "Administrator", "All"]
        if target == "Guest":
            return ["Guest"]
        site = self.current_site_db()
        u = site.rows["tabUser"].get(target)
        if not u or not int(u.get("enabled", 0)):
            return []
        roles = [r["role"] if isinstance(r, dict) else str(r) for r in u.get("roles", [])]
        return list(dict.fromkeys(roles + ["All"]))

    def require_perm(self, doctype: str, ptype: str = "read") -> None:
        roles = set(self.get_roles())
        if "System Manager" in roles:
            return
        spec = self.current_site_db().doctype_meta.get(doctype, {})
        perms = spec.get("perms", {})
        for role in roles:
            if perms.get(role, {}).get(ptype):
                return
        raise SimulatedPermissionError(f"User lacks {ptype} permission for DocType {doctype}")

    def get_meta(self, doctype: str) -> SimulatedMeta:
        return SimulatedMeta(self.current_site_db(), doctype)

    def clear_cache(self, user: str | None = None, doctype: str | None = None) -> None:
        """The engine's signature (`frappe.clear_cache(user=None, doctype=None)`): the first positional argument is a user.
        Each cleared type or user is recorded."""
        site = self.current_site_db()
        if doctype or user:
            site.cleared_caches.append(doctype or user)

    def get_doc(self, arg1: Any, arg2: str | None = None, for_update: bool = False) -> SimulatedDocument:
        # #1167 L5: ``for_update`` is accepted (an undo's locked re-read); the simulated store holds no row locks
        site = self.current_site_db()
        if isinstance(arg1, dict):
            return SimulatedDocument(site, arg1, is_new=True)
        doctype = str(arg1)
        if doctype in site.singles:
            data = {"doctype": doctype, **site.singles[doctype]}
            return SimulatedDocument(site, data, is_new=False)
        name = str(arg2)
        tbl = f"tab{doctype}"
        if doctype == "Report":
            name = stored_report_name(site.rows.get(tbl, {}), name) or name  # BPL-033: the store's collation
        row = site.rows.get(tbl, {}).get(name)
        if row is None:
            raise KeyError(f"{doctype} {name} not found")
        return SimulatedDocument(site, row, is_new=False)

    def get_all(self, doctype: str, fields: list[str] | None = None, filters: dict[str, Any] | None = None, **_: Any) -> list[dict[str, Any]]:
        site = self.current_site_db()
        tbl = f"tab{doctype}"
        known = ENGINE_TABLE_COLUMNS.get(doctype)
        if known is not None:
            for col in [*(fields or []), *(filters or {})]:
                if col != "*" and col not in known:
                    raise SimulatedUnknownColumn(f"(1054, \"Unknown column '{col}' in 'SELECT'\")")
        out = []
        for r in site.rows.get(tbl, {}).values():
            if filters and not all(r.get(k) == v for k, v in filters.items()):
                continue
            if fields:
                out.append({f: r.get(f) for f in fields if f in r})
            else:
                out.append(copy.deepcopy(r))
        return out

    def get_list(self, doctype: str, fields: list[str] | None = None, filters: dict[str, Any] | None = None, **kwargs: Any) -> list[dict[str, Any]]:
        self.require_perm(doctype, "read")
        roles = set(self.get_roles())
        meta = self.get_meta(doctype)
        blocked_fields: set[str] = set()
        if "System Manager" not in roles:
            for f in meta.fields:
                if int(getattr(f, "permlevel", 0) or 0) > 0:
                    blocked_fields.add(f.fieldname)
        rows = self.get_all(doctype, fields=fields, filters=filters, **kwargs)
        if blocked_fields:
            for r in rows:
                for bf in blocked_fields:
                    r.pop(bf, None)
        return rows

    def make_property_setter(self, args: dict[str, Any] | None = None, **kwargs: Any) -> SimulatedDocument:
        payload = dict(args if isinstance(args, dict) else kwargs)
        doc = {
            "doctype": "Property Setter",
            "doctype_or_field": payload.get("doctype_or_field") or "DocField",
            "doc_type": payload["doctype"],
            "field_name": payload.get("fieldname"),
            "property": payload["property"],
            "value": payload["value"],
            "property_type": payload.get("property_type", "Data"),
            "is_system_generated": int(kwargs.get("is_system_generated", 1)),
        }
        return self.get_doc(doc).insert(ignore_permissions=True)


__all__ = ["SimulatedFrappeRuntime", "SimulatedPermissionError", "SimulatedUnknownColumn"]
