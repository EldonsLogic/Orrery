"""
Change engine Declarative Report Engine (Report Builder Primitive)
Implements PRD-001 (Declarative Primitive 4: Report Builder) and ADR-001 / ADR-006:
- Typed Pydantic v2 data models for Report Definition, Columns, Filters, Charts, and Validations.
- Strict inspection gate prohibiting system internal DocTypes (User, Role, DocType, Custom Field, Property Setter, Workflow).
- Whitelist verification for operators and alphanumeric/snake_case fieldnames against SQL injection.
- Deterministic read-only preview generator.
- MariaDB GET_LOCK advisory-locked deployment with fail-closed audit journal durability.
- Native Frappe Report Builder JSON formatting.
"""

import copy
import hashlib
import json
import logging
import re
import time
import unicodedata
from typing import Any, Dict, List, Optional, Set, Union
from pydantic import BaseModel, Field, ConfigDict, field_validator

try:
    import frappe
except ImportError:
    frappe = None

from .safety_guardrails import ZONE_2_LOCKED_DOCTYPES, is_locked_doctype
from .schema_reconciler import (
    TIMEOUT_NOT_EFFECTIVE,
    DurableEvidenceError,
    IdempotencyConflictError,
    acquire_scoped_locks,
    begin_fresh_read_view_checked,
    blocked_response,
    compute_canonical_payload_hash,
    engine_refusal,
    hold_failed_finalization,
    read_apply_target,
    release_scoped_locks,
    session_discarded_response,
    set_lock_wait_timeout_checked,
    settle_apply,
    target_unchanged,
)

logger = logging.getLogger(__name__)

# Authorized roles for Report Builder deployment (§5, §10)
AUTHORIZED_REPORT_ROLES: Set[str] = {
    "System Manager",
    "Finance Director",
    "Operations Director",
}  # Q-962 (both founders, option 1): not Sales Manager

# DocTypes prohibited from report generation
PROHIBITED_REPORT_DOCTYPES: Set[str] = set(ZONE_2_LOCKED_DOCTYPES).union({
    "User",
    "Role",
    "DocType",
    "Custom Field",
    "Property Setter",
    "Workflow",
    "Workflow State",
    "Workflow Action",
    "DocPerm",
    "Custom DocPerm",
    "Patch Log",
    "Installed Application",
})

# Whitelisted operators for declarative report filters
ALLOWED_OPERATORS: Set[str] = {
    "=",
    "!=",
    ">",
    "<",
    ">=",
    "<=",
    "like",
    "not like",
    "in",
    "not in",
    "between",
    "is",
}

# Allowed chart types
ALLOWED_CHART_TYPES: Set[str] = {
    "Bar",
    "Line",
    "Pie",
    "Donut",
    "Percentage",
}

# Identifier validation regex (alphanumeric snake_case, no SQL injection)
IDENTIFIER_REGEX = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")


class ReportColumn(BaseModel):
    """Report Column definition."""
    model_config = ConfigDict(extra="allow")

    fieldname: str = Field(..., min_length=1, description="DocType fieldname to include in report")
    label: Optional[str] = Field(default=None, description="Custom label for column header")
    fieldtype: Optional[str] = Field(default=None, description="Field type, e.g. Data, Currency, Date")


class ReportFilter(BaseModel):
    """Report Filter definition."""
    model_config = ConfigDict(extra="allow")

    fieldname: str = Field(..., min_length=1, description="Fieldname to filter by")
    operator: str = Field(..., description="Comparison operator from whitelist")
    value: Any = Field(..., description="Filter value or list of values")


class ReportChartConfig(BaseModel):
    """Report Chart configuration."""
    model_config = ConfigDict(extra="allow")

    chart_type: str = Field(..., description="Bar, Line, Pie, Donut, Percentage")
    x_field: str = Field(..., description="Field identifier for X-axis")
    y_fields: List[str] = Field(..., min_length=1, description="List of field identifiers for Y-axis")

    @field_validator("chart_type")
    @classmethod
    def validate_chart_type(cls, v: str) -> str:
        for ct in ALLOWED_CHART_TYPES:
            if v.lower() == ct.lower():
                return ct
        raise ValueError(f"Invalid chart_type '{v}'. Allowed types: {sorted(ALLOWED_CHART_TYPES)}")


class ReportDefinition(BaseModel):
    """Declarative Report Builder specification."""
    model_config = ConfigDict(extra="allow")

    report_name: str = Field(..., min_length=1, description="Human-readable unique Report name")
    ref_doctype: str = Field(..., min_length=1, description="Target DocType the report queries")
    columns: List[Union[ReportColumn, Dict[str, Any]]] = Field(..., min_length=1, description="List of report columns")
    filters: List[Union[ReportFilter, Dict[str, Any]]] = Field(default_factory=list, description="Filter expressions")
    sort_by: Optional[str] = Field(default="modified", description="Field identifier for sort ordering")
    sort_order: str = Field(default="desc", description="Sort order: 'asc' or 'desc'")
    chart: Optional[Union[ReportChartConfig, Dict[str, Any]]] = Field(default=None, description="Optional chart configuration")
    roles: List[str] = Field(default_factory=lambda: ["All"], description="Roles authorized to view this report")
    add_total_row: bool = Field(default=False, description="Flag indicating whether to render total row")


class ReportValidationResult(BaseModel):
    """Validation outcome for a declarative Report definition."""
    model_config = ConfigDict(extra="allow")

    is_valid: bool = Field(..., description="True if report specification is structurally and safely sound")
    errors: List[str] = Field(default_factory=list, description="Critical violation messages")
    warnings: List[str] = Field(default_factory=list, description="Non-fatal warnings")
    preview_data: Optional[List[Dict[str, Any]]] = Field(default=None, description="Deterministic preview rows")

    def __getitem__(self, item: str) -> Any:
        if hasattr(self, item):
            return getattr(self, item)
        raise KeyError(item)

    def get(self, item: str, default: Any = None) -> Any:
        return getattr(self, item, default)

    def to_dict(self) -> Dict[str, Any]:
        return self.model_dump()


def validate_report_definition(
    report_def: Union[ReportDefinition, Dict[str, Any]],
    db: Any = None,
) -> ReportValidationResult:
    """
    Validates a ReportDefinition against safety rules, SQL injection protections, and Frappe limits:
    - Prohibits system internal DocTypes (User, Role, DocType, Custom Field, Property Setter, Workflow).
    - Validates that filter operators match the strict whitelist.
    - Validates columns, filters, and sort fields have alphanumeric/snake_case fieldnames.
    """
    errors: List[str] = []
    warnings: List[str] = []

    # Parse dictionary into ReportDefinition if needed
    if isinstance(report_def, dict):
        try:
            rd = ReportDefinition(**report_def)
        except Exception:
            # The validator's own text carries the caller's input and library details: fixed text only.
            logger.exception("report definition failed schema validation")
            return ReportValidationResult(
                is_valid=False,
                errors=["The report definition did not pass schema validation."],
                warnings=[],
            )
    else:
        rd = report_def

    # 1. Prohibit internal system DocTypes
    ref_dt = rd.ref_doctype.strip()
    if is_locked_doctype(rd.ref_doctype, PROHIBITED_REPORT_DOCTYPES):
        errors.append(f"Report creation prohibited on internal system DocType '{ref_dt}' under ADR-001.")

    # 2. Check for SQL injection in ref_doctype
    if any(c in ref_dt for c in (";", "--", "/*", "*/", "'", '"', "\\", "`")):
        errors.append(f"Invalid DocType name '{ref_dt}': SQL injection characters detected.")

    # 3. Validate columns
    if not rd.columns:
        errors.append("Report definition must contain at least one column.")
    else:
        for idx, col in enumerate(rd.columns):
            fn = col.fieldname if isinstance(col, ReportColumn) else col.get("fieldname")
            if not fn or not isinstance(fn, str):
                errors.append(f"Column #{idx+1} is missing a valid fieldname.")
            elif not IDENTIFIER_REGEX.match(fn.strip()):
                errors.append(f"Column #{idx+1} has invalid fieldname '{fn}'. Must be alphanumeric / snake_case.")

    # 4. Validate filters & operators
    for idx, flt in enumerate(rd.filters):
        fn = flt.fieldname if isinstance(flt, ReportFilter) else flt.get("fieldname")
        op = flt.operator if isinstance(flt, ReportFilter) else flt.get("operator")

        if not fn or not isinstance(fn, str):
            errors.append(f"Filter #{idx+1} is missing a valid fieldname.")
        elif not IDENTIFIER_REGEX.match(fn.strip()):
            errors.append(f"Filter #{idx+1} has invalid fieldname '{fn}'. Must be alphanumeric / snake_case.")

        if not op or not isinstance(op, str):
            errors.append(f"Filter #{idx+1} is missing a valid operator.")
        else:
            op_norm = op.strip().lower()
            if op_norm not in ALLOWED_OPERATORS:
                errors.append(f"Filter #{idx+1} has invalid operator '{op}'. Allowed operators: {sorted(ALLOWED_OPERATORS)}")

    # 5. Validate sort fields
    if rd.sort_by:
        sb = rd.sort_by.strip()
        if not IDENTIFIER_REGEX.match(sb):
            errors.append(f"Invalid sort_by fieldname '{sb}'. Must be alphanumeric / snake_case.")

    if rd.sort_order:
        so = rd.sort_order.strip().lower()
        if so not in ("asc", "desc"):
            errors.append(f"Invalid sort_order '{rd.sort_order}'. Must be 'asc' or 'desc'.")

    # 6. Validate chart if present
    if rd.chart:
        chart_obj = rd.chart
        if isinstance(chart_obj, dict):
            try:
                chart_obj = ReportChartConfig(**chart_obj)
            except Exception:
                logger.exception("report chart failed schema validation")
                errors.append("The chart configuration did not pass schema validation.")
                chart_obj = None

        if chart_obj:
            if not IDENTIFIER_REGEX.match(chart_obj.x_field.strip()):
                errors.append(f"Chart x_field '{chart_obj.x_field}' must be alphanumeric / snake_case.")
            for yf in chart_obj.y_fields:
                if not IDENTIFIER_REGEX.match(yf.strip()):
                    errors.append(f"Chart y_field '{yf}' must be alphanumeric / snake_case.")

    is_valid = (len(errors) == 0)
    return ReportValidationResult(is_valid=is_valid, errors=errors, warnings=warnings)


def get_report_preview_data(
    report_def: Union[ReportDefinition, Dict[str, Any]],
    db: Any = None,
    limit: int = 5,
) -> List[Dict[str, Any]]:
    """
    Fetches preview data for a Report definition.
    - If Frappe is available, executes read-only query frappe.get_list.
    - If standalone/mock, generates clean deterministic sample preview rows matching the specified columns.
    """
    if isinstance(report_def, dict):
        try:
            rd = ReportDefinition(**report_def)
        except Exception:
            rd = None
    else:
        rd = report_def

    col_names: List[str] = []
    if rd and rd.columns:
        for c in rd.columns:
            fn = c.fieldname if isinstance(c, ReportColumn) else c.get("fieldname")
            if fn:
                col_names.append(fn.strip())
    elif isinstance(report_def, dict) and "columns" in report_def:
        for c in report_def["columns"]:
            fn = c.get("fieldname") if isinstance(c, dict) else str(c)
            if fn:
                col_names.append(fn.strip())

    if not col_names:
        col_names = ["name", "status", "creation"]

    ref_dt = (rd.ref_doctype if rd else (report_def.get("ref_doctype") if isinstance(report_def, dict) else "DocType")) or "DocType"

    # 1. Try Frappe runtime query if available
    if frappe and hasattr(frappe, "db") and hasattr(frappe, "get_list"):
        try:
            filters = []
            if rd and rd.filters:
                for f in rd.filters:
                    fn = f.fieldname if isinstance(f, ReportFilter) else f.get("fieldname")
                    op = f.operator if isinstance(f, ReportFilter) else f.get("operator")
                    val = f.value if isinstance(f, ReportFilter) else f.get("value")
                    filters.append([ref_dt, fn, op, val])

            order_by = None
            if rd and rd.sort_by:
                order_by = f"{rd.sort_by} {rd.sort_order}"

            rows = frappe.get_list(
                ref_dt,
                fields=col_names,
                filters=filters,
                order_by=order_by,
                limit_page_length=limit,
            )
            if rows:
                return rows
        except Exception:
            pass

    # 2. Standalone / mock deterministic sample rows
    preview_rows: List[Dict[str, Any]] = []
    prefix = "".join(w[0] for w in ref_dt.split() if w).upper() or "DOC"
    if len(prefix) < 2:
        prefix = ref_dt[:3].upper()

    for i in range(1, limit + 1):
        row: Dict[str, Any] = {}
        for fn in col_names:
            fn_lower = fn.lower()
            if fn_lower == "name":
                row[fn] = f"{prefix}-2026-{1000 + i}"
            elif fn_lower in ("status", "docstatus"):
                row[fn] = "Submitted" if i % 2 == 1 else "Draft"
            elif "date" in fn_lower:
                row[fn] = f"2026-11-{i:02d}"
            elif any(k in fn_lower for k in ("grand_total", "net_total", "total", "amount", "rate", "price")):
                row[fn] = round(150.0 * i + 45.5, 2)
            elif "qty" in fn_lower:
                row[fn] = 10 * i
            elif "customer" in fn_lower:
                row[fn] = f"Customer {chr(64 + i)}"
            elif "item" in fn_lower:
                row[fn] = f"ITEM-{100 + i}"
            elif "company" in fn_lower:
                row[fn] = "Acme Corp"
            elif "owner" in fn_lower or "user" in fn_lower:
                row[fn] = f"user_{i}@example.com"
            else:
                row[fn] = f"Sample {fn} {i}"
        preview_rows.append(row)

    return preview_rows


# BPL-033 slice 5 A: the engine's own bookkeeping on a report row and on each of its child rows (readers). A save sets
# them, so they are never compared and never written back: the engine keeps a written `modified` as the time the row was
# read and refuses a save of an older one (frappe/model/document.py:717, :1014-1022), and it updates a child row by its
# name, silently doing nothing when that row is gone (:593-623, :2370-2395).
_REPORT_BOOKKEEPING = frozenset({"creation", "modified", "modified_by", "owner", "idx", "docstatus",
                                 "_user_tags", "_comments", "_assign", "_liked_by", "_seen", "__onload"})
_CHILD_ROW_BOOKKEEPING = frozenset({"name", "parent", "parenttype", "parentfield", "idx", "creation", "modified",
                                    "modified_by", "owner", "docstatus", "doctype"})


# BPL-033 slice E (#1120 point 5, ADR-0161 item 6): the stored outcome's keys that name a signed-in user: the user who sent
# the door call, who started an undo, who finished one, and who tried one and was given back. Kept on record, never told:
# an answer leaves them out and a replay of the apply key drops them all.
USER_KEYS = ("requested_by", "revert_started_by", "reverted_by", "failed_revert", "earlier_failed_reverts")


def signed_in_user(engine: Any) -> Optional[str]:
    """The signed-in user of the engine's server session (``engine``: the engine module as the caller imported it), or
    ``None`` (#979 Low 15). Never taken from the request. Whether it is a person or a service account depends on how the
    gateway signs in (adapter README)."""
    try:
        user = getattr(getattr(engine, "session", None), "user", None) if engine else None
    except Exception:
        user = None
    return user if isinstance(user, str) and user else None


# BPL-033 slice F (M1 of the slice E read; both founders' answer, ADR-0161 item 2): reader names that open a report to
# everybody (letter case and outer spaces folded). The door refuses them; an undo that puts them back says so.
OPEN_READERS = frozenset({"all", "guest"})


def readers_open(names: Any) -> bool:
    """True when ``names`` (reader role names, or the engine's reader rows ``{"role": name}``) leave the report readable
    by everybody: no reader at all, or "All" or "Guest" among them (slice F, M2 of the slice E read)."""
    rows = names if isinstance(names, list) else []
    folded = [(r.get("role") if isinstance(r, dict) else r) for r in rows]
    folded = [n.strip().casefold() for n in folded if isinstance(n, str) and n.strip()]
    return not folded or any(n in OPEN_READERS for n in folded)


# Slice F fix round (M2 of the slice F read; both founders: "a direct call names real roles, "All" and "Guest" are
# refused"): the door also refuses, by name, the engine's automatic roles "Desk User" (every staff member who signs in)
# and "Administrator". These two, and the rules on blanks, doubled names, letter case and hidden characters, are our
# strict reading of "real roles", not the founders' words.
_DOOR_AUTOMATIC_READERS = {"desk user": "every staff member who signs in could read the report",
                           "administrator": "a built-in role of the system, not one of your business's roles"}
_HIDDEN_CHARACTERS = ("Cc", "Cf", "Co", "Cn", "Zl", "Zp")


def _shown(name: str) -> str:
    """A reader name as an answer may show it: quoted, hidden characters written as codes, at most 60 characters."""
    out = "".join(f"\\u{ord(c):04x}" if unicodedata.category(c) in _HIDDEN_CHARACTERS
                  or (unicodedata.category(c) == "Zs" and c != " ") else c for c in name)
    return '"' + (out if len(out) <= 60 else out[:57] + "...") + '"'


def _folded(name: str) -> str:
    """A reader name compared as a person reads it: width and letter forms (NFKC), hidden characters dropped, outer
    spaces and letter case folded."""
    plain = "".join(c for c in unicodedata.normalize("NFKC", name) if unicodedata.category(c) not in _HIDDEN_CHARACTERS)
    return plain.strip().casefold()


def door_reader_refusals(roles: List[Any]) -> List[str]:
    """Slice F (M1 of the slice E read; M2 of the slice F read): one plain phrase per reader name of a door call that is
    refused before any lock, empty when none is: a name that is not text or is empty, blanks around it, a hidden or
    unusual space character in it, a name given twice, "All" or "Guest" (everybody), "Desk User" or "Administrator".
    Compared folded (`_folded`), so another width, letter case or a hidden character never passes as another name.
    Whether each name is a role the engine holds is read under the locks (`missing_roles`)."""
    out: List[str] = []
    seen: Set[str] = set()
    for role in roles:
        if not isinstance(role, str):
            out.append("a reader that is not a role name")
            continue
        folded = _folded(role)
        if not role.strip():
            out.append("an empty role name")
        elif role != role.strip():
            out.append(f"{_shown(role)} (blanks around the name)")
        elif any(unicodedata.category(c) in _HIDDEN_CHARACTERS or (unicodedata.category(c) == "Zs" and c != " ")
                 for c in role):
            out.append(f"{_shown(role)} (a hidden character in the name)")
        elif folded in OPEN_READERS:
            out.append(f"{_shown(role)} (everybody could read the report)")
        elif folded in _DOOR_AUTOMATIC_READERS:
            out.append(f"{_shown(role)} ({_DOOR_AUTOMATIC_READERS[folded]})")
        elif folded in seen:
            out.append(f"{_shown(role)} (named twice)")
        seen.add(folded)
    return out


def _reader_refusal(deployment_id: str, doctype: str, report_name: Any, start_time: float, why: List[str],
                    stage: str) -> Dict[str, Any]:
    """The door's answer to reader names it refuses: each named, in plain words; nothing was written."""
    return {
        "deployment_id": deployment_id,
        "status": "REJECTED",
        "success": False,
        "stage": stage,
        "disposition": "INVALID_REPORT_DEFINITION",
        "reason_code": "invalid_report_definition",
        "reason": ("A report can be shared only with roles of your own business, each named once. Not allowed: "
                   + "; ".join(why) + ". Nothing was written."),
        "doctype": doctype,
        "report_name": report_name,
        "execution_time_ms": round((time.perf_counter() - start_time) * 1000, 2),
    }


def _untold(outcome: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in outcome.items() if k not in USER_KEYS}


class ReportWriteNotStarted(Exception):
    """A guarded report write stopped before it wrote anything: its locking read failed, timed out or deadlocked, or
    (`ReportChangedSinceCheck`) found another row. Raised only before the write (slice D2, #979 M1)."""


class ReportChangedSinceCheck(ReportWriteNotStarted):
    """The report is no longer the row the revert checked (or it went away): nothing was written."""


def restorable_report(row: Dict[str, Any]) -> Dict[str, Any]:
    """A copy of a report row (the engine's `as_dict`, or its stored text form) that can be written over the current one:
    without the row's times and without the child rows' own names and places, so the save neither refuses it as stale
    nor updates child rows that no longer exist. The caller's row is not changed."""
    out = copy.deepcopy({k: v for k, v in row.items() if k not in ("creation", "modified", "modified_by")})
    for key, value in out.items():
        if isinstance(value, list) and all(isinstance(r, dict) for r in value):
            out[key] = [{k: v for k, v in r.items() if k not in _CHILD_ROW_BOOKKEEPING} for r in value]
    return out


def report_fingerprint(row: Dict[str, Any]) -> Dict[str, Any]:
    """What a report row holds, without the engine's bookkeeping (times, names, owner, places, document state): the
    same for the engine's `as_dict` and its stored text form. Reader rows (`roles`) count in any order; the rows of
    every other child table (columns, filters) count in their order. A field an engine upgrade adds reads as a change
    (the revert is then refused: fail closed). The key `custom_role_readers` (#979 M4, added by the adapter's
    `get_report_state` and `apply_report`) counts like any other value."""
    plain = json.loads(json.dumps(row, default=str))
    out: Dict[str, Any] = {}
    for key, value in plain.items():
        if key in _REPORT_BOOKKEEPING:
            continue
        if isinstance(value, list) and all(isinstance(r, dict) for r in value):
            value = [{k: v for k, v in r.items() if k not in _CHILD_ROW_BOOKKEEPING} for r in value]
            if key == "roles":
                value = sorted(value, key=lambda r: json.dumps(r, sort_keys=True))
        out[key] = value
    return out


# BPL-033 (ADR-0161 "Not covered", accents): the engine's store says two report names are one report by the collation of
# its report name column, which folds more than letter case and outer spaces (measured on the pinned MariaDB 11.4,
# `utf8mb4_unicode_ci`: accents, the sharp s, ligatures, full width, digits of every script, Arabic vowel marks and
# presentation forms, zero-width characters, every character outside the basic plane as one). Where our code asks "is
# this the same report" and "the same" refuses, `same_report_names` asks the store (the names without outer spaces and,
# where either has outer spaces, also as they are), joined with the fold we had (letter case and outer spaces). No
# Python fold can be as wide as the collation (about 3,500 characters of the
# basic plane fold in ways no simple rule copies), so `report_name_fold` stands in for the store only where there is
# none (the in-memory adapter, the simulated store); it joins some names the store keeps apart (Arabic letter forms,
# tatweel, a few Latin letters). Where "the same" lets us write (`report_owned_here`, `_report_ours`, the door's
# stored-name check) the compare stays exact; `report_differs_from_last_write` picks its deciding row by the exact
# name, and a newer row of another spelling the store counts as one makes the report "changed" (#1167 L1).
_NAME_FOLD_DROPPED = frozenset({"Mn", "Mc", "Me", "Cf", "Cc", "Co", "Cn"})
_NAME_FOLD_LETTERS = {
    "\u0671": "\u0627", "\u0672": "\u0627", "\u0673": "\u0627", "\u0675": "\u0627",  # alef forms (hamza marks drop too)
    "\u0649": "\u064a", "\u06cc": "\u064a", "\u06d0": "\u064a", "\u06d2": "\u064a",  # alef maqsura, Farsi ya: ya
    "\u0629": "\u0647", "\u06c0": "\u0647", "\u06be": "\u0647", "\u06c1": "\u0647",  # ta marbuta and ha forms: ha
    "\u06a9": "\u0643", "\u06aa": "\u0643",  # kaf forms
    "\u0640": "",  # tatweel
    "\u00e6": "ae", "\u0153": "oe", "\u00f8": "o", "\u0111": "d", "\u00f0": "d", "\u0142": "l", "\u0127": "h", "\u0131": "i",
    "\u00fe": "th", "\u0167": "t",
}
REPORT_NAME_COLLATION_SQL = ("SELECT CHARACTER_SET_NAME, COLLATION_NAME FROM information_schema.COLUMNS "
                             "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'tabReport' AND COLUMN_NAME = 'name'")
_SQL_WORD = re.compile(r"[A-Za-z0-9_]{1,64}")
_STORE_COMPARE_CHUNK = 100


def report_name_fold(name: str) -> str:
    """A report name as `same_report_names` folds it: letter case, compatibility forms (width, ligatures, presentation
    forms), every combining mark (accents, Arabic vowel marks, hamza above or below), hidden characters, digits of any
    script, the letter forms of `_NAME_FOLD_LETTERS`, and outer spaces."""
    out = []
    for c in unicodedata.normalize("NFKD", name.casefold()):
        cat = unicodedata.category(c)
        if cat in _NAME_FOLD_DROPPED:
            continue
        if cat == "Nd":
            c = str(unicodedata.decimal(c, c))
        elif cat == "Zs":
            c = " "
        out.append(_NAME_FOLD_LETTERS.get(c, c))
    return "".join(out).casefold().strip()


class ReportNamesNotCompared(LookupError):
    """BPL-033 (#1167 L1): raised by `report_differs_from_last_write` when the store could not be asked whether a newer
    row's name is the stored report's: never "unchanged" from the older row, never "changed" by a person. The door and
    the plan answer it as a failed lookup (`engine_unavailable`, nothing written)."""


def same_report_names(wanted: str, names: Any, sql: Any = None, unasked: Optional[List[str]] = None) -> Set[str]:
    """The names among ``names`` (other values are passed over) that are the same report as ``wanted``. With ``sql``
    (the engine store's query function): equal with letter case and outer spaces folded, or equal by the collation of
    the store's report name column, read from information_schema and asked once per 100 names, both sides without
    outer spaces and, where either has outer spaces, also as they are (one by either counts). A store that cannot be
    asked (a failed read, no or an odd collation, an odd answer) counts every name not yet matched as the same report:
    the refusing side (coordinator 378, 2026-12-29); those names are also added to ``unasked`` when it is given, so a
    caller can say that they were not compared. Without a store: equal by `report_name_fold`. Use it only where "the
    same" refuses."""
    texts = {n for n in (names or ()) if isinstance(n, str)}
    if sql is None:
        key = report_name_fold(wanted)
        return {n for n in texts if report_name_fold(n) == key}
    same = {n for n in texts if n.strip().casefold() == wanted.strip().casefold()}
    rest = sorted(texts - same)
    if not rest:
        return same
    try:
        found = sql(REPORT_NAME_COLLATION_SQL)
        if not (isinstance(found, (list, tuple)) and len(found) == 1 and len(found[0]) == 2
                and all(isinstance(v, str) and _SQL_WORD.fullmatch(v) for v in found[0])):
            raise LookupError("the store's report name collation could not be read")
        side = f"CONVERT(%s USING {found[0][0]}) COLLATE {found[0][1]}"
        for i in range(0, len(rest), _STORE_COMPARE_CHUNK):
            # #1167 L3: the stripped pair for every name, and the pair as it is where either side has outer spaces
            pairs = [(n, pair) for n in rest[i:i + _STORE_COMPARE_CHUNK] for pair in dict.fromkeys(
                [(wanted.strip(), n.strip()), (wanted, n)])]
            answer = sql("SELECT " + ", ".join(f"{side} = {side}" for _ in pairs),
                         tuple(v for _n, pair in pairs for v in pair))
            row = answer[0] if isinstance(answer, (list, tuple)) and len(answer) == 1 else None
            if not (isinstance(row, (list, tuple)) and len(row) == len(pairs)
                    and all(not isinstance(v, bool) and v in (0, 1) for v in row)):
                raise LookupError("the store's report name compare gave no clear answer")
            same.update(n for (n, _pair), equal in zip(pairs, row) if equal == 1)
    except Exception:
        logger.exception("the store could not compare report names; every one not yet matched counts as the same")
        if unasked is not None:
            unasked.extend(n for n in rest if n not in same)
        return same | set(rest)
    return same


def execute_report_deployment(
    db: Any,
    deployment_id: str,
    site_id: str,
    doctype: str,
    report_def: Dict[str, Any],
    user_roles: Optional[Union[List[str], Set[str]]] = None,
    **kwargs: Any,
) -> Dict[str, Any]:
    """
    Executes a Report Builder deployment under ADR-001 (Rev 2.3 §10, ADR-006):
    1. Verifies user roles against AUTHORIZED_REPORT_ROLES.
    2. Validates report definition schema, internal DocType protections, and SQL injection safety.
    3. Acquires bounded MariaDB GET_LOCK advisory lock (<= 64 chars).
    4. Evaluates idempotency key and hashes payload.
    5. Snapshots pre-existing report baseline in audit journal.
    6. Persists fail-closed prepare audit intent.
    7. Creates or updates native Frappe Report document with Report Builder JSON.
    8. Clears DocType cache.
    9. Persists durable APPLIED audit record and returns structured outcome.
    """
    start_time = time.perf_counter()

    # Step 1: Role verification
    if user_roles is None:
        try:
            if frappe and hasattr(frappe, "get_roles") and hasattr(frappe, "session") and hasattr(frappe.session, "user"):
                user_roles = frappe.get_roles(frappe.session.user)
        except Exception:
            pass
        if user_roles is None:
            user_roles = ["System Manager"]

    user_role_set = set(user_roles)
    if not user_role_set.intersection(AUTHORIZED_REPORT_ROLES):
        execution_time_ms = round((time.perf_counter() - start_time) * 1000, 2)
        if kwargs.get("raise_on_unauthorized"):
            if frappe and hasattr(frappe, "PermissionError"):
                raise frappe.PermissionError(
                    f"Unauthorized: Role {sorted(user_role_set)} lacks report deployment authority {sorted(AUTHORIZED_REPORT_ROLES)}."
                )
            raise PermissionError(
                f"Unauthorized: Role {sorted(user_role_set)} lacks report deployment authority {sorted(AUTHORIZED_REPORT_ROLES)}."
            )
        return {
            "deployment_id": deployment_id,
            "status": "REJECTED",
            "success": False,
            "stage": "AUTHORIZATION",
            "disposition": "UNAUTHORIZED_ROLE",
            "reason": (
                f"User roles {sorted(user_role_set)} lack required report deployment authority. "
                f"Required one of: {sorted(AUTHORIZED_REPORT_ROLES)}."
            ),
            "doctype": doctype,
            "execution_time_ms": execution_time_ms,
        }

    # Step 2: Validate report definition
    if isinstance(report_def, dict):
        rep_dict = dict(report_def)
        if "ref_doctype" not in rep_dict or not rep_dict["ref_doctype"]:
            rep_dict["ref_doctype"] = doctype
        try:
            rd = ReportDefinition(**rep_dict)
        except Exception:
            logger.exception("report definition failed schema validation for %s", deployment_id)
            execution_time_ms = round((time.perf_counter() - start_time) * 1000, 2)
            return {
                "deployment_id": deployment_id,
                "status": "REJECTED",
                "success": False,
                "stage": "VALIDATE",
                "disposition": "INVALID_REPORT_PAYLOAD",
                "reason_code": "invalid_report_payload",
                "reason": "The report definition did not pass schema validation.",
                "doctype": doctype,
                "execution_time_ms": execution_time_ms,
            }
    else:
        rd = report_def

    val_result = validate_report_definition(rd, db=db)
    if not val_result.is_valid:
        execution_time_ms = round((time.perf_counter() - start_time) * 1000, 2)
        return {
            "deployment_id": deployment_id,
            "status": "REJECTED",
            "success": False,
            "stage": "VALIDATE",
            "disposition": "INVALID_REPORT_DEFINITION",
            "reason_code": "invalid_report_definition",
            "reason": "; ".join(val_result.errors),
            "errors": val_result.errors,
            "warnings": val_result.warnings,
            "doctype": doctype,
            "report_name": rd.report_name,
            "execution_time_ms": execution_time_ms,
        }

    # #979 M2 / #1042 review, item 4 (ADR-0161): the locks and the hold check below cover `doctype` only, so the direct endpoint
    # refuses a definition on another record type before any lock or intent, for a new report as for an existing one.
    if kwargs.get("refuse_unowned_report") is True and rd.ref_doctype != doctype:
        logger.warning("report deployment %s refused before any lock: report_other_record_type (%s)", deployment_id,
                       doctype)
        return {
            "deployment_id": deployment_id,
            "status": "REJECTED",
            "success": False,
            "stage": "VALIDATE",
            "disposition": "REPORT_OTHER_RECORD_TYPE",
            "reason_code": "report_other_record_type",
            "reason": "The report definition names another record type than the call; nothing was written.",
            "doctype": doctype,
            "report_name": rd.report_name,
            "execution_time_ms": round((time.perf_counter() - start_time) * 1000, 2),
        }

    # BPL-033 slice E (#1120 point 4): the direct endpoint never makes or changes a report everybody can read. Its roles
    # left out (the definition's default is "All"), empty or blank (the engine opens a report with no reader to all) are
    # refused before any lock or intent, for a new report as for an update, as the plan path refuses a report with none.
    door = kwargs.get("refuse_unowned_report") is True
    if door and not ("roles" in rd.model_fields_set and any(isinstance(r, str) and r.strip() for r in rd.roles)):
        logger.warning("report deployment %s refused before any lock: no reader role (%s)", deployment_id, doctype)
        return {
            "deployment_id": deployment_id,
            "status": "REJECTED",
            "success": False,
            "stage": "VALIDATE",
            "disposition": "INVALID_REPORT_DEFINITION",
            "reason_code": "invalid_report_definition",
            "reason": "The report definition names no reader role; nothing was written.",
            "doctype": doctype,
            "report_name": rd.report_name,
            "execution_time_ms": round((time.perf_counter() - start_time) * 1000, 2),
        }
    # Slice F (M1 of the slice E read; the partner's answer, ADR-0161 item 2): each reader is named once and exactly;
    # "All", "Guest", blanks around a name or a doubled name are refused before any lock, a change too.
    # Slice F fix round (M2 of the slice F read): "Desk User", "Administrator" and a hidden character too, each by name.
    refused_readers = door_reader_refusals(list(rd.roles)) if door else []
    if refused_readers:
        logger.warning("report deployment %s refused before any lock: %d reader name(s) not allowed (%s)",
                       deployment_id, len(refused_readers), doctype)
        return _reader_refusal(deployment_id, doctype, rd.report_name, start_time, refused_readers, "VALIDATE")
    # Slice E (#1120 point 5): every outcome the door stores after its intent names the signed-in user; answers do not.
    requested_by = {"requested_by": signed_in_user(frappe)} if door else {}

    # Step 3: Site-scoped idempotency lock, then the target lock (both <= 64 chars, §7.2), a fresh read view
    # after them, and a lookup that fails blocks (CE-SEC-011: the single-field path's discipline).
    lock_wait_seconds = int(kwargs.get("lock_wait_seconds", 5))
    idempotency_key = kwargs.get("idempotency_key") or f"idemp-{deployment_id}"
    held: List[str] = []
    try:
        locked = acquire_scoped_locks(db, held, site_id, doctype, idempotency_key, lock_wait_seconds)
        if locked is not None:
            code, reason = locked
            return {
                "deployment_id": deployment_id,
                "status": "REJECTED",
                "success": False,
                "stage": "ACQUIRE",
                "disposition": "LOCK_CONTENTION_OR_TIMEOUT",
                "reason_code": code,
                "reason": reason,
                "doctype": doctype,
                "report_name": rd.report_name,
                "execution_time_ms": round((time.perf_counter() - start_time) * 1000, 2),
            }

        failed_view = begin_fresh_read_view_checked(db)
        if failed_view:
            return engine_refusal(blocked_response(failed_view), deployment_id, "ENGINE_UNAVAILABLE", start_time,
                                  doctype=doctype)

        # Step 4: Idempotency Binding Check (§7.1)
        payload_hash = compute_canonical_payload_hash(site_id, doctype, rd.model_dump())

        try:
            existing = db.get_existing_deployment_by_idempotency(site_id, idempotency_key)
        except Exception:
            logger.exception("durable idempotency lookup failed for %s", deployment_id)
            return engine_refusal(blocked_response("idempotency"), deployment_id, "ENGINE_UNAVAILABLE", start_time,
                                  doctype=doctype)
        if existing is not None:
            if not isinstance(existing, dict) or not isinstance(existing.get("outcome"), dict):
                logger.error("the stored outcome for %s is not the expected shape", deployment_id)
                return engine_refusal(blocked_response("idempotency"), deployment_id, "ENGINE_UNAVAILABLE",
                                      start_time, doctype=doctype)
            if existing.get("payload_hash") != payload_hash:
                raise IdempotencyConflictError(
                    f"IDEMPOTENCY_CONFLICT: Key '{idempotency_key}' was already used with a different payload."
                )
            # no user is told to a retry: the door's, nor a later revert's (#979 Low 15, #1127 round 2 N1, slice E)
            cached_outcome = _untold(dict(existing["outcome"]))
            cached_outcome["execution_time_ms"] = round((time.perf_counter() - start_time) * 1000, 2)
            return cached_outcome

        # Slice F fix round (M2 of the slice F read; both founders: "a direct call names real roles"): under the locks,
        # before any intent, each reader must be a role the engine holds under exactly that name (`missing_roles`: the
        # stored name read back, compared exactly, so a name the database matches in another width or case is refused).
        # A missing or failed read refuses (`engine_unavailable`); nothing is written either way.
        if door:
            missing_roles = getattr(db, "missing_roles", None)
            try:
                if not callable(missing_roles):
                    raise LookupError("the adapter has no role lookup")
                missing = missing_roles(list(rd.roles))
                if not isinstance(missing, list) or not all(isinstance(m, str) and m in rd.roles for m in missing):
                    raise LookupError("the role lookup gave no clear answer")
            except Exception:
                logger.exception("the role lookup failed for %s", deployment_id)
                return engine_refusal(blocked_response("reader role"), deployment_id, "ENGINE_UNAVAILABLE", start_time,
                                      doctype=doctype)
            if missing:
                logger.warning("report deployment %s refused before any write: %d reader role(s) not held (%s)",
                               deployment_id, len(missing), doctype)
                return _reader_refusal(deployment_id, doctype, rd.report_name, start_time,
                                       [f"{_shown(m)} (no such role in your business)" for m in missing], "INSPECT")

        # Step 4.5: Target DocType recovery state gate (§8.1)
        try:
            target_blocked = bool(
                hasattr(db, "is_target_in_recovery_required") and db.is_target_in_recovery_required(site_id, doctype))
        except Exception:
            logger.exception("durable recovery lookup failed for %s", deployment_id)
            return engine_refusal(blocked_response("recovery"), deployment_id, "ENGINE_UNAVAILABLE", start_time,
                                  doctype=doctype)
        if target_blocked:
            execution_time_ms = round((time.perf_counter() - start_time) * 1000, 2)
            return {
                "deployment_id": deployment_id,
                "status": "RECOVERY_REQUIRED",
                "success": False,
                "stage": "INSPECT",
                "disposition": "TARGET_IN_RECOVERY_REQUIRED",
                "reason": f"Target '{doctype}' has an unresolved RECOVERY_REQUIRED state; deployments blocked.",
                "execution_time_ms": execution_time_ms,
            }

        # Step 5: Snapshot pre-existing report baseline
        prev_report = None
        if hasattr(db, "get_report") and callable(getattr(db, "get_report", None)):
            prev_report = db.get_report(rd.report_name)
        elif frappe and hasattr(frappe, "db") and hasattr(frappe.db, "exists"):
            # BPL-033 slice 5 A: a failed read raises (no intent exists yet); never "no report before".
            if frappe.db.exists("Report", rd.report_name):
                prev_report = frappe.get_doc("Report", rd.report_name).as_dict()

        # #979 M4: the direct report endpoint (`apply_report_change`, which alone sets `refuse_unowned_report`) never writes
        # over a report a person made or one that is not a Report Builder report. Under the locks, on the Step 5 read,
        # before any intent: the report must be one a report deployment of this site made (`report_owned_here`, decided
        # from the deployment records) under exactly the requested name, and on exactly the requested record type. Fixed
        # codes and texts, nothing of the report's content; a missing or failed ownership read refuses too
        # (`engine_unavailable`).
        # ADR-0161 (#1042 review, question 2; #1064 round 1, Medium 1): a report the adapter made or changed is changed
        # only through a plan and its approval, also when a person deleted or renamed it since: refused when an adapter
        # deployment names it (`report_named_by_adapter`), for a new name too, before the ownership check. Asked with the
        # stored name when the report exists (Low 6). Exactly True refuses, exactly False goes on; anything else, a
        # missing or a failed lookup refuses as unreadable (`engine_unavailable`).
        if kwargs.get("refuse_unowned_report") is True:
            by_adapter = getattr(db, "report_named_by_adapter", None)
            try:
                if not callable(by_adapter):
                    raise LookupError("the adapter has no adapter-deployment lookup")
                asked = prev_report.get("name") if isinstance(prev_report, dict) and prev_report else rd.report_name
                if prev_report and not isinstance(asked, str):
                    raise LookupError("the stored report has no name")
                adapter_report = by_adapter(site_id, asked)
                # #1167 L4: True only because the store could not compare the names: refused as before, with the same
                # code; the text says why
                uncompared = adapter_report is True and getattr(db, "report_names_not_compared", False) is True
                if adapter_report is not True and adapter_report is not False:
                    raise LookupError("the adapter-deployment lookup gave no clear answer")
                # ADR-0161 (slice D, must-close): a plan's report step held with no report named may be this report
                # on another record type, past the hold check above; refused while one exists on the site.
                unnamed = adapter_report or db.adapter_report_held_unnamed(site_id)
                if unnamed is not True and unnamed is not False:
                    raise LookupError("the held plan step lookup gave no clear answer")
            except DurableEvidenceError:
                # slice D: a stored record that cannot be read (one plan row of the site) refuses every call until
                # it is repaired; the text says so, and that sending the call again will not help.
                logger.exception("a deployment record of the site cannot be read (%s)", deployment_id)
                return engine_refusal({**blocked_response("report ownership"), "reason": (
                    "A stored deployment record of this site cannot be read; the engine owner must repair it. Sending "
                    "the call again will not help. Nothing was written.")},
                    deployment_id, "ENGINE_UNAVAILABLE", start_time, doctype=doctype)
            except Exception:
                logger.exception("the adapter-deployment lookup failed for %s", deployment_id)
                return engine_refusal(blocked_response("report ownership"), deployment_id, "ENGINE_UNAVAILABLE",
                                      start_time, doctype=doctype)
            if adapter_report is True:
                logger.warning("report deployment %s refused before any write: report_plan_only (%s)", deployment_id,
                               doctype)
                return {
                    "deployment_id": deployment_id,
                    "status": "REJECTED",
                    "success": False,
                    "stage": "INSPECT",
                    "disposition": "REPORT_PLAN_ONLY",
                    "reason_code": "report_plan_only",
                    "reason": (("The report names could not be compared with the reports made through a plan just "
                                "now, so this report was not changed. Nothing was written; try again in a moment.")
                               if uncompared else
                               ("This report was made or changed through a plan; change it through a new plan and its "
                                "approval. Nothing was written.")
                               if not isinstance(asked, str) or asked == rd.report_name else
                               # BPL-033 (accents): the stored report is held under another spelling; both are named
                               (f"The system holds this report as {_shown(asked)}, which it counts as the same name as "
                                f"{_shown(rd.report_name)}; it was made or changed through a plan. Change it through a "
                                "new plan and its approval. Nothing was written.")),
                    "doctype": doctype,
                    "report_name": rd.report_name,
                    "execution_time_ms": round((time.perf_counter() - start_time) * 1000, 2),
                }
            if unnamed is True:
                logger.warning("report deployment %s refused before any write: recovery_hold (%s)", deployment_id,
                               doctype)
                return {
                    "deployment_id": deployment_id,
                    "status": "REJECTED",
                    "success": False,
                    "stage": "INSPECT",
                    "disposition": "PLAN_REPORT_STEP_HELD",
                    "reason_code": "recovery_hold",
                    "reason": ("A report step of a plan on this site is in progress or held and its record names no "
                               "report; nothing was written. Try again when it has finished or been recovered."),
                    "doctype": doctype,
                    "report_name": rd.report_name,
                    "execution_time_ms": round((time.perf_counter() - start_time) * 1000, 2),
                }

        if kwargs.get("refuse_unowned_report") is True and prev_report:
            owned = getattr(db, "report_owned_here", None)
            try:
                if not callable(owned):
                    raise LookupError("the adapter has no report ownership lookup")
                ours = (isinstance(prev_report, dict) and prev_report.get("name") == rd.report_name
                        and owned(site_id, prev_report) is True)
            except Exception:
                logger.exception("the report ownership lookup failed for %s", deployment_id)
                return engine_refusal(blocked_response("report ownership"), deployment_id, "ENGINE_UNAVAILABLE",
                                      start_time, doctype=doctype)
            if not ours:
                logger.warning("report deployment %s refused before any write: report_not_ours (%s)", deployment_id,
                               doctype)
                return {
                    "deployment_id": deployment_id,
                    "status": "REJECTED",
                    "success": False,
                    "stage": "INSPECT",
                    "disposition": "REPORT_NOT_OURS",
                    "reason_code": "report_not_ours",
                    "reason": (("A report of this name exists that no report deployment here made, or that is not a "
                                "Report Builder report; nothing was written.")
                               if not isinstance(prev_report, dict) or prev_report.get("name") == rd.report_name else
                               # BPL-033 (accents): a stored report the engine counts as the same name, spelled otherwise
                               (f"The system already holds the report {_shown(str(prev_report.get('name')))}, which it "
                                f"counts as the same name as {_shown(rd.report_name)}; that report is not changed under "
                                "another spelling. Nothing was written.")),
                    "doctype": doctype,
                    "report_name": rd.report_name,
                    "execution_time_ms": round((time.perf_counter() - start_time) * 1000, 2),
                }
            # #1042 round 1 (Medium 1): the locks and the hold check above cover `doctype` only, so our report must
            # already be on exactly the requested type: its stored record type equals `doctype` (and so the
            # definition's `ref_doctype`, refused above when it differs). Otherwise a call naming another type would
            # move it past a hold on its own.
            stored_type = prev_report.get("ref_doctype")
            if stored_type != doctype:
                logger.warning("report deployment %s refused before any write: report_other_record_type (%s)",
                               deployment_id, doctype)
                return {
                    "deployment_id": deployment_id,
                    "status": "REJECTED",
                    "success": False,
                    "stage": "INSPECT",
                    "disposition": "REPORT_OTHER_RECORD_TYPE",
                    "reason_code": "report_other_record_type",
                    "reason": ("The report of this name is on another record type than the one requested; nothing "
                               "was written."),
                    "doctype": doctype,
                    "report_name": rd.report_name,
                    "execution_time_ms": round((time.perf_counter() - start_time) * 1000, 2),
                }
            # #1042 round 2 (Eldon's item 2; Q-960 option 1, both founders: stop, say so, the owner chooses): an old
            # record outlives its report, so our report must still be what our newest deployment of it left there
            # (`report_differs_from_last_write`, compared as the revert compares). A person's change or replacement is
            # refused, and so is a deciding record with nothing to compare (`report_unverifiable`). Before any intent.
            last = getattr(db, "report_differs_from_last_write", None)
            try:
                if not callable(last):
                    raise LookupError("the adapter has no report comparison")
                differs = last(site_id, prev_report)
            except Exception:
                logger.exception("the report comparison failed for %s", deployment_id)
                return engine_refusal(blocked_response("report ownership"), deployment_id, "ENGINE_UNAVAILABLE",
                                      start_time, doctype=doctype)
            if differs is not False:
                code = "report_changed" if differs is True else "report_unverifiable"
                logger.warning("report deployment %s refused before any write: %s (%s)", deployment_id, code, doctype)
                return {
                    "deployment_id": deployment_id,
                    "status": "REJECTED",
                    "success": False,
                    "stage": "INSPECT",
                    "disposition": ("REPORT_CHANGED_SINCE_DEPLOYMENT" if differs is True
                                    else "REPORT_NOT_VERIFIABLE"),
                    "reason_code": code,
                    "reason": ("The report was changed after its last deployment wrote it; it was left as it is and "
                               "nothing was written." if differs is True else
                               "The last deployment of this report did not record what it wrote, so a change since "
                               "cannot be ruled out; nothing was written."),
                    "doctype": doctype,
                    "report_name": rd.report_name,
                    "execution_time_ms": round((time.perf_counter() - start_time) * 1000, 2),
                }

        baseline_snapshot: Dict[str, Any] = {
            "had_existing_report": bool(prev_report),
            "previous_report_name": rd.report_name if prev_report else None,
            "previous_report_data": prev_report,
            "deployed_report_name": rd.report_name,
        }

        prepare_record = {
            "deployment_id": deployment_id,
            "idempotency_key": idempotency_key,
            "payload_hash": payload_hash,
            "site_id": site_id,
            "doctype": doctype,
            "fieldname": None,
            "deployment_type": "report",
            "report_name": rd.report_name,
            "baseline_snapshot": baseline_snapshot,
            "status": "PREPARED",
        }

        # What the apply will write, as committed now (under the locks): a failed apply is clean only if it reads
        # the same afterwards.
        target_before = read_apply_target(db, "report", doctype, rd.report_name)

        # The session lock-wait timeout is set and read back BEFORE any intent exists: if it is not effective
        # nothing is written and nothing runs (CE-SEC-008).
        if not set_lock_wait_timeout_checked(db, lock_wait_seconds):
            return engine_refusal(TIMEOUT_NOT_EFFECTIVE, deployment_id, "LOCK_TIMEOUT_NOT_EFFECTIVE", start_time,
                                  doctype=doctype)

        # Fail-closed prepare audit. Slice E: the door's intent row names its user (`_insert_audit_row`; in memory the
        # record keeps it), so a crash or a lost final record before its outcome still says who.
        if requested_by.get("requested_by"):
            prepare_record["requested_by"] = requested_by["requested_by"]
            db.intent_requested_by = requested_by["requested_by"]
        try:
            db.persist_prepare_and_audit_intent(prepare_record)
        except Exception:
            logger.exception("could not persist the deployment intent for %s", deployment_id)
            execution_time_ms = round((time.perf_counter() - start_time) * 1000, 2)
            return {
                "deployment_id": deployment_id,
                "status": "FAILED_CLEAN",
                "success": False,
                "stage": "PREPARE",
                "disposition": "AUDIT_PREPARE_FAILED",
                "reason_code": "audit_prepare_failed",
                "reason": "Fail-closed: Could not persist deployment/audit intent.",
                "doctype": doctype,
                "execution_time_ms": execution_time_ms,
            }

        # Step 6: Format Frappe Report Builder JSON
        columns_json = [
            [c.fieldname if isinstance(c, ReportColumn) else c["fieldname"], rd.ref_doctype]
            for c in rd.columns
        ]
        filters_json = [
            [
                rd.ref_doctype,
                f.fieldname if isinstance(f, ReportFilter) else f["fieldname"],
                f.operator if isinstance(f, ReportFilter) else f["operator"],
                f.value if isinstance(f, ReportFilter) else f["value"],
                0,
            ]
            for f in rd.filters
        ]

        chart_args = None
        if rd.chart:
            cd = rd.chart if isinstance(rd.chart, dict) else rd.chart.model_dump()
            chart_args = {
                "chart_type": cd.get("chart_type"),
                "x_field": cd.get("x_field"),
                "y_fields": cd.get("y_fields", []),
            }

        sort_by_str = rd.sort_by
        if sort_by_str and "." not in sort_by_str:
            sort_by_str = f"{rd.ref_doctype}.{sort_by_str}"

        report_json = {
            "columns": columns_json,
            "filters": filters_json,
            "sort_by": sort_by_str,
            "sort_order": rd.sort_order.upper() if rd.sort_order else "DESC",
            "add_total_row": 1 if rd.add_total_row else 0,
            "chart_args": chart_args,
        }

        report_doc_dict = {
            "doctype": "Report",
            "report_name": rd.report_name,
            "ref_doctype": rd.ref_doctype,
            "report_type": "Report Builder",
            "is_standard": "No",
            "module": "Change Engine",
            "disabled": 0,
            "add_total_row": 1 if rd.add_total_row else 0,
            "json": json.dumps(report_json),
            "roles": [{"role": r} for r in rd.roles if r],
        }

        # BPL-033 slice 4 (#953 fix round 1, residual 1): the locks are advisory, so a desk save could land between the
        # Step 5 read and this write. Ask the db adapter, where it offers it (`report_changed`), to read the report again
        # just before the write, as a locking read, and refuse when it is no longer the Step 5 row (`REPORT_CHANGED`).
        # Fix round 1 (M2): a re-read that fails, times out, deadlocks or reads a time it cannot compare saw no change, so
        # it has its own disposition (`REPORT_REREAD_FAILED`) and the owner is never told of a hand change. The session is
        # settled first (a deadlock rolls the transaction back); nothing was written, so the outcome is clean, and it is
        # still finalized, so the intent leaves no hold. A session that cannot be relied on is held, never finalized.
        report_changed = getattr(db, "report_changed", None)
        if callable(report_changed):
            try:
                disposition = "REPORT_CHANGED" if report_changed(rd.report_name, prev_report if isinstance(prev_report, dict)
                                                                 else None) else None
            except Exception:
                logger.exception("the report %s could not be read again before the write", deployment_id)
                disposition = "REPORT_REREAD_FAILED"
                if not settle_apply(db, failed=True):
                    return engine_refusal(session_discarded_response(), deployment_id, "SESSION_DISCARDED", start_time,
                                          doctype=doctype)
            if disposition:
                changed = disposition == "REPORT_CHANGED"
                outcome = {
                    "deployment_id": deployment_id,
                    "status": "FAILED_CLEAN",
                    "success": False,
                    "stage": "APPLY",
                    "disposition": disposition,
                    "reason_code": "report_changed" if changed else "report_reread_failed",
                    "reason": ("The report changed after it was read; nothing was written." if changed
                               else "The report could not be read again before the write; nothing was written."),
                    "doctype": doctype,
                    "report_name": rd.report_name,
                    "execution_time_ms": round((time.perf_counter() - start_time) * 1000, 2),
                }
                try:
                    db.persist_final_outcome_and_audit(deployment_id, {"payload_hash": payload_hash,
                                                                       "outcome": {**outcome, **requested_by}})
                except Exception:
                    logger.exception("finalization of %s failed after a refused write", deployment_id)
                    outcome = _untold(hold_failed_finalization(db, deployment_id, payload_hash,
                                                               {**outcome, **requested_by}))
                return outcome

        # Step 7: Create or update Report document
        apply_error = None
        written = None
        try:
            if hasattr(db, "apply_report") and callable(getattr(db, "apply_report", None)):
                written = db.apply_report(rd.report_name, report_doc_dict)
            elif frappe and hasattr(frappe, "get_doc"):
                if frappe.db.exists("Report", rd.report_name):
                    r_doc = frappe.get_doc("Report", rd.report_name)
                    r_doc.update(report_doc_dict)
                    r_doc.disabled = 0
                    r_doc.save(ignore_permissions=True)
                else:
                    r_doc = frappe.get_doc(report_doc_dict)
                    r_doc.insert(ignore_permissions=True)
                if hasattr(frappe.db, "commit"):
                    frappe.db.commit()
        except Exception:
            # The raw error stays in the log.
            logger.exception("Report apply for %s raised", deployment_id)
            apply_error = "apply_failed"

        # A failed apply leaves uncommitted writes: they are rolled back before any outcome is recorded, and a
        # session that cannot be relied on is never finalized (the intent stays as the hold).
        if not settle_apply(db, failed=bool(apply_error)):
            return engine_refusal(session_discarded_response(), deployment_id, "SESSION_DISCARDED", start_time,
                                  doctype=doctype, report_name=rd.report_name)

        # Step 8: Clear DocType cache
        try:
            if hasattr(db, "clear_doctype_cache") and callable(getattr(db, "clear_doctype_cache", None)):
                db.clear_doctype_cache(doctype)
            if frappe and hasattr(frappe, "clear_cache"):
                frappe.clear_cache(doctype=doctype)
        except Exception:
            pass

        execution_time_ms = round((time.perf_counter() - start_time) * 1000, 2)

        if apply_error:
            # A failure is clean only when the target reads back as it was before the intent (the commit of a
            # write that raised may still have gone through).
            clean = target_unchanged(target_before, read_apply_target(db, "report", doctype, rd.report_name))
            outcome = {
                "deployment_id": deployment_id,
                "status": "FAILED_CLEAN" if clean else "RECOVERY_REQUIRED",
                "success": False,
                "stage": "APPLY",
                "disposition": "REPORT_APPLY_FAILED",
                "reason_code": apply_error,
                "reason": ("The report could not be applied; the details are in the server log." if clean else
                           "The report apply failed and its effect could not be ruled out; the deployment is held "
                           "for recovery."),
                "doctype": doctype,
                "report_name": rd.report_name,
                "execution_time_ms": execution_time_ms,
            }
        else:
            outcome = {
                "deployment_id": deployment_id,
                "status": "APPLIED",
                "success": True,
                "stage": "FINALIZE",
                "disposition": "REPORT_BUILDER_DEPLOYED",
                "doctype": doctype,
                "report_name": rd.report_name,
                "report_url": f"/app/query-report/{rd.report_name}",
                "columns_count": len(rd.columns),
                "filters_count": len(rd.filters),
                "baseline_snapshot": baseline_snapshot,
                # BPL-033 slice 5 A: the row as this deployment wrote it, so its revert can refuse a report changed
                # since (`report_fingerprint`); None when the writer did not return it (the revert then refuses).
                "written_report": report_fingerprint(written) if isinstance(written, dict) else None,
                "execution_time_ms": execution_time_ms,
            }

        # Step 9: Persist final outcome & audit
        try:
            db.persist_final_outcome_and_audit(
                deployment_id,
                {"payload_hash": payload_hash, "outcome": {**outcome, **requested_by},
                 "baseline_snapshot": baseline_snapshot},
            )
        except Exception:
            logger.exception("finalization of %s failed after the apply ran", deployment_id)
            outcome = _untold(hold_failed_finalization(db, deployment_id, payload_hash, {**outcome, **requested_by}))

        return outcome

    finally:
        if requested_by.get("requested_by"):
            db.intent_requested_by = None
        release_scoped_locks(db, held)
