"""Checks of the Blueprint-to-engine mapping (contracts/engine-mapping.schema.json) against the Blueprint being
compiled. The mapping contributes no value to the artifact (steps are engine-neutral); it is a gate: a mapping that
does not fit the Blueprint, names unknown keys, or would understate ledger risk refuses the compile. A change of modules
has a mapping for each revision, and the two are compared (mapping_conflicts)."""
from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from jsonschema import Draft202012Validator

from ._deps import CONTRACTS, canonical
from . import allowed_names, rigid
from .components import touches_ledger_or_tax
from .result import Issue, ptr

UNVERIFIED_PREFIX = "UNVERIFIED"


@lru_cache(maxsize=1)
def _validator() -> Draft202012Validator:
    schema = json.loads((CONTRACTS / "engine-mapping.schema.json").read_text(encoding="utf-8"))
    return Draft202012Validator(schema)


def check_mapping(mapping: Any, blueprint: dict, resolved: dict[str, dict], environment: str) -> list[Issue]:
    """Every issue that makes this mapping unusable for this Blueprint in this environment."""
    if not isinstance(mapping, dict):
        return [Issue("CMP-MAP-001", "", "engine mapping must be a JSON object")]
    schema_issues = [Issue("CMP-MAP-001", ptr(*e.absolute_path), f"mapping schema: {e.validator} failed")
                     for e in _validator().iter_errors(mapping)]
    if schema_issues:  # shape unknown: the cross-checks below would guess
        return schema_issues
    issues: list[Issue] = []
    meta = blueprint["meta"]
    target = meta.get("engineTarget") or {}
    engine = mapping["engine"]
    if engine["adapter"] != target.get("adapter"):
        issues.append(Issue("CMP-MAP-003", "/engine/adapter",
                            f"mapping adapter '{engine['adapter']}' differs from the Blueprint's '{target.get('adapter')}'"))
    vs = engine["versionSet"]
    if vs != target.get("versionSet") and not (mapping["status"] == "draft" and vs.startswith(UNVERIFIED_PREFIX)):
        issues.append(Issue("CMP-MAP-003", "/engine/versionSet",
                            f"mapping version set differs from the Blueprint's '{target.get('versionSet')}'"))
    if mapping["blueprintRef"]["contract"] != meta.get("schemaVersion"):
        issues.append(Issue("CMP-MAP-004", "/blueprintRef/contract",
                            f"mapping targets Blueprint contract '{mapping['blueprintRef']['contract']}', "
                            f"the Blueprint is '{meta.get('schemaVersion')}'"))
    if environment == "production" and mapping["status"] != "verified":
        issues.append(Issue("CMP-MAP-005", "/status", "a mapping that is not 'verified' cannot compile for production"))
    issues += _check_refs(mapping, blueprint)
    issues += _check_grants(mapping, blueprint)
    issues += _check_ledger(mapping, blueprint, resolved)
    issues += _check_human_floor(mapping)
    issues += _check_rounding(mapping, blueprint)
    issues += allowed_names.check(mapping)  # rule 10: only the names of the list (BPL-047, ADR-0199)
    issues += rigid.check(mapping, blueprint, resolved, environment)  # rules 8 to 10, concept binding (BPL-062)
    return issues


def _index(blueprint: dict) -> tuple[dict, dict]:
    entities = {e["id"]: e for e in blueprint.get("entities", [])}
    roles = {r["id"]: r for r in blueprint.get("roles", [])}
    return entities, roles


def _fields(entity: dict) -> dict:
    return {f["id"]: f for f in entity.get("fields", [])}


def _check_refs(mapping: dict, blueprint: dict) -> list[Issue]:
    entities, roles = _index(blueprint)
    out: list[Issue] = []

    def need_entity(name: str, where: str) -> dict | None:
        if name not in entities:
            out.append(Issue("CMP-MAP-002", where, f"entity '{name}' is not in the Blueprint"))
            return None
        return entities[name]

    for i, em in enumerate(mapping["entities"]):
        e = need_entity(em["blueprintEntity"], ptr("entities", i, "blueprintEntity"))
        if e is None:
            continue
        fields = _fields(e)
        for j, fm in enumerate(em["fields"]):
            f = fields.get(fm["blueprintField"])
            where = ptr("entities", i, "fields", j)
            if f is None:
                out.append(Issue("CMP-MAP-002", where, f"field '{e['id']}.{fm['blueprintField']}' is not in the Blueprint"))
            elif f.get("type") != fm["blueprintType"]:
                out.append(Issue("CMP-MAP-002", where + "/blueprintType",
                                 f"'{e['id']}.{f['id']}' is '{f.get('type')}' in the Blueprint, not '{fm['blueprintType']}'"))
        parent = em.get("parent")
        if parent:
            pe = need_entity(parent["blueprintEntity"], ptr("entities", i, "parent", "blueprintEntity"))
            rels = {r["id"]: r for r in (pe or {}).get("relations", [])}
            rel = rels.get(parent["relation"])
            if pe is not None and (rel is None or rel.get("target") != e["id"]):
                out.append(Issue("CMP-MAP-002", ptr("entities", i, "parent", "relation"),
                                 f"'{pe['id']}' has no relation '{parent['relation']}' to '{e['id']}'"))
    for i, rm in enumerate(mapping["roles"]):
        if rm["blueprintRole"] not in roles:
            out.append(Issue("CMP-MAP-002", ptr("roles", i, "blueprintRole"), f"role '{rm['blueprintRole']}' is not in the Blueprint"))
        for j, g in enumerate(rm["grants"]):
            e = need_entity(g["blueprintEntity"], ptr("roles", i, "grants", j, "blueprintEntity"))
            for k, mask in enumerate(g.get("fieldMasks", [])):
                if e is not None and mask["blueprintField"] not in _fields(e):
                    out.append(Issue("CMP-MAP-002", ptr("roles", i, "grants", j, "fieldMasks", k),
                                     f"field '{e['id']}.{mask['blueprintField']}' is not in the Blueprint"))
    for i, op in enumerate(mapping["operations"]):
        for key in ("fromEntity", "toEntity"):
            if key in op:
                need_entity(op[key], ptr("operations", i, key))
    for i, u in enumerate(mapping.get("unmapped", [])):
        e = need_entity(u["blueprintEntity"], ptr("unmapped", i, "blueprintEntity"))
        if e is not None and u["blueprintField"] not in _fields(e):
            out.append(Issue("CMP-MAP-002", ptr("unmapped", i, "blueprintField"),
                             f"field '{e['id']}.{u['blueprintField']}' is not in the Blueprint"))
    return out


def _check_grants(mapping: dict, blueprint: dict) -> list[Issue]:
    """A grant may not exceed what the Blueprint role allows on that entity (engine-mapping.md, Roles)."""
    _, roles = _index(blueprint)
    out = []
    for i, rm in enumerate(mapping["roles"]):
        role = roles.get(rm["blueprintRole"])
        if role is None:
            continue
        allowed = {p["entity"]: set(p.get("actions", [])) for p in role.get("permissions", [])}
        for j, g in enumerate(rm["grants"]):
            extra = sorted(set(g["actions"]) - allowed.get(g["blueprintEntity"], set()))
            if extra:
                out.append(Issue("CMP-MAP-006", ptr("roles", i, "grants", j, "actions"),
                                 f"grant exceeds Blueprint role '{role['id']}' on '{g['blueprintEntity']}': {', '.join(extra)}"))
    return out


def _check_ledger(mapping: dict, blueprint: dict, resolved: dict[str, dict]) -> list[Issue]:
    """An entity the mapping says posts stock or ledger entries must be bound to a ledger or tax component, so the
    artifact's touchesLedgerOrTax (and with it the team review) cannot be understated."""
    entities, _ = _index(blueprint)
    out = []
    for i, em in enumerate(mapping["entities"]):
        e = entities.get(em["blueprintEntity"])
        if e is None or em["ledgerEffect"] == "none":
            continue
        bound = [resolved.get(b["component"]) for b in e.get("components", [])]
        if not any(m is not None and touches_ledger_or_tax(m) for m in bound):
            out.append(Issue("CMP-MAP-007", ptr("entities", i, "ledgerEffect"),
                             f"'{e['id']}' has ledger effect '{em['ledgerEffect']}' but no bound ledger or tax component"))
    return out


def _check_human_floor(mapping: dict) -> list[Issue]:
    """CMP-MAP-012 (engine-mapping.md rule 3, ADR-0027): every submit or cancel of an entry with a ledger effect
    carries `humanFloor: true`, in every environment and status. An operation submits or cancels when its
    `blueprintAction` or the verb of its `engineMethod` says so. It acts on its `toEntity` and `fromEntity` entries,
    the entries whose engine record its method names, their parent and child entries, and their engine records; it posts when one of those
    entries has a ledger effect or one of those records is the record of an entry that has. An operation that names
    no entry, or an entity with no mapping entry, fails closed. The declared `ledgerEffect` is trusted (Q-898)."""
    entries = {em["blueprintEntity"]: em for em in mapping["entities"]}
    records = {r for em in mapping["entities"] if em["ledgerEffect"] != "none" for r in rigid.entry_records(em)}
    out = []
    for k, op in enumerate(mapping["operations"]):
        method = op["engineMethod"]
        verbs = {op["blueprintAction"].strip().lower(), *method.strip().lower().split()[:1]}
        if op["humanFloor"] is True or not verbs & {"submit", "cancel"}:
            continue
        named = set(rigid.method_records(method))
        acted = [op[key] for key in ("toEntity", "fromEntity") if key in op]
        unknown = not (acted or named)
        acted += [em["blueprintEntity"] for em in mapping["entities"] if rigid.entry_records(em) & named]
        posts = bool(named & records)
        seen: set[str] = set()
        while acted:
            name = acted.pop()
            if name in seen:
                continue
            seen.add(name)
            em = entries.get(name)
            if em is None:
                unknown = True
                continue
            posts = posts or em["ledgerEffect"] != "none" or bool(rigid.entry_records(em) & records)
            if "parent" in em:
                acted.append(em["parent"]["blueprintEntity"])
            acted += [c["blueprintEntity"] for c in mapping["entities"]
                      if (c.get("parent") or {}).get("blueprintEntity") == name]
        if posts:
            why = "acts on an entry with a ledger effect; set humanFloor to true (a person approves it)"
        elif unknown:
            why = ("names no mapped entry it acts on; set humanFloor to true, or name its mapped entry through "
                   "toEntity")
        else:
            continue
        out.append(Issue("CMP-MAP-012", ptr("operations", k, "humanFloor"),
                         f"operation '{op['id']}' submits or cancels and {why}"))
    return out


def _check_rounding(mapping: dict, blueprint: dict) -> list[Issue]:
    """The engine computes and rounds (ADR-0030, ADR-0033); the compiler only checks that the mapping's stated
    precision agrees with the Blueprint field's precision. No value is computed or chosen here."""
    entities, _ = _index(blueprint)
    out = []
    for i, em in enumerate(mapping["entities"]):
        fields = _fields(entities.get(em["blueprintEntity"], {}))
        for j, fm in enumerate(em["fields"]):
            comp, f = fm.get("computed"), fields.get(fm["blueprintField"])
            if not comp or f is None or "precision" not in f:
                continue
            if comp["rounding"]["precision"] != f["precision"]:
                out.append(Issue("CMP-MAP-008", ptr("entities", i, "fields", j, "computed", "rounding", "precision"),
                                 f"mapping precision {comp['rounding']['precision']} differs from the Blueprint's "
                                 f"{f['precision']} for '{em['blueprintEntity']}.{f['id']}'"))
    return out


FILE_KEYS = {"$schema", "version", "mappingId", "status", "verification", "blueprintRef"}  # they describe the file
_PARTS = {"entities", "roles", "operations", "moduleSettings", "marketingAudience", "unmapped"}


@lru_cache(maxsize=1)
def _entry_validator() -> Draft202012Validator:
    return Draft202012Validator({"$ref": "#/$defs/entityMapping", "$defs": _validator().schema["$defs"]})


def can_stay(entry: dict) -> bool:
    """The mapping schema takes this entry without its concepts: one engine record and at least one mapped field."""
    return _entry_validator().is_valid({k: v for k, v in entry.items() if k != "concepts"})


def mapping_conflicts(was: dict, now: dict, base: dict, target: dict) -> list[Issue]:
    """CMP-MAP-013 (engine-mapping.md rule 11, ADR-0187 Proposed, open point 1): a change of modules has a mapping for
    each revision, `was` and `now`, and each has passed check_mapping with its own. What both revisions have is mapped
    the same in both, its concepts apart. One exception: an entry goes with its module, together with every operation,
    grant (field masks included) and `unmapped` line that names its entity, when each concept it carries belongs to a
    module that the other revision does not have and the schema does not take the entry without a concept. The settings of
    a module, and `marketingAudience`, may be missing where the revision does not have the module; what is there is compared."""
    maps, docs = (was, now), (base, target)
    fields = [{e["id"]: {f["id"] for f in e.get("fields", [])} for e in d.get("entities", [])} for d in docs]
    on = [set(d.get("modules") or {}) for d in docs]
    mapped = [{e["blueprintEntity"] for e in m["entities"]} for m in maps]
    both = {e: fields[0][e] & fields[1][e] for e in fields[0].keys() & fields[1].keys()}
    out = []
    for name in sorted(both):
        if (name in mapped[0]) == (name in mapped[1]):
            continue
        del both[name]
        side = 0 if name in mapped[1] else 1  # the side without the entry
        entries = [e for e in maps[1 - side]["entities"] if e["blueprintEntity"] == name]
        revision = ("base", "target")[side]
        if any(can_stay(e) or {c.split(".")[0] for c in e["concepts"]} & on[side] for e in entries):
            out.append(Issue("CMP-MAP-013", "/entities", f"entity {name}: the mapping of the {revision} revision has no "
                             "entry for it; only an entry that needs a concept goes, with the last module that binds it"))
            continue
        out += [Issue("CMP-MAP-013", "/" + section, f"{what}: its entry went with a module, so the mapping of the "
                      f"{revision} revision may not name the entity") for section, what in _naming(maps[side], name)]
    roles = {r["id"] for r in base.get("roles", [])} & {r["id"] for r in target.get("roles", [])}
    says = [{s["setting"] for s in m.get("moduleSettings", [])} | ({"marketing"} if "marketingAudience" in m else set())
            for m in maps]  # what each mapping says of the modules themselves
    left_out = {n for i in (0, 1) for n in says[1 - i] - says[i] if n.split(".")[0] in on[1 - i] - on[i]}
    a, b = (_shared(m, both, roles, left_out) for m in maps)
    return out + [Issue("CMP-MAP-013", "/" + key[0], f"{key[1]}: the mappings of the two revisions differ")
                  for key in sorted(a.keys() | b.keys()) if a.get(key) != b.get(key)]


def _naming(m: dict, entity: str) -> list[tuple[str, str]]:
    """(section, name) of everything but the entry itself that names this entity in a mapping."""
    out = [("roles", f"grant {r['blueprintRole']}.{entity}") for r in m["roles"] for g in r["grants"]
           if g["blueprintEntity"] == entity]
    out += [("operations", f"operation {o['id']}") for o in m["operations"] if entity in (o.get("fromEntity"), o.get("toEntity"))]
    return out + [("unmapped", f"unmapped {entity}.{u['blueprintField']}") for u in m.get("unmapped", [])
                  if u["blueprintEntity"] == entity]


def _shared(m: dict, both: dict[str, set], roles: set, left_out: set) -> dict[tuple, list]:
    """(section, name) -> what this mapping says of everything that both revisions have (`both`: entity -> its fields),
    but for the settings (and "marketing", the audience) that one mapping leaves out with their module.
    A part this function does not know is compared whole, and what is given twice counts twice."""
    out: dict[tuple, list] = {}

    def put(section: str, name: str, value: Any) -> None:
        out.setdefault((section, name), []).append(canonical(value))  # 1 and true are two values

    for key in m.keys() - FILE_KEYS - _PARTS:
        put(key, f"file {key}", m[key])
    for e in m["entities"]:
        if (name := e["blueprintEntity"]) in both:
            put("entities", f"entity {name}", {k: v for k, v in e.items() if k not in ("concepts", "fields")})
            for f in e["fields"]:
                if f["blueprintField"] in both[name]:
                    put("entities", f"field {name}.{f['blueprintField']}", f)
    for u in m.get("unmapped", []):
        if u["blueprintField"] in both.get(u["blueprintEntity"], ()):
            out[("unmapped", f"unmapped {u['blueprintEntity']}.{u['blueprintField']}")] = [b""]  # its reason is a remark
    for r in m["roles"]:
        if (role := r["blueprintRole"]) in roles:
            put("roles", f"role {role}", {k: v for k, v in r.items() if k != "grants"})
            for g in r["grants"]:
                if g["blueprintEntity"] in both:
                    put("roles", f"grant {role}.{g['blueprintEntity']}", g)
    for o in m["operations"]:
        if all(o[k] in both for k in ("fromEntity", "toEntity") if k in o):
            put("operations", f"operation {o['id']}", o)
    for s in m.get("moduleSettings", []):
        if s["setting"] not in left_out:
            put("moduleSettings", f"setting {s['setting']}", s)
    if "marketing" not in left_out:
        put("marketingAudience", "marketingAudience", m.get("marketingAudience"))
    return out
