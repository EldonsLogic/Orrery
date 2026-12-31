"""Pure bounded validation and reconciliation. No source value is repaired."""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import re
import unicodedata
from decimal import Context, Decimal, ROUND_HALF_UP, localcontext

from services.discovery.prevalidate.checks import parse_date

from .errors import NAME_ROUTE_MESSAGES, ImportFailure
from .upstream import MAX_PREVALIDATION_ROWS, check_report as _check_report, verify_upstream as _verify_upstream

MASTER_FIELDS = {
    "Customer": {"customer_code", "customer_name", "customer_type", "customer_group", "territory", "tax_id"},
    "Supplier": {"supplier_code", "supplier_name", "supplier_type", "supplier_group", "tax_id"},
    "Item": {"item_code", "item_name", "item_group", "stock_uom"},
    "Warehouse": {"warehouse_name", "parent_warehouse"},
    "Account": {"account_number", "account_name", "parent_account", "account_type"},
}
KEYS = {"Customer": ("customer_code", "customer_name"), "Supplier": ("supplier_code", "supplier_name"),
        "Item": ("item_code",), "Warehouse": ("warehouse_name",), "Account": ("account_number", "account_name")}
OPENING_FIELDS = {
    "TrialBalance": {"account", "account_type", "debit", "credit"},
    "AR": {"customer", "amount", "due_date"}, "AP": {"supplier", "amount", "due_date"},
    "Stock": {"item_code", "warehouse", "qty", "amount"},
}
OPTIONAL_OPENING_FIELDS = {"AR": {"account"}, "AP": {"account"}, "Stock": {"account"}}
CONTROL_TYPES = {"AR": "Receivable", "AP": "Payable", "Stock": "Stock"}
# Point 6 of the switch-on list (partner, 2026-12-31, "A as recommended for all opened cards", #950 comment
# 8253059538): every opening invoice line states its own due date; a missing one is refused, never filled in.
DUE_DATE_LISTS = frozenset({"AR", "AP"})
QTY_PLACES = 2  # Q-557, Q-514 (b): the stock ledger keeps quantities to 2 decimals (#952 M1)
MAX_BATCH_ID = 140  # #952 Low 3: the live store keeps a batch id in 140 characters (live_schema.py)
OPENING_LINKS = {
    "TrialBalance": (("account", "Account"),),
    "AR": (("customer", "Customer"),),
    "AP": (("supplier", "Supplier"),),
    "Stock": (("item_code", "Item"), ("warehouse", "Warehouse")),
}
FORMULA = ("=", "+", "-", "@", "\t", "\r")
# Q-556: these five marks are default-ignorable, so they are refused in codes and names alike.
ARABIC_FORMAT_MARKS = frozenset({"\u200c", "\u200d", "\u200e", "\u200f", "\u061c"})
# Unicode 15.0 Default_Ignorable_Code_Point ranges (DerivedCoreProperties.txt).
DEFAULT_IGNORABLE_RANGES = (
    (0x00AD, 0x00AD),
    (0x034F, 0x034F),
    (0x061C, 0x061C),
    (0x115F, 0x1160),
    (0x17B4, 0x17B5),
    (0x180B, 0x180F),
    (0x200B, 0x200F),
    (0x202A, 0x202E),
    (0x2060, 0x206F),
    (0x3164, 0x3164),
    (0xFE00, 0xFE0F),
    (0xFEFF, 0xFEFF),
    (0xFFA0, 0xFFA0),
    (0xFFF0, 0xFFF8),
    (0x1BCA0, 0x1BCA3),
    (0x1D173, 0x1D17A),
    (0xE0000, 0xE0FFF),
)
# Q-556: symbols that render blank yet are neither whitespace nor default-ignorable.
# Non-exhaustive (UNVERIFIED completeness); unassigned, private-use and surrogate code points are refused too.
BLANK_RENDERING = frozenset({"\u2800", "\U0001D159", "\uFFFC", "\U00013441", "\U00013442"})
# Unicode 17 assigns U+20C1 SAUDI RIYAL SIGN; Python 3.12 still reports it unassigned, so it passes by name.
ALLOWED_UNASSIGNED = frozenset({"\u20c1"})
# Q-556: code twins compare after case folding, collapsing space runs and folding decimal digits
# (every Unicode Nd digit, Arabic-Indic and Extended Arabic-Indic included) to ASCII.
CODE_KEY_FIELDS = frozenset({"customer_code", "supplier_code", "item_code", "warehouse_name", "account_number"})
NAME_TEXT_FIELDS = frozenset({
    "customer_name", "customer_type",
    "supplier_name", "supplier_type",
    "item_name", "account_name",
})
ACCOUNT_TYPES = {"Receivable", "Payable", "Stock", "Other"}
MAX_BYTES = 2_000_000
# UNVERIFIED minor units from ISO 4217 (SIX Maintenance Agency, List One).
CURRENCY_MINOR_UNITS = {"SAR": 2, "AED": 2, "EGP": 2, "QAR": 2, "USD": 2, "EUR": 2, "GBP": 2}
CURRENCIES = frozenset(CURRENCY_MINOR_UNITS)


def fail(code="IMP-SCHEMA"):
    """Raise only a stable domain code across the untrusted input boundary."""
    raise ImportFailure(code)


def twin(entity, *rows, existing=False):
    """IMP-DUPLICATE naming the list and 1-based row numbers only (no value, no sheet name)."""
    where = {"list": entity, "rows": list(rows)}
    if existing:
        where["existing"] = True  # the other record is already stored
    raise ImportFailure("IMP-DUPLICATE", duplicate=where)


def at(exc, where):
    """Eldon D4: add where a refusal sits (list, 1-based row, schema field; never a value) unless it says so already."""
    if exc.duplicate is not None or (exc.where is not None and "list" in exc.where):
        return exc
    return ImportFailure(exc.code, where={**where, **(exc.where or {})}, report_counts=exc.report_counts)


def invisible(code):
    """Eldon D13: the cell holds a sign that does not show (hidden mark, format or control sign, blank symbol)."""
    raise ImportFailure(code, where={"invisible": True})


def canonical(value) -> str:
    """Stable JSON; Decimal values remain exact strings, never floats."""
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
                      default=lambda v: format(v, "f") if isinstance(v, Decimal) else fail(), allow_nan=False)


_PLAIN_TYPES = frozenset({str, dict, list, tuple, Decimal, int, float, bool, type(None)})


def bounded(value, *, depth=0, budget=None):
    """Bound depth, node count, and bytes before copying or hashing input."""
    budget = [0, 0] if budget is None else budget
    budget[0] += 1
    if depth > 12 or budget[0] > 200_000:
        fail("IMP-LIMIT")
    if type(value) not in _PLAIN_TYPES:
        fail()  # exact built-in types only: a subclass could answer differently on a later read
    if isinstance(value, str):
        try:
            budget[1] += len(value.encode("utf-8"))
        except UnicodeEncodeError:
            fail()  # a lone surrogate, e.g. from a JSON "\ud800" escape
    elif isinstance(value, dict):
        for k, v in value.items():
            if not isinstance(k, str):
                fail()
            bounded(k, depth=depth + 1, budget=budget)
            bounded(v, depth=depth + 1, budget=budget)
    elif isinstance(value, (list, tuple)):
        for v in value:
            bounded(v, depth=depth + 1, budget=budget)
    elif isinstance(value, Decimal):
        if not value.is_finite() or len(value.as_tuple().digits) > 38 or abs(value.as_tuple().exponent) > 38:
            fail("IMP-NUMBER")
    elif isinstance(value, int):
        if value.bit_length() > 128:
            fail("IMP-NUMBER")
    elif value is not None and not isinstance(value, (float, bool)):
        fail()
    if budget[1] > MAX_BYTES:
        fail("IMP-LIMIT")


def _is_default_ignorable(ch: str) -> bool:
    code = ord(ch)
    return any(lo <= code <= hi for lo, hi in DEFAULT_IGNORABLE_RANGES)


def text(value, *, name_field: bool = False):
    """Reject formula prefixes, control and format marks; retain exact spelling.

    Q-556: the five Arabic marks are refused in every field, names included.
    Name fields differ only in accepting non-NFKC spelling (for example vocalised Arabic).
    """
    if not isinstance(value, str) or not value or not value.strip():
        fail()
    if not any(not c.isspace() and c not in ARABIC_FORMAT_MARKS for c in value):
        if any(c in ARABIC_FORMAT_MARKS for c in value):
            invisible("IMP-SCHEMA")  # a cell that holds only a hidden mark, e.g. a pasted blank right-to-left cell
        fail()
    if len(value) > 1024:
        fail("IMP-LIMIT")
    # Normalize only a detection copy. Preserve accepted source spelling verbatim.
    probe = unicodedata.normalize("NFKC", value)
    probe = probe.lstrip("".join(c for c in probe if c.isspace() or unicodedata.category(c) in {"Cf", "Cc"}))
    if probe.startswith(FORMULA) or value.startswith(FORMULA):
        fail("IMP-FORMULA")
    for ch in value:
        if ch in ARABIC_FORMAT_MARKS:
            invisible("IMP-SCHEMA")
        elif ch in ("\t", "\n", "\r"):
            fail("IMP-SCHEMA")
        elif unicodedata.category(ch) == "Cc" or (
                unicodedata.category(ch) == "Cf" and (ch in BLANK_RENDERING or _is_default_ignorable(ch))):
            invisible("IMP-FORMULA")  # a control sign, or a format sign that does not show
        elif unicodedata.category(ch) == "Cf":
            fail("IMP-FORMULA")  # Eldon 29: a visible format sign (the Arabic number sign) is not called invisible
    if any(ch in BLANK_RENDERING or (ch not in ARABIC_FORMAT_MARKS and _is_default_ignorable(ch)) for ch in value):
        invisible("IMP-SCHEMA")
    if (value != value.strip()
            or any((ch.isspace() and ch != " ")
                   or ch in BLANK_RENDERING
                   or (unicodedata.category(ch) in {"Co", "Cn", "Cs"} and ch not in ALLOWED_UNASSIGNED)
                   or (ch not in ARABIC_FORMAT_MARKS and _is_default_ignorable(ch))
                   for ch in value)):
        fail("IMP-SCHEMA")
    if name_field:
        if "  " in value:
            fail("IMP-SCHEMA")
    elif unicodedata.normalize("NFKC", value) != value:
        fail("IMP-SCHEMA")
    return value


def number(value, *, positive=False, currency_precision=None):
    """Nonnegative bounded Decimal; reject binary floats and nonfinite values.

    38 significant digits and 18 decimal places bound exact arithmetic work.
    Money must also fit the configured scale. Retain the input scale exactly.
    """
    if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
        fail("IMP-NUMBER")
    if isinstance(value, str) and (len(value) > 60 or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value)):
        fail("IMP-NUMBER")
    if isinstance(value, int) and value.bit_length() > 128:
        fail("IMP-NUMBER")
    n = Decimal(value)
    if (not n.is_finite() or n < 0 or (positive and n == 0) or len(n.as_tuple().digits) > 38
            or n.adjusted() > 37):
        fail("IMP-NUMBER")
    places = -n.as_tuple().exponent
    if currency_precision is not None and places > currency_precision:
        fail("IMP-PRECISION")
    if places > 18:
        fail("IMP-NUMBER")
    return n


def _key_field(entity, row):
    for field in KEYS[entity]:
        if row.get(field):
            return field
    fail()


def _spelling(field, value):
    """Exact spelling a link must match: names compare in NFC, codes as stored."""
    if field in NAME_TEXT_FIELDS:
        return unicodedata.normalize("NFC", value)
    return value


def _key_value(field, value):
    """Twin key (Q-556): names under NFKC, never case folded; codes folded. Stored values never change."""
    if field in NAME_TEXT_FIELDS:
        return unicodedata.normalize("NFKC", _spelling(field, value))
    if field in CODE_KEY_FIELDS:
        digits = "".join(str(unicodedata.decimal(c)) if unicodedata.category(c) == "Nd" else c for c in value)
        return re.sub(" +", " ", digits).casefold()
    return value


def business_key(entity, row):
    """Prefer stable codes; twins share one key (Q-556) without altering stored values."""
    field = _key_field(entity, row)
    return canonical([field, _key_value(field, row[field])])


def check_report(report, source_rows, *, allow_name_groups: bool = False):
    """Consume DSC-019 v1 without adopting suggestions or dropping quarantine."""
    return _check_report(
        report, source_rows, allow_name_groups=allow_name_groups,
        bounded_fn=bounded, canonical_fn=canonical, fail_fn=fail,
    )


def verify_upstream(datasets, meta):
    """Re-run DSC-019 on submitted rows with server-owned master name mappings."""
    return _verify_upstream(datasets, meta, bounded_fn=bounded, canonical_fn=canonical, fail_fn=fail)


def _resolve_master(target, value, incoming, lookup, references):
    """Resolve one reference against incoming and stored company masters."""
    candidates = []
    for key_field in KEYS[target]:
        key = canonical([key_field, _key_value(key_field, value)])
        master = incoming[target].get(key)
        if master is None:
            master = lookup(target, key)
        # Folding finds twins only: a link must spell the master's key exactly.
        if master is not None and _spelling(key_field, master.get(key_field, "")) == _spelling(key_field, value):
            candidates.append(master)
            references[canonical([target, key])] = master
    if len(candidates) != 1:
        fail("IMP-REFERENCE")
    return candidates[0]


def master_twins(rows, lookup=None):
    """Q-556 twins among one batch's masters, and against stored masters when lookup is given (no writes)."""
    for entity in MASTER_FIELDS:
        first_row = {}
        for idx, row in enumerate(rows.get(entity, []), 1):
            key = business_key(entity, row)
            if key in first_row:
                twin(entity, first_row[key], idx)
            first_row[key] = idx
            before = lookup(entity, key) if lookup else None
            if before is not None and before.get(_key_field(entity, row)) != row[_key_field(entity, row)]:
                twin(entity, idx, existing=True)


def master_context(rows, row_clears, lookup):
    """Resolve tenant/company masters, merge updates, reject duplicates, and capture audit state.

    Incoming and stored masters use the same stable business key. Account
    classifications come from masters, never detail labels.
    """
    incoming = {entity: {} for entity in MASTER_FIELDS}
    changes, change_rows = [], []
    master_update_fields = []
    for entity in MASTER_FIELDS:
        first_row = {}
        for idx, (row, clears) in enumerate(zip(rows.get(entity, []), row_clears.get(entity, [])), 1):
            key = business_key(entity, row)
            if key in first_row:
                twin(entity, first_row[key], idx)  # before any link is matched
            first_row[key] = idx
            before = lookup(entity, key)
            if before is not None:
                key_field = _key_field(entity, row)
                if before.get(key_field) != row[key_field]:
                    twin(entity, idx, existing=True)
                after = dict(before)
                after.update(row)
                for field in clears:
                    after.pop(field, None)
                changed_fields = sorted(k for k in after if k not in before or before[k] != after[k])
                cleared_fields = sorted(k for k in before if k not in after)
                if changed_fields or cleared_fields:
                    master_update_fields.append({
                        "entity": entity, "row": idx,
                        "changed_fields": changed_fields, "cleared_fields": cleared_fields,
                    })
            else:
                after = dict(row)
            incoming[entity][key] = after
            changes.append({"entity": entity, "key": key, "before": before, "after": after})
            change_rows.append(idx)
    for change, idx in zip(changes, change_rows):
        if (change["entity"] == "Account" and change["before"] is not None
                and change["before"].get("account_type") != change["after"].get("account_type")):
            raise ImportFailure("IMP-REFERENCE", where={"list": "Account", "rows": [idx], "field": "account_type"})
    references = {}
    tb_controls = {kind: [] for kind in ("Receivable", "Payable", "Stock")}
    tb_seen = {}
    tb_account_keys = []
    for idx, row in enumerate(rows.get("TrialBalance", []), 1):
        try:
            master = _resolve_master("Account", row["account"], incoming, lookup, references)
        except ImportFailure as exc:
            raise at(exc, {"list": "TrialBalance", "rows": [idx], "field": "account"}) from None
        if master.get("account_type") != row["account_type"]:
            raise ImportFailure("IMP-REFERENCE", where={"list": "TrialBalance", "rows": [idx], "field": "account_type"})
        acct_key = business_key("Account", master)
        if acct_key in tb_seen:
            twin("TrialBalance", tb_seen[acct_key], idx)
        tb_seen[acct_key] = idx
        tb_account_keys.append(acct_key)
        if row["account_type"] in tb_controls:
            tb_controls[row["account_type"]].append((acct_key, master))
    detail_accounts = {}
    for entity in ("AR", "AP", "Stock"):
        fields = OPENING_LINKS[entity]
        control_type = CONTROL_TYPES[entity]
        seen = {}
        detail_accounts[entity] = []
        for idx, row in enumerate(rows.get(entity, []), 1):
            resolved_keys = []
            for field, target in fields:
                try:
                    master = _resolve_master(target, row[field], incoming, lookup, references)
                except ImportFailure as exc:
                    raise at(exc, {"list": entity, "rows": [idx], "field": field}) from None
                resolved_keys.append(business_key(target, master))
            if "account" in row:
                try:
                    acct_master = _resolve_master("Account", row["account"], incoming, lookup, references)
                    if acct_master.get("account_type") != control_type:
                        fail("IMP-REFERENCE")
                except ImportFailure as exc:
                    raise at(exc, {"list": entity, "rows": [idx], "field": "account"}) from None
                acct_key = business_key("Account", acct_master)
            elif len(tb_controls[control_type]) == 1:
                acct_key, acct_master = tb_controls[control_type][0]
                row["account"] = acct_master.get("account_number") or acct_master.get("account_name")
            else:
                acct_key = None
            resolved_key = tuple(resolved_keys) if entity == "Stock" else (*resolved_keys, acct_key)
            if resolved_key in seen:
                twin(entity, seen[resolved_key], idx)
            seen[resolved_key] = idx
            detail_accounts[entity].append(acct_key)
    return changes, references, master_update_fields, tb_account_keys, detail_accounts


def name_routes(rows):
    """Eldon #941 Low 3: lines that name a master by a name that a master with a code in the same batch carries too.

    Such a line goes to the master without a code (the name is its key; the other one is keyed by its code), and the
    preview says so with list, row and field, never the name. Masters stored earlier are not compared here.
    """
    notes = []
    for entity, links in OPENING_LINKS.items():
        for field, target in links + ((("account", "Account"),) if entity in CONTROL_TYPES else ()):
            code_field, name_field = (KEYS[target] + (None,))[:2]
            if name_field is None:
                continue
            masters = rows.get(target, [])
            coded = {_spelling(name_field, m[name_field]) for m in masters if m.get(code_field) and m.get(name_field)}
            plain = {_spelling(name_field, m[name_field]) for m in masters if not m.get(code_field) and m.get(name_field)}
            for idx, row in enumerate(rows.get(entity, []), 1):
                value = row.get(field)
                if isinstance(value, str) and _spelling(name_field, value) in coded & plain:
                    notes.append({"list": entity, "rows": [idx], "field": field})
    return notes


def _route_notes(notes, offsets=None):
    """The preview's notes, in both languages; in a claim in parts, rows are given per part."""
    en, ar = NAME_ROUTE_MESSAGES
    shown = []
    for where in notes:
        if offsets is not None:
            where = _part_pointer(ImportFailure("IMP-REFERENCE", where=where), offsets).where
        shown.append({"note": "by_name", "messages": {"en": en, "ar": ar}, "ar_review": "unreviewed_arabic",
                      "where": where})
    return shown


def derived_rate(qty, amount, rate_precision, *, currency_precision):
    """Q-551: unit rate derived from the stated line value at the engine's rate precision.

    Rounds half up (ADR-0033); the engine's rate precision and rounding are UNVERIFIED
    until the bench run, so callers pass the precision in. Preview calls it for every Stock row.
    qty and amount must be finite Decimals (qty above zero, amount not negative).
    The engine books qty x rate, so a rate whose booked value at currency precision
    does not give the stated value back is refused (IMP-PRECISION): totals reconcile exactly.
    """
    for precision in (rate_precision, currency_precision):
        if type(precision) is not int or not 0 <= precision <= 18:
            raise ValueError("rate_precision and currency_precision must be ints from 0 to 18")
    if (type(qty) is not Decimal or type(amount) is not Decimal or not qty.is_finite()
            or not amount.is_finite() or qty <= 0 or amount < 0):
        fail("IMP-NUMBER")
    with localcontext(Context(prec=128)):
        rate = (amount / qty).quantize(Decimal(1).scaleb(-rate_precision), rounding=ROUND_HALF_UP)
        booked = (qty * rate).quantize(Decimal(1).scaleb(-currency_precision), rounding=ROUND_HALF_UP)
        if booked != amount:
            fail("IMP-PRECISION")
    return rate


# Eldon D20: decimals the engine keeps for a unit price. UNVERIFIED: the bench proof of the
# engine's price decimals belongs to the posting slice; about 9 are needed (2 refused 89 percent).
RATE_PRECISION = 9


def _reconcile_controls(rows, tb_account_keys, detail_accounts, currency_precision):
    """Verify exact TB balance and per-account control reconciliation."""
    with localcontext(Context(prec=128)):
        totals = {k: Decimal(0) for k in ("debit", "credit", "ar", "ap", "stock")}
        tb_controls, tb_rows = {"ar": {}, "ap": {}, "stock": {}}, {}
        for idx, (row, acct_key) in enumerate(zip(rows.get("TrialBalance", []), tb_account_keys), 1):
            tb_rows[acct_key] = idx
            if row["debit"] and row["credit"]:
                raise ImportFailure("IMP-SCHEMA", where={"list": "TrialBalance", "rows": [idx], "field": "credit"})
            totals["debit"] += row["debit"]
            totals["credit"] += row["credit"]
            control = {"Receivable": "ar", "Payable": "ap", "Stock": "stock"}.get(row["account_type"])
            if control:
                expected = (row["credit"] - row["debit"]) if control == "ap" else (row["debit"] - row["credit"])
                tb_controls[control][acct_key] = (expected, bool(row["debit"] or row["credit"]))
        if totals["debit"] != totals["credit"]:
            raise ImportFailure("IMP-BALANCE", where={"list": "TrialBalance"})  # the whole list, no one row
        reconciliations = {}
        for control, entity in (("ar", "AR"), ("ap", "AP"), ("stock", "Stock")):
            controls_for_type = tb_controls[control]
            detail_totals, detail_counts = {}, {}
            for idx, (row, acct_key) in enumerate(zip(rows.get(entity, []), detail_accounts[entity]), 1):
                if acct_key is None or acct_key not in controls_for_type:
                    raise ImportFailure("IMP-RECONCILE", where={"list": entity, "rows": [idx], "field": "account"})
                if entity == "Stock":
                    try:  # a check only: the price is never stored or hashed here
                        derived_rate(row["qty"], row["amount"], RATE_PRECISION, currency_precision=currency_precision)
                    except ImportFailure as exc:  # field qty: the stock price sentence (Eldon 33)
                        raise ImportFailure(exc.code, where={"list": "Stock", "rows": [idx], "field": "qty"}) from None
                val = row["amount"]  # Q-551: the stated line value is authoritative, never qty * rate
                totals[control] += val
                detail_totals[acct_key] = detail_totals.get(acct_key, Decimal(0)) + val
                detail_counts[acct_key] = detail_counts.get(acct_key, 0) + 1
            for acct_key, (expected, is_nonzero) in controls_for_type.items():
                has_details = detail_counts.get(acct_key, 0) > 0
                acct_total = detail_totals.get(acct_key, Decimal(0))
                # The control line of the trial balance that its details do not add up to.
                where = {"list": "TrialBalance", "rows": [tb_rows[acct_key]],
                         "field": "credit" if control == "ap" else "debit"}
                if is_nonzero and (not has_details or acct_total == 0 or acct_total != expected):
                    raise ImportFailure("IMP-RECONCILE", where=where)
                if not is_nonzero and has_details and acct_total != expected:
                    raise ImportFailure("IMP-RECONCILE", where=where)
            reconciliations[control] = True if controls_for_type else None
        return totals, reconciliations


def dataset_rows(dataset):
    """The rows of one list. DSC-019's optional rows/sheet wrapper is accepted without leaking sheet names."""
    if isinstance(dataset, dict):
        if set(dataset) - {"rows", "sheet"} or "rows" not in dataset:
            fail()
        dataset = dataset["rows"]
    if not isinstance(dataset, (list, tuple)):
        fail()
    return dataset


def part_rows(source):
    """Rows of a stored part, counted as the overall check counts them (Eldon 26); no other check."""
    return sum(len(dataset_rows(d)) for d in source["datasets"].values())


def _parse_row(entity, raw, fields, allowed, meta, precision, row_clears):
    """One row of one list; a refusal carries the schema field it is about (Eldon D4)."""
    if not isinstance(raw, dict) or not raw or raw.keys() - allowed:
        fail()
    field = None
    try:
        if entity in MASTER_FIELDS:
            clears, row = set(), {}
            for field, v in raw.items():
                if v in ("", None):
                    if field in KEYS[entity] or field == "account_type":
                        fail()
                    clears.add(field)
                else:
                    row[field] = text(v, name_field=field in NAME_TEXT_FIELDS)
            field = None
            if not row:
                fail()
            business_key(entity, row)  # a row with no key field fails here, as before
        else:
            numeric = {"debit", "credit", "amount", "qty"}
            row = {}
            for field, v in raw.items():
                if field == "due_date":
                    row[field] = v  # checked below with its own answer, never through text()
                    continue
                row[field] = (number(v, positive=field == "qty", currency_precision=None if field == "qty" else precision)
                              if field in numeric else text(v))
                if field == "qty":
                    with localcontext(Context(prec=128)):
                        if -row[field].normalize().as_tuple().exponent > QTY_PLACES:
                            fail("IMP-NUMBER")  # #952 M1: never IMP-PRECISION, whose stock text is about the price
            if entity in DUE_DATE_LISTS:
                field = "due_date"
                row[field] = due_date(row.get(field), meta["posting_date"])
            field = min(fields - row.keys(), default=None)
            if field is not None:
                fail()
            field = "amount"
            if entity == "Stock" and row["amount"] == 0:
                fail("IMP-STOCK-ZERO")  # #967 Eldon M5: the books refuse it ("Valuation Rate required")
            for field in ("currency", "posting_date"):
                if row.get(field, meta[field]) != meta[field]:
                    fail()
                row[field] = meta[field]
        field = "account_type"
        if "account_type" in row and row["account_type"] not in ACCOUNT_TYPES:
            fail()
    except ImportFailure as exc:
        raise at(exc, {"field": field} if field is not None else {}) from None
    if entity in MASTER_FIELDS:
        row_clears[entity].append(clears)
    return row


def due_date(value, opening_date):
    """An opening invoice's due date: year-month-day exactly, never guessed (IMP-DUE-DATE), and not before the opening
    date (IMP-DUE-DATE-EARLY): the engine refuses an invoice due before its posting date (erpnext 15.129.2,
    party.py:758-760, called from accounts_controller.py:1163-1185), and every opening invoice posts on that date."""
    try:  # the round trip refuses every other spelling, other digits and impossible days
        exact = isinstance(value, str) and dt.date.fromisoformat(value).isoformat() == value
    except ValueError:
        exact = False
    if not exact or parse_date(value)[0] == "hijri":  # the pre-validation's own test for a Hijri year
        fail("IMP-DUE-DATE")
    if value < opening_date:  # both exact ISO dates, so text order is date order
        fail("IMP-DUE-DATE-EARLY")
    return value


def _parse(source, max_rows, currency_lookup, *, part=False):
    """Phase A: shape, context, text and exact numbers of one batch or one part. No master reads."""
    bounded(source)
    required = {"tenant_id", "company", "batch_id", "posting_date", "currency", "datasets", "prevalidation"}
    optional = {"currency_precision"} | ({"part"} if part else set())
    if not isinstance(source, dict) or required - source.keys() or source.keys() - required - optional:
        fail()
    meta, key = {}, None
    try:
        for key in ("tenant_id", "company", "batch_id", "posting_date", "currency"):
            meta[key] = text(source[key])
        key = "batch_id"
        if len(meta["batch_id"]) > MAX_BATCH_ID:
            fail("IMP-LIMIT")
        key = "posting_date"
        try:
            if dt.date.fromisoformat(meta["posting_date"]).isoformat() != meta["posting_date"]:
                fail()
        except ValueError:
            fail()
        key = "currency"
        if meta["currency"] not in CURRENCIES:
            fail()
        functional_currency = currency_lookup(meta["tenant_id"], meta["company"])
        if not isinstance(functional_currency, str) or functional_currency not in CURRENCIES or meta["currency"] != functional_currency:
            fail("IMP-CURRENCY")
        precision = CURRENCY_MINOR_UNITS[meta["currency"]]
        key = "currency_precision"
        supplied_precision = source.get("currency_precision", precision)
        if type(supplied_precision) is not int or supplied_precision != precision:
            fail()
    except ImportFailure as exc:
        raise at(exc, {"field": key}) from None
    meta["currency_precision"] = precision
    datasets = source["datasets"]
    if not isinstance(datasets, dict) or not datasets or set(datasets) - MASTER_FIELDS.keys() - OPENING_FIELDS.keys():
        fail()
    rows, submitted_rows, row_clears, raw_rows, counts = {}, {}, {}, [], {}
    for entity, dataset in sorted(datasets.items()):
        dataset = dataset_rows(dataset)
        if len(raw_rows) + len(dataset) > max_rows:
            raise ImportFailure("IMP-LIMIT", where={"list": entity})
        rows[entity], submitted_rows[entity], row_clears[entity], counts[entity] = [], [], [], len(dataset)
        for idx, raw in enumerate(dataset, 1):
            fields = MASTER_FIELDS.get(entity, OPENING_FIELDS.get(entity))
            allowed = fields if entity in MASTER_FIELDS else fields | {"currency", "posting_date"} | OPTIONAL_OPENING_FIELDS.get(entity, set())
            try:  # only a field of the schema is ever named, never a key the caller sent
                row = _parse_row(entity, raw, fields, allowed, meta, precision, row_clears)
            except ImportFailure as exc:
                raise at(exc, {"list": entity, "rows": [idx]}) from None
            rows[entity].append(row)
            submitted_rows[entity].append(dict(row))
            raw_rows.append(raw)
    if not raw_rows:
        fail()
    return meta, datasets, rows, submitted_rows, row_clears, raw_rows, counts


def _upstream(source, datasets, raw_rows, meta):
    """Phase C: the supplied DSC-019 report and the server rerun, within the per-entity limits."""
    report = check_report(source["prevalidation"], raw_rows, allow_name_groups=True)
    detected_groups = verify_upstream(datasets, meta)
    # The supplied report is held to DSC-019's own groups only, as before Eldon 38: same_name is server-side.
    dsc019_groups = [g for g in detected_groups if g["rule"] != "same_name"]
    upstream_names = {
        kind: {n for g in dsc019_groups if g["kind"] == kind for n in g["members"]}
        for kind in ("party", "item")
    }
    for kind in ("party", "item"):
        for grp in report["name_groups"][kind]:
            if {m["name"] for m in grp["members"]} - upstream_names[kind]:
                fail("IMP-REPORT")
    if report["findings"] and not dsc019_groups:
        fail("IMP-REPORT")
    return report, detected_groups


def _one_part_digest(meta, submitted_rows, report):
    source_material = {**meta, "datasets": submitted_rows, "prevalidation": report, "version": 2}
    return hashlib.sha256(canonical(source_material).encode("utf-8")).hexdigest()


def one_part_source_digest(source, max_rows, currency_lookup):
    """The one-part source digest that prepare() computes, from phases A and C only.

    No master reads and no price check: apply uses it to know an exact retry of a posted batch (N2).
    """
    meta, datasets, _, submitted_rows, _, raw_rows, _ = _parse(source, max_rows, currency_lookup)
    report, _ = _upstream(source, datasets, raw_rows, meta)
    return meta, _one_part_digest(meta, submitted_rows, report)


def prepare(source, max_rows, lookup, currency_lookup, distinct_lookup, *,
            confirm_distinct=None, pending_plan_hash=None):
    """Validate a complete batch and return canonical plan material plus totals."""
    meta, datasets, rows, submitted_rows, row_clears, raw_rows, counts = _parse(source, max_rows, currency_lookup)
    routes = name_routes(rows)  # #967 Eldon Low 3: before master_context fills in an account the file left out
    changes, references, master_update_fields, tb_account_keys, detail_accounts = master_context(rows, row_clears, lookup)
    totals, reconciliations = _reconcile_controls(rows, tb_account_keys, detail_accounts, meta["currency_precision"])
    report, detected_groups = _upstream(source, datasets, raw_rows, meta)
    source_digest = _one_part_digest(meta, submitted_rows, report)
    plan = {**meta, "datasets": rows, "prevalidation": report, "version": 2,
            "master_changes": changes, "references": references, "source_digest": source_digest}
    pending_hash = hashlib.sha256(canonical(plan).encode("utf-8")).hexdigest()
    if detected_groups:
        expected_ids = sorted(g["id"] for g in detected_groups)
        if confirm_distinct is not None:
            confirmed_ids = sorted(confirm_distinct)
            if (confirmed_ids != expected_ids or not isinstance(pending_plan_hash, str)
                    or not hmac.compare_digest(pending_plan_hash, pending_hash)):
                fail("IMP-CONFIRM")
        else:
            confirmed_ids = sorted(distinct_lookup(
                meta["tenant_id"], meta["company"], meta["batch_id"], source_digest, pending_hash))
            if confirmed_ids != expected_ids:
                raise ImportFailure(
                    "IMP-REPORT",
                    report_counts={
                        "quarantined": 0,
                        "owner_review": sum(len(g["members"]) for g in detected_groups),
                        "findings": len(detected_groups),
                        "duplicate_groups": len(detected_groups),
                    },
                    name_groups=_shown_groups(detected_groups, rows),  # list, field and rows, never the names
                    plan_hash=pending_hash,
                )
        plan["owner_confirmed_distinct"] = confirmed_ids
    else:
        if confirm_distinct is not None:
            fail("IMP-CONFIRM")
        confirmed_ids = []
    digest = hashlib.sha256(canonical(plan).encode("utf-8")).hexdigest()
    plan["pending_plan_hash"] = pending_hash
    return plan, {"ok": True, "errors": [], "company": meta["company"],
                  "posting_date": meta["posting_date"], "currency": meta["currency"],
                  "counts": counts, "totals": {k: format(v, "f") for k, v in totals.items()},
                  "reconciliations": reconciliations, "plan_hash": digest,
                  "owner_confirmed_distinct": confirmed_ids,
                  "master_updates": len(master_update_fields),
                  "master_update_fields": master_update_fields,
                  **({"notes": _route_notes(routes)} if routes else {})}


# Q-550 (a): one opening claim in several parts. A part is a batch with `part: {"number": n, "of": N}`.
MAX_PARTS = 40  # 10,000 claim rows at most 250 rows per list and part


def part_header(source):
    """The part number and count of one part (2 <= N <= MAX_PARTS, 1 <= n <= N); IMP-SCHEMA otherwise."""
    header = source.get("part") if isinstance(source, dict) else None
    if (type(header) is not dict or set(header) != {"number", "of"}
            or type(header["number"]) is not int or type(header["of"]) is not int
            or not 2 <= header["of"] <= MAX_PARTS or not 1 <= header["number"] <= header["of"]):
        fail()
    return header["number"], header["of"]


NAME_FIELDS = {"Customer": "customer_name", "Supplier": "supplier_name", "Item": "item_name"}


def _shown_groups(detected_groups, rows):
    """Near-duplicate groups as the owner sees them: list, name field and rows, never the names (Eldon D4)."""
    shown = []
    for group in detected_groups:
        field = NAME_FIELDS[group["entity"]]
        entity_rows = rows.get(group["entity"], [])
        found = [[i for i, row in enumerate(entity_rows, 1) if row.get(field) == name] for name in group["members"]]
        if not all(found):
            fail("IMP-REPORT")  # a name the rerun reports that no row holds: fail closed
        shown.append({"id": group["id"], "list": group["entity"], "field": field,
                      "rows": sorted(i for rows_of in found for i in rows_of)})
    return sorted(shown, key=lambda g: g["id"])


def stage_part(source, max_rows, currency_lookup, lookup=None):
    """Prevalidate one part on its own (phases A and C, per-entity limits as today) and fingerprint it.

    References, twins across parts and reconciliation wait for the overall check. Twin keys
    (Q-556: the same code, or the same name when there is no code) inside the part, and against stored masters when lookup is given, are refused here,
    before any near-duplicate group is shown, so they can never be confirmed. Near-duplicate
    groups are returned for the owner's confirmation; the fingerprint does not depend on it.
    """
    try:
        number, of = part_header(source)
    except ImportFailure as exc:
        raise at(exc, {"field": "part"}) from None  # Eldon 16: the part header is the field
    try:
        meta, datasets, rows, submitted_rows, row_clears, raw_rows, counts = _parse(
            source, max_rows, currency_lookup, part=True)
        master_twins(rows, lookup)
        report, detected_groups = _upstream(source, datasets, raw_rows, meta)
        groups = _shown_groups(detected_groups, rows)
    except ImportFailure as exc:
        where = exc.duplicate if exc.duplicate is not None else exc.where
        if where is None or "rows" not in where:
            raise
        where = {**where, "parts": [number] * len(where["rows"])}
        if exc.duplicate is not None:
            raise ImportFailure("IMP-DUPLICATE", duplicate=where) from None
        raise ImportFailure(exc.code, where=where) from None
    material = {**meta, "part": {"number": number, "of": of}, "datasets": submitted_rows,
                "prevalidation": report, "version": 3}
    digest = hashlib.sha256(canonical(material).encode("utf-8")).hexdigest()
    return {"meta": meta, "number": number, "of": of, "digest": digest, "groups": groups,
            "report_counts": {"quarantined": 0, "owner_review": sum(len(g["members"]) for g in detected_groups),
                              "findings": len(detected_groups), "duplicate_groups": len(detected_groups)},
            "rows": rows, "clears": row_clears, "counts": counts}


def confirmed_groups(staged, confirmation):
    """The owner's confirmation of a part must name exactly its near-duplicate groups (IMP-REPORT otherwise)."""
    expected = [g["id"] for g in staged["groups"]]
    given = sorted(confirmation["groups"]) if confirmation else []
    if given != expected:
        raise ImportFailure("IMP-REPORT", report_counts=staged["report_counts"], where={"parts": [staged["number"]]})
    return given


def _part_pointer(exc, offsets):
    """Turn claim-wide row numbers of a twin or a refused row into part numbers and rows within that part."""
    where = dict(exc.duplicate if exc.duplicate is not None else exc.where)
    pointers = []
    for row in where["rows"]:
        part, start = max((p, s) for p, s in offsets[where["list"]] if s < row)
        pointers.append((part, row - start))
    where["rows"], where["parts"] = [r for _, r in pointers], [p for p, _ in pointers]
    if exc.duplicate is not None:
        return ImportFailure("IMP-DUPLICATE", duplicate=where)
    return ImportFailure(exc.code, where=where)


def prepare_parts(parts, max_rows, lookup, currency_lookup, *, confirmations=None):
    """Overall check of a complete claim: every part again, then one check over all rows together.

    `parts` holds the stored part sources in part order. Each part's fingerprint is recomputed
    here from its content, never read from storage. The merged rows then go through the same
    twin, reference, balance and reconciliation checks as a one-part batch, and one plan hash
    covers every row and every part fingerprint. `confirmations` holds, per part, the stored
    owner confirmation of its near-duplicate names ({"groups", "confirmed_by"}) or None; it must
    name exactly the groups found again here, and it goes into the plan hash.
    """
    merged, clears, counts, offsets, digests, meta0, confirmed = {}, {}, {}, {}, [], None, []
    for position, source in enumerate(parts, 1):
        staged = stage_part(source, max_rows, currency_lookup)
        meta0 = meta0 or staged["meta"]
        if staged["meta"] != meta0 or staged["number"] != position or staged["of"] != len(parts):
            fail("IMP-CONFLICT")
        confirmation = (confirmations or [None] * len(parts))[position - 1]
        ids = confirmed_groups(staged, confirmation)
        if ids:
            confirmed.append({"part": position, "groups": ids, "confirmed_by": confirmation["confirmed_by"]})
        digests.append(staged["digest"])
        for entity, entity_rows in staged["rows"].items():
            offsets.setdefault(entity, []).append((position, len(merged.get(entity, []))))
            merged.setdefault(entity, []).extend(entity_rows)
            clears.setdefault(entity, []).extend(staged["clears"][entity])
            counts[entity] = counts.get(entity, 0) + staged["counts"][entity]
    if sum(counts.values()) > max_rows:
        fail("IMP-LIMIT")
    if not any(merged.get(entity) for entity in OPENING_FIELDS):
        fail()  # a claim in parts is an opening: masters alone go in one batch
    routes = name_routes(merged)  # #967 Eldon Low 3: the rows as sent, before an account is filled in
    try:
        changes, references, master_update_fields, tb_keys, detail_accounts = master_context(merged, clears, lookup)
        totals, reconciliations = _reconcile_controls(merged, tb_keys, detail_accounts, meta0["currency_precision"])
    except ImportFailure as exc:
        if (exc.duplicate is None and exc.where is None) or "rows" not in (exc.duplicate or exc.where):
            raise
        raise _part_pointer(exc, offsets) from None
    source_digest = hashlib.sha256(canonical({**meta0, "parts": digests, "version": 3}).encode("utf-8")).hexdigest()
    plan = {**meta0, "datasets": merged, "parts": digests, "version": 3,
            "master_changes": changes, "references": references, "source_digest": source_digest}
    if confirmed:  # only then, so a claim without near-duplicate names keeps its hash
        plan["part_name_confirmations"] = confirmed
    digest = hashlib.sha256(canonical(plan).encode("utf-8")).hexdigest()
    plan["pending_plan_hash"] = digest
    return plan, {"ok": True, "errors": [], "company": meta0["company"],
                  "posting_date": meta0["posting_date"], "currency": meta0["currency"],
                  "parts": len(digests), "name_check": "per_part", "counts": counts,
                  "totals": {k: format(v, "f") for k, v in totals.items()},
                  "reconciliations": reconciliations, "plan_hash": digest,
                  "owner_confirmed_distinct": sorted(i for c in confirmed for i in c["groups"]),
                  "master_updates": len(master_update_fields), "master_update_fields": master_update_fields,
                  **({"notes": _route_notes(routes, offsets)} if routes else {})}
