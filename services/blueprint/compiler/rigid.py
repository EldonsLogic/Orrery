"""Rigid engine targets and module concepts in an engine mapping (contracts/engine-mapping.md 0.4.0 rules 8 to 10,
"How a concept reaches the adapter"; ADR-0121; BPL-062). Ledger-adjacent rigid zone: every unknown fails closed.

The compiler computes nothing here. It refuses a mapping that would let a Blueprint field, or a module setting the
adapter writes, reach a valuation, costing, posting, tax or ledger field the engine owns
(contracts/engine-rigid-fields.json), and a mapping whose concepts differ from the Blueprint's binding.

- CMP-MAP-009: from any entry, a Blueprint field (or a child-table field the entry names) lands on a rigid engine
  field of a record or row type the list knows. A row counts as rigid in every record that lists that row type, and
  under a known record every row type of that record counts, whatever the row label says (the engine picks the row
  type from the table field, not from the label). From an entry in scope it also refuses a record, or a row under a
  record, the list does not name. In scope: every entry with `concepts`, every entry whose engine record is a concept
  record, every entry whose Blueprint entity the Blueprint binds to a concept, and their child entries. `via` key
  fields count as targets. Also refused from any entry: an engine field name that is not plain snake case, a record
  or row name that matches a listed one only after ignoring case, spaces or hidden characters, an entity mapped twice,
  a `parent` with no mapping entry, and a child entry with no `parent`. Also refused from any entry, whatever its
  `ledgerEffect` and with no exception: an entry, engine record, `engineRows`, `asRowsOf` or field `engineRow` that
  names a record of the list's `ledgerRecords`, `ledgerRepostRecords` or `engineConfigRecords` (or a name with hidden or irregular characters), any target on
  one (field, row, `via`, child entry or a child of such an entry), and a target or `via` key named `doctype`,
  `parenttype`, `parentfield`, `parent`, `docstatus`, `workflow_state`, `amended_from`, `owner`, `creation`,
  `modified`, `modified_by`, `naming_series`, `lft`, `rgt` or `old_parent`, and a target or `via` key that is a consent
  flag (CONSENT_FIELDS), on any record, or one of the list's `switchFields` on its record. Also refused, in every environment and status: an `operations[].engineMethod` (free
  text, "never a raw ledger write" in the schema) that is not one of the supported document-operation forms
  (METHOD_FORMS), or whose record is not an engine record the mapping maps, a record of those three lists or an irregular name. Each
  message ends with a fix hint chosen by the problem.
- CMP-MAP-010: an entry's concepts differ from the Blueprint's binding for that entity, a bound concept has no entry,
  a concept is not in the rigid list, or an entry does not map exactly the engine records the list names.
- CMP-MAP-011: a setting path that is not a module setting of the Blueprint contract; a setting the adapter writes,
  or an adapter-owned field, that reaches a rigid field or a record the rigid list does not know; or a malformed
  engine field or record name, a reserved document key or a record of those three lists, in any setting, whoever writes it; a consent
  flag or one of the list's `switchFields` as the target of any setting; or a consent `engineFlags` target other than `unsubscribed` on Lead or Contact.
  Also a setting whose named writer does not hold (writers.py): the certified component of a module that is on is
  the one the Blueprint names for it, is in its component list and in the registry, and (manufacturing apart) is certified
  for ledger or tax when the setting reaches a rigid field or a record the list does not know; a billing setting is
  written by the invoicing component (with none named it reaches the billing selectors or nothing), and only a billing
  setting reaches a billing selector.
A list that is missing, too old, empty or of another shape stops the compile (rigid_list.py).

One dated exception (engine-mapping.md rule 8): the golden-path item puts `cost_price` on Item `valuation_rate` and
`selling_price` on Item Price `price_list_rate`. It is honoured only for that exact entity, field and target, on a
draft mapping, outside production, while the entry has no `concepts` and no `parent` and the Blueprint binds no
concept to the entity. Anything else refuses; production needs the two fields resolved (moved to `unmapped` or to a
certified component).
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import Any, Iterator

from ._deps import CONTRACTS
from .result import Issue, ptr
from .rigid_list import FIELD_NAME, REFUSED_KEYS, is_switch, key as _key, rigid_list as _rigid_list
from .writers import BILLING_SELECTORS, BILLING_SETTINGS, writer_problem

# (blueprintEntity, blueprintField, record, row, engineField): engine-mapping.md rule 8, dated exception.
# Deleted (BPL-062 remaining work) once the contract example moves cost_price and selling_price to `unmapped`.
GOLDEN_EXCEPTION = {
    ("item", "cost_price", "Item", None, "valuation_rate"),
    ("item", "selling_price", "Item Price", None, "price_list_rate"),
    ("item", "selling_price", "Item Price", None, "item_code"),  # the via key the adapter writes on the price row
    ("item", "selling_price", "Item Price", None, "price_list"),
}

# The engine's own document keys: a target or `via` key named so would change which record type is written, or
# (docstatus) submit or cancel the document past the human floor check (#747 line-by-line delta 4 item 9), or
# (workflow_state) move its approval state outside the workflow action (delta 5 item 6; contracts/tool-api.md), or
# (parent) move a row to another document, or (amended_from) make a draft the amendment of another document outside
# the engine's amend action (delta 5 review), or (owner, creation) change who owns a record, which the engine's
# `if_owner` permission reads, or (modified, modified_by) break or pass the engine's stale-copy check, or
# (naming_series) choose a new document's number series, invoices included, or (lft, rgt, old_parent) corrupt a
# tree's nested-set ranges (delta 6 item 5). Left open, each needed or harmless: `name` (a master's own name, mapped
# by the manufacturing operation; the engine renames only through its rename action), `status` (Task status is a
# certified module setting; submittable controllers recompute status, and the Tool API keeps workflow status fields
# output only) and `idx` (row order only). The workflow field is always `workflow_state` (the adapter's workflow
# config), and FIELD_NAME refuses any other spelling of it.
RESERVED_KEYS = frozenset({"doctype", "parenttype", "parentfield", "parent", "docstatus", "workflow_state",
                           "amended_from", "owner", "creation", "modified", "modified_by", "naming_series", "lft",
                           "rgt", "old_parent"})

# The engine flags the adapter writes on a consent revoke (engine-mapping.md, Marketing): unsubscribe only. The
# platform's consent records are the authority, so no field, `via` or setting writes a flag of this name on any record.
ENGINE_FLAGS = {("Lead", "unsubscribed"), ("Contact", "unsubscribed")}
CONSENT_FIELDS = frozenset(field for _, field in ENGINE_FLAGS)
CONSENT = "a consent flag, which only the platform's consent records change"
# the list's `switchFields`
SWITCH = ("a closed field: one that opens a payment, a write-off, a return or a stock posting, decides a check, a limit, a block, an "
          "account or a value the engine keeps, or switches on sending, an outside sync, a page, access or a job or valuation rule")


@lru_cache(maxsize=1)
def _row_parents() -> dict[str, frozenset[str]]:
    out: dict[str, set[str]] = {}
    for record, spec in _rigid_list()["recordTypes"].items():
        for row in spec.get("rows", {}):
            out.setdefault(row, set()).add(record)
    return {row: frozenset(parents) for row, parents in out.items()}


@lru_cache(maxsize=1)
def _concept_records() -> frozenset[str]:
    return frozenset(r for records in _rigid_list()["concepts"].values() for r in records)


@lru_cache(maxsize=1)
def _refused_keys() -> dict[str, str]:
    """Normalised record name -> why it is refused."""
    return {_key(n): why for key, why in REFUSED_KEYS.items() for n in _rigid_list()[key]}


def refused_record(name: Any) -> str | None:
    """Why no mapping may name this record (a `REFUSED_KEYS` list of the rigid list, in any spelling), or None."""
    return _refused_keys().get(_key(name)) if isinstance(name, str) else None


@lru_cache(maxsize=1)
def _listed_names() -> dict[str, str]:
    """Normalised key -> exact name, for every record and row type the list names."""
    return {_key(n): n for n in [*_rigid_list()["recordTypes"], *_row_parents()]}


def name_problem(name: Any) -> str | None:
    """Why a record or row name cannot be trusted, or None. Exact listed names and other plain names pass."""
    if not isinstance(name, str):
        return "a record with no name"
    if not (name.isascii() and name.isprintable()) or " ".join(name.split()) != name:
        return f"a record name with hidden or irregular characters ({name!r})"
    exact = _listed_names().get(_key(name))
    if exact is not None and exact != name:
        return f"a record name spelled differently from the listed '{exact}' ({name!r})"
    return None


def _fields_of(groups: dict) -> set[str]:
    return {f for fields in groups.values() for f in fields}


def lookup(record: str | None, row: str | None = None) -> tuple[frozenset[str], bool]:
    """(rigid field names, whether the list names this record or this row under this record).

    A row type the list knows contributes its rigid fields through every parent that lists it, whatever the parent
    given. Under a known record every row type of that record contributes, so a wrong row label hides nothing."""
    types = _rigid_list()["recordTypes"]
    rigid: set[str] = set()
    known = False
    if row is None:
        if record in types:
            rigid |= _fields_of(types[record].get("fields", {}))
            known = True
        if record in _row_parents():
            rigid |= {f for p in _row_parents()[record] for f in _fields_of(types[p]["rows"][record])}
            known = True
        return frozenset(rigid), known
    if row in _row_parents():
        rigid |= {f for p in _row_parents()[row] for f in _fields_of(types[p]["rows"][row])}
    if row in types:
        rigid |= _fields_of(types[row].get("fields", {}))
    if record in types:
        rows = types[record].get("rows", {})
        rigid |= {f for groups in rows.values() for f in _fields_of(groups)}
        known = row in rows
    return frozenset(rigid), known


def bindings(blueprint: dict) -> dict[str, set[str]]:
    """Blueprint entity id -> the concepts (`<module>.<concept>`) its modules block binds to it."""
    out: dict[str, set[str]] = {}
    modules = blueprint.get("modules")
    if not isinstance(modules, dict):
        return out
    for module, block in modules.items():
        entities = block.get("entities") if isinstance(block, dict) else None
        if not isinstance(entities, dict):
            continue
        for concept, entity in entities.items():
            if isinstance(entity, str):
                out.setdefault(entity, set()).add(f"{module}.{concept}")
    return out


def _records(em: dict) -> set[str]:
    if em.get("platformRecord"):
        return set()
    if "engineRecords" in em:
        return {r["engineDocType"] for r in em["engineRecords"]}
    return {em["engineDocType"]} if "engineDocType" in em else set()


def _targets(em: dict, entries: dict[str, dict], i: int) -> Iterator[tuple[str, str | None, str | None, str | None, str]]:
    """(pointer, blueprintField, record, row, engineField) for every engine field `em` writes, child-table fields
    included (a table field is a field of the record that holds the table)."""
    parent = entries.get(em["parent"]["blueprintEntity"]) if "parent" in em else None
    parent_record = (parent or {}).get("engineDocType")
    if "parent" in em:
        yield ptr("entities", i, "parent", "engineField"), None, parent_record, None, em["parent"]["engineField"]
    for k, rows in enumerate(em.get("engineRows", [])):
        yield ptr("entities", i, "engineRows", k, "engineField"), None, em.get("engineDocType"), None, rows["engineField"]
    for j, fm in enumerate(em["fields"]):
        where = ptr("entities", i, "fields", j)
        if fm.get("engineField"):
            if "parent" in em:  # a child row: its record is the parent's (None when the parent has no single record)
                yield where, fm["blueprintField"], parent_record, em.get("engineDocType"), fm["engineField"]
                if fm.get("engineRow"):  # a row of the child row
                    yield where, fm["blueprintField"], em.get("engineDocType"), fm["engineRow"], fm["engineField"]
            else:
                yield where, fm["blueprintField"], em.get("engineDocType"), fm.get("engineRow"), fm["engineField"]
        if "via" in fm:
            for target in [fm["via"]["engineField"], *fm["via"].get("key", {})]:  # key fields are written too
                yield where, fm["blueprintField"], fm["via"]["engineDocType"], None, target
    for k, rec in enumerate(em.get("engineRecords", [])):
        where = ptr("entities", i, "engineRecords", k)
        fields = [(f, t) for f, t in rec.get("fieldTargets", {}).items() if t]
        fields += [(None, t) for t in rec.get("fixedValues", {})]
        as_rows = rec.get("asRowsOf")
        for p in (as_rows or {}).get("engineDocTypes") or [None]:
            if p:
                yield ptr("entities", i, "engineRecords", k, "asRowsOf", "engineField"), None, p, None, as_rows["engineField"]
            for bp_field, target in fields:
                yield (where, bp_field, p, rec["engineDocType"], target) if p else (where, bp_field, rec["engineDocType"], None, target)


def _excepted(em: dict, bound: dict[str, set[str]], bp_field: str | None, record: str | None, row: str | None,
              field: str, mapping: dict, environment: str) -> bool:
    return (mapping["status"] == "draft" and environment == "sandbox" and "concepts" not in em
            and em["blueprintEntity"] not in bound and "parent" not in em
            and (em["blueprintEntity"], bp_field, record, row, field) in GOLDEN_EXCEPTION)


def _ledger_problem(record: str | None, row: str | None) -> str | None:
    return refused_record(record) or refused_record(row)


# The fix hint, chosen by the problem (#747 line-by-line item 14). A refused record wins over a name problem, and a
# name problem over a rigid field or unknown record.
HINT_REMOVE = "remove this target, or list the field under unmapped; no mapping may write this record"
HINT_REMOVE_ENTRY = "remove this record from the entry; no mapping may write this record"
HINT_NAME = "use the engine's exact field or record name, or list the field under unmapped"
HINT_CONSENT = "list the field under unmapped; the adapter writes this flag from the platform's consent records"
HINT_SWITCH = "list the field under unmapped; no mapping may write this field"
HINT_SETTING = "reach it through a module setting written by the certified component, or list the field under unmapped"


def _entry_records(em: dict) -> Iterator[str]:
    """Every engine record or row type an entry names: its records, rows, asRowsOf and its fields' engineRow."""
    yield from _records(em)
    yield from (r["engineDocType"] for r in em.get("engineRows", []))
    yield from (fm["engineRow"] for fm in em["fields"] if fm.get("engineRow"))
    for rec in em.get("engineRecords", []):
        yield from (rec.get("asRowsOf") or {}).get("engineDocTypes") or []


def _target_problem(record: str | None, row: str | None, field: Any, scoped: bool) -> str | None:
    if problem := _ledger_problem(record, row):
        return problem
    if not isinstance(field, str) or not FIELD_NAME.fullmatch(field):
        return f"an engine field name that is not plain snake case ({field!r})"
    if field in RESERVED_KEYS:
        return f"the engine's reserved document key {field!r}"
    if field in CONSENT_FIELDS:
        return CONSENT
    if is_switch(record, field) or is_switch(row, field):
        return SWITCH
    for name in (record, row):
        if name is not None and (problem := name_problem(name)):
            return problem
    rigid, known = lookup(record, row)
    if field in rigid:
        return "a rigid engine field"
    if not known and scoped:
        return "a record or row the rigid list does not know"
    return None


def _label(record: str | None, row: str | None, field: str) -> str:
    if record is None:
        return f"{row + '.' if row else ''}{field}, on an entry with no single engine record"
    return f"{record}{'/' + row if row else ''}.{field}"


def check_rigid_targets(mapping: dict, blueprint: dict, environment: str) -> list[Issue]:
    """CMP-MAP-009 (rule 8). Called after the schema check passed."""
    entries = {e["blueprintEntity"]: e for e in mapping["entities"]}
    bound = bindings(blueprint)
    concept_records = _concept_records()

    def in_scope(em: dict | None) -> bool:
        seen: set[str] = set()
        while em is not None and em["blueprintEntity"] not in seen:
            seen.add(em["blueprintEntity"])
            if "concepts" in em or em["blueprintEntity"] in bound or _records(em) & concept_records:
                return True
            em = entries.get((em.get("parent") or {}).get("blueprintEntity"))
        return False

    out: list[Issue] = []
    names = [e["blueprintEntity"] for e in mapping["entities"]]
    for i, name in enumerate(names):
        if name in names[:i]:  # a second entry would make parent lookups ambiguous: fail closed
            out.append(Issue("CMP-MAP-009", ptr("entities", i, "blueprintEntity"), f"'{name}' is mapped twice"))
    for i, em in enumerate(mapping["entities"]):
        name = em["blueprintEntity"]
        if "parent" in em and em["parent"]["blueprintEntity"] not in entries:
            out.append(Issue("CMP-MAP-009", ptr("entities", i, "parent", "blueprintEntity"),
                             f"'{name}' names parent '{em['parent']['blueprintEntity']}', which has no mapping entry"))
        if em["kind"] == "child" and "parent" not in em:
            out.append(Issue("CMP-MAP-009", ptr("entities", i, "kind"), f"'{name}' is a child entry with no parent"))
        for record in sorted(set(_entry_records(em)), key=repr):  # from any entry, with or without a field on it
            refused = refused_record(record)
            if why := refused or name_problem(record):
                out.append(Issue("CMP-MAP-009", ptr("entities", i),
                                 f"'{name}' names {record!r}: {why}; {HINT_REMOVE_ENTRY if refused else HINT_NAME}"))
        scoped = in_scope(em)
        found: dict[str, list[str]] = {}
        hints: dict[str, set[str]] = {}
        for where, bp_field, record, row, field in _targets(em, entries, i):
            problem = _target_problem(record, row, field, scoped)
            refused = _ledger_problem(record, row)
            if problem is None or (not refused
                                   and _excepted(em, bound, bp_field, record, row, field, mapping, environment)):
                continue
            found.setdefault(where, []).append(f"{problem} ({_label(record, row, field)})")
            settable = problem in ("a rigid engine field", "a record or row the rigid list does not know")
            hints.setdefault(where, set()).add(HINT_REMOVE if refused else HINT_SETTING if settable
                                              else HINT_CONSENT if problem == CONSENT else HINT_SWITCH if problem == SWITCH
                                              else HINT_NAME)
        for where, problems in found.items():  # one issue per mapped field, naming every refused target
            hint = next(h for h in (HINT_REMOVE, HINT_NAME, HINT_CONSENT, HINT_SWITCH, HINT_SETTING) if h in hints[where])
            out.append(Issue("CMP-MAP-009", where, f"'{name}' maps onto {'; '.join(problems)}; {hint}"))
    return out


def check_concepts(mapping: dict, blueprint: dict) -> list[Issue]:
    """CMP-MAP-010: the mapping's concepts are exactly the Blueprint's binding, with the records the list names."""
    bound = bindings(blueprint)
    listed = _rigid_list()["concepts"]
    out: list[Issue] = []
    claimed: dict[str, set[str]] = {}
    for i, em in enumerate(mapping["entities"]):
        name = em["blueprintEntity"]
        concepts = set(em.get("concepts", []))
        if concepts or name in bound:
            claimed.setdefault(name, set()).update(concepts)
        if concepts != bound.get(name, set()):
            out.append(Issue("CMP-MAP-010", ptr("entities", i, "concepts"),
                             f"'{name}' maps concepts {sorted(concepts)} but the Blueprint binds {sorted(bound.get(name, set()))}"))
        for concept in sorted(concepts):
            if concept not in listed:
                out.append(Issue("CMP-MAP-010", ptr("entities", i, "concepts"),
                                 f"concept '{concept}' has no engine record in the rigid list"))
            elif _records(em) != set(listed[concept]):
                out.append(Issue("CMP-MAP-010", ptr("entities", i),
                                 f"'{name}' maps {sorted(_records(em))} for '{concept}', the list names {sorted(listed[concept])}"))
    for entity, concepts in sorted(bound.items()):
        missing = sorted(concepts - claimed.get(entity, set()))
        if missing and entity not in claimed:
            out.append(Issue("CMP-MAP-010", "/entities",
                             f"Blueprint binds {missing} to '{entity}' but the mapping has no entry for it"))
    return out


@lru_cache(maxsize=1)
def _blueprint_schema() -> dict:
    return json.loads((CONTRACTS / "blueprint.schema.json").read_text(encoding="utf-8"))


# Keys every module block has that are not settings: the component id, concept bindings, roles and provenance.
NOT_SETTINGS = frozenset({"component", "entities", "roles", "provenance"})


def setting_exists(path: str) -> bool:
    """True when `<module>.<key>...` names a property of that module's block in the Blueprint contract, other than
    the module itself and its component, entities, roles or provenance."""
    parts = path.split(".")
    if len(parts) < 2 or parts[1] in NOT_SETTINGS:
        return False
    schema = _blueprint_schema()

    def resolve(node: Any) -> dict:
        while isinstance(node, dict) and "$ref" in node:
            node = schema["$defs"][node["$ref"].rsplit("/", 1)[1]]
        return node if isinstance(node, dict) else {}

    node = resolve(schema["$defs"]["modules"])
    for part in parts:
        node = resolve(node).get("properties", {}).get(part)
        if node is None:
            return False
    return True


def _rigid_target(setting: dict) -> str | None:
    """The first target of a setting that is a rigid engine field or on a record the rigid list does not know."""
    for t in setting["engineTargets"]:
        rigid, known = lookup(t["engineDocType"])
        if t["engineField"] in rigid or not known:
            return f"{t['engineDocType']}.{t['engineField']}"
    return None


def check_settings(mapping: dict, blueprint: dict, resolved: dict[str, dict]) -> list[Issue]:
    """CMP-MAP-011 (rule 9): only the certified component writes a rigid field through a setting, and it is the component
    that the Blueprint names."""
    out: list[Issue] = []
    for i, s in enumerate(mapping.get("moduleSettings", [])):
        if not setting_exists(s["setting"]):
            out.append(Issue("CMP-MAP-011", ptr("moduleSettings", i, "setting"),
                             f"'{s['setting']}' is not a module setting of the Blueprint contract"))
        if problem := writer_problem(s, blueprint, resolved, _rigid_target(s)):
            out.append(Issue("CMP-MAP-011", ptr("moduleSettings", i, "setBy"), f"setting '{s['setting']}' {problem}"))
        for j, t in enumerate(s["engineTargets"]):
            writer = s["setBy"] == "adapter" or t.get("adapterOwned")
            rigid, known = lookup(t["engineDocType"])
            if not FIELD_NAME.fullmatch(t["engineField"]):
                why = "an engine field name that is not plain snake case"
            elif t["engineField"] in RESERVED_KEYS:
                why = "the engine's reserved document key"
            elif t["engineField"] in CONSENT_FIELDS:
                why = CONSENT
            elif is_switch(t["engineDocType"], t["engineField"]):
                why = SWITCH
            elif refused := refused_record(t["engineDocType"]):
                why = refused
            elif problem := name_problem(t["engineDocType"]):
                why = problem
            elif (t["engineDocType"], t["engineField"]) in BILLING_SELECTORS and s["setting"] not in BILLING_SETTINGS:
                why = "a billing selector, which only a billing setting reaches"
            elif writer and t["engineField"] in rigid:
                why = "a rigid engine field"
            elif writer and not known:
                why = "a record the rigid list does not know"
            else:
                continue
            who = (" written by the adapter" if s["setBy"] == "adapter" else " through an adapter-owned field") if writer else ""
            out.append(Issue("CMP-MAP-011", ptr("moduleSettings", i, "engineTargets", j),
                             f"setting '{s['setting']}'{who} reaches {why} ({t['engineDocType']}.{t['engineField']})"))
    return out


def check_engine_flags(mapping: dict) -> list[Issue]:
    """CMP-MAP-011: the adapter writes a consent flag only on the listed unsubscribe fields."""
    flags = ((mapping.get("marketingAudience") or {}).get("consent") or {}).get("engineFlags", [])
    return [Issue("CMP-MAP-011", ptr("marketingAudience", "consent", "engineFlags", k),
                  f"the adapter writes consent flags only on Lead or Contact unsubscribed, "
                  f"not {f['engineDocType']!r}.{f['engineField']!r}")
            for k, f in enumerate(flags) if (f["engineDocType"], f["engineField"]) not in ENGINE_FLAGS]


# The engine's supported document operations an `engineMethod` may name (schema: "never a raw ledger write").
# Full-string forms only; <R> is an engine record in Title Case words. Anything else is refused (fail closed).
_RECORD = r"([A-Z][A-Za-z0-9]*(?: [A-Z][A-Za-z0-9]*)*)"
METHOD_FORMS = (
    re.compile(r"^(?:insert|submit|cancel)$"),
    re.compile(rf"^insert a draft {_RECORD} through the document API$"),
    re.compile(rf"^(?:submit|cancel) the {_RECORD} document$"),
    re.compile(rf"^mapped document: make an? {_RECORD} from the {_RECORD}(?:, with stock update switched off)?$"),
)
METHOD_HINT = ("'insert', 'submit', 'cancel', 'insert a draft <Record> through the document API', "
               "'submit|cancel the <Record> document' or 'mapped document: make a <Record> from the <Record>' "
               "('make an <Record>' too; ', with stock update switched off' may follow), where <Record> is an "
               "engine record in Title Case words that an entry of this mapping maps")


def method_problem(method: Any, mapped: set[str]) -> str | None:
    """Why an operation's free-text `engineMethod` is refused, or None. It must be one of the supported forms
    (METHOD_FORMS), and every record it names must be an engine record the mapping itself maps (`mapped`, which
    CMP-MAP-009 already checks for ledger records and lookalike names), and not a refused record (REFUSED_KEYS) or irregular name."""
    if not isinstance(method, str) or not (method.isascii() and method.isprintable()) or " ".join(method.split()) != method:
        return f"an engine method with hidden or irregular characters ({method!r})"
    match = next((m for m in (f.fullmatch(method) for f in METHOD_FORMS) if m), None)
    if match is None:
        return f"an engine method that is not a supported document operation ({method!r})"
    for record in match.groups():
        if refused := refused_record(record):
            return f"{refused} ({record!r})"
        if problem := name_problem(record):
            return problem
        if record not in mapped:
            return f"a record no entry of this mapping maps ({record!r})"
    return None


def method_records(method: str) -> tuple[str, ...]:
    """The engine records a supported `engineMethod` form names (none for a bare verb or an unsupported form)."""
    match = next((m for m in (f.fullmatch(method) for f in METHOD_FORMS) if m), None)
    return match.groups() if match else ()


def entry_records(em: dict) -> set[str]:
    """The engine records a mapping entry writes (none for a platform record)."""
    return _records(em)


def check_operations(mapping: dict) -> list[Issue]:
    """CMP-MAP-009: an operation's engine method is never a raw ledger write or a rigid-field write (schema
    `engineMethod`, engine-mapping.md rule 10). No exception, in every environment and status."""
    mapped = {r for em in mapping["entities"] for r in _records(em)}
    out: list[Issue] = []
    for k, op in enumerate(mapping.get("operations", [])):
        if problem := method_problem(op.get("engineMethod"), mapped):
            out.append(Issue("CMP-MAP-009", ptr("operations", k, "engineMethod"),
                             f"operation '{op.get('id')}' names {problem}; use one of {METHOD_HINT}; "
                             f"never a ledger, ledger repost or engine configuration record"))
    return out


def check(mapping: Any, blueprint: dict, resolved: dict[str, dict], environment: str) -> list[Issue]:
    return (check_rigid_targets(mapping, blueprint, environment) + check_concepts(mapping, blueprint)
            + check_settings(mapping, blueprint, resolved) + check_engine_flags(mapping) + check_operations(mapping))
