"""Rigid engine targets and module concepts in an engine mapping (contracts/engine-mapping.md 0.3.0 rules 8 and 9,
"How a concept reaches the adapter"; ADR-0121; BPL-062). Ledger-adjacent rigid zone: every unknown fails closed.

The compiler computes nothing here. It refuses a mapping that would let a Blueprint field, or a module setting the
adapter writes, reach a valuation, costing, posting, tax or ledger field the engine owns
(contracts/engine-rigid-fields.json), and a mapping whose concepts differ from the Blueprint's binding.

- CMP-MAP-009: a Blueprint field lands on a rigid engine field of any record or row the list knows (from any entry),
  or, from an entry in scope, on a record or row the rigid list does not know. In scope: every entry with `concepts`,
  every entry whose engine record is a concept record, every entry whose Blueprint entity the Blueprint binds to a
  concept, and their child entries. `via` key fields count as targets; an entity mapped twice refuses.
- CMP-MAP-010: an entry's concepts differ from the Blueprint's binding for that entity, a bound concept has no entry,
  a concept is not in the rigid list, or an entry does not map exactly the engine records the list names.
- CMP-MAP-011: a setting the adapter writes, or an adapter-owned field, reaches a rigid field, or a setting the adapter
  writes reaches a record the rigid list does not know.

One dated exception (engine-mapping.md rule 8): the golden-path item puts `cost_price` on Item `valuation_rate` and
`selling_price` on Item Price `price_list_rate`. It is honoured only for that exact entity, field and target, on a
draft mapping, outside production, while the entry has no `concepts` and the Blueprint binds no concept to the entity.
Anything else refuses; production needs the two fields resolved (moved to `unmapped` or to a certified component).
"""
from __future__ import annotations

import json
from functools import lru_cache
from typing import Any, Iterator

from ._deps import CONTRACTS
from .result import Issue, ptr

# (blueprintEntity, blueprintField, record, row, engineField): engine-mapping.md rule 8, dated exception.
# Deleted (BPL-062 remaining work) once the contract example moves cost_price and selling_price to `unmapped`.
GOLDEN_EXCEPTION = {
    ("item", "cost_price", "Item", None, "valuation_rate"),
    ("item", "selling_price", "Item Price", None, "price_list_rate"),
    ("item", "selling_price", "Item Price", None, "item_code"),  # the via key the adapter writes on the price row
    ("item", "selling_price", "Item Price", None, "price_list"),
}


@lru_cache(maxsize=1)
def _rigid_list() -> dict:
    return json.loads((CONTRACTS / "engine-rigid-fields.json").read_text(encoding="utf-8"))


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


def rigid_fields(record: str | None, row: str | None = None) -> frozenset[str] | None:
    """Rigid field names of a record, of a row of it, or of a row type through every parent that lists it.

    None when the list knows neither the record nor the row type (callers fail closed)."""
    types = _rigid_list()["recordTypes"]
    if not isinstance(record, str) or (row is not None and not isinstance(row, str)):
        return None
    if row:
        if record not in types or (row not in types[record].get("rows", {}) and row not in types):
            return None
        groups = list(types[record].get("rows", {}).get(row, {}).values())
        groups += list(types.get(row, {}).get("fields", {}).values())
    elif record in types:
        groups = list(types[record].get("fields", {}).values())
    elif record in _row_parents():
        groups = [g for parent in _row_parents()[record] for g in types[parent]["rows"][record].values()]
    else:
        return None
    return frozenset(f for fields in groups for f in fields)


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


def _targets(em: dict, entries: dict[str, dict], i: int) -> Iterator[tuple[str, str | None, str | None, str, str]]:
    """(pointer, blueprintField, record, row, engineField) for every engine field a Blueprint field of `em` reaches."""
    parent = entries.get((em.get("parent") or {}).get("blueprintEntity"))
    for j, fm in enumerate(em["fields"]):
        where = ptr("entities", i, "fields", j)
        if fm.get("engineField") and "engineDocType" not in em:  # no single record: fail closed as unknown
            yield where, fm["blueprintField"], None, None, fm["engineField"]
        if fm.get("engineField") and "engineDocType" in em:
            if parent is not None and "engineDocType" in parent:
                yield where, fm["blueprintField"], parent["engineDocType"], em["engineDocType"], fm["engineField"]
            elif parent is not None:  # a child of a multi-record or platform entry: no single parent record
                yield where, fm["blueprintField"], None, em["engineDocType"], fm["engineField"]
            else:
                yield where, fm["blueprintField"], em["engineDocType"], fm.get("engineRow"), fm["engineField"]
        if "via" in fm:
            for target in [fm["via"]["engineField"], *fm["via"].get("key", {})]:  # key fields are written too
                yield where, fm["blueprintField"], fm["via"]["engineDocType"], None, target
    for k, rec in enumerate(em.get("engineRecords", [])):
        where = ptr("entities", i, "engineRecords", k)
        fields = [(f, t) for f, t in rec.get("fieldTargets", {}).items() if t]
        fields += [(None, t) for t in rec.get("fixedValues", {})]
        parents = (rec.get("asRowsOf") or {}).get("engineDocTypes") or [None]
        for bp_field, target in fields:
            for p in parents:
                if p:
                    yield where, bp_field, p, rec["engineDocType"], target
                else:
                    yield where, bp_field, rec["engineDocType"], None, target


def _excepted(em: dict, bound: dict[str, set[str]], bp_field: str | None, record: str | None, row: str | None,
              field: str, mapping: dict, environment: str) -> bool:
    return (mapping["status"] == "draft" and environment == "sandbox" and "concepts" not in em
            and em["blueprintEntity"] not in bound and "parent" not in em
            and (em["blueprintEntity"], bp_field, record, row, field) in GOLDEN_EXCEPTION)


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
        scoped = in_scope(em)
        for where, bp_field, record, row, field in _targets(em, entries, i):
            rigid = rigid_fields(record, row)
            if rigid is not None and field not in rigid:
                continue
            if rigid is None and not scoped:  # outside rule 8's scope only a known rigid field refuses
                continue
            if _excepted(em, bound, bp_field, record, row, field, mapping, environment):
                continue
            target = f"{record}{'/' + row if row else ''}.{field}"
            why = "a record or row the rigid list does not know" if rigid is None else "a rigid engine field"
            out.append(Issue("CMP-MAP-009", where,
                             f"'{em['blueprintEntity']}' maps onto {why} ({target}); reach it through a module "
                             f"setting written by the certified component, or list the field under unmapped"))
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


def check_settings(mapping: dict) -> list[Issue]:
    """CMP-MAP-011 (rule 9): only the certified component writes a rigid field through a setting."""
    out: list[Issue] = []
    for i, s in enumerate(mapping.get("moduleSettings", [])):
        for j, t in enumerate(s["engineTargets"]):
            rigid = rigid_fields(t["engineDocType"])
            adapter = s["setBy"] == "adapter"
            if rigid is None and (adapter or t.get("adapterOwned")):
                why = "a record the rigid list does not know"
            elif rigid is not None and t["engineField"] in rigid and (adapter or t.get("adapterOwned")):
                why = "a rigid engine field"
            else:
                continue
            out.append(Issue("CMP-MAP-011", ptr("moduleSettings", i, "engineTargets", j),
                             f"setting '{s['setting']}' written by the adapter reaches {why} "
                             f"({t['engineDocType']}.{t['engineField']})"))
    return out


def check(mapping: Any, blueprint: dict, environment: str) -> list[Issue]:
    return (check_rigid_targets(mapping, blueprint, environment) + check_concepts(mapping, blueprint)
            + check_settings(mapping))
