"""Module rules (ADR-0079, contracts/blueprint-modules.md): engine rigid-zone fields on bound entities, view date
fields, the timesheet invoicing component, manufacturing warehouses, the marketing messaging and email connectors,
segment filter values, email templates, A/B tests and send windows. The other
module cross-reference rules are in rules_module_cross.py (BPL-060)."""
from __future__ import annotations

import datetime
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from .rules_components import resolve_components
from .report import Report, ValidationContext, as_dict, as_list, items, ptr, sid
from .schema_step import DEFAULT_SCHEMA_PATH, load_schema

RIGID_FIELDS_PATH = DEFAULT_SCHEMA_PATH.parent / "engine-rigid-fields.json"
# A registry manifest counts as an invoicing component when it provides a capability under one of these prefixes
# (BP-MOD-003, #396 line-by-line review item 49).
INVOICING_CAPABILITY_PREFIXES = ("core.sales_invoice.",)
_DATE_TYPES = {"date", "datetime"}
_NON_ALNUM = re.compile(r"[^a-z0-9]")


def norm(name: str) -> str:
    """valuation_rate, valuationRate and ValuationRate are the same engine field."""
    return _NON_ALNUM.sub("", name.lower())


@lru_cache(maxsize=4)
def _load(path: str) -> dict | None:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get("concepts"), dict) else None


def load_rigid_fields(ctx: ValidationContext | None = None) -> dict | None:
    """contracts/engine-rigid-fields.json, or None when it is missing or unreadable (the rule then fails closed)."""
    path = ctx.schema_path.parent / "engine-rigid-fields.json" if ctx and ctx.schema_path else RIGID_FIELDS_PATH
    return _load(str(path))


def _names(groups: object) -> set[str] | None:
    """Names in a category -> list-of-names map; None (fail closed) when it is not a dict of lists of strings."""
    if not isinstance(groups, dict):
        return None
    out: set[str] = set()
    for names in groups.values():
        if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
            return None
        out |= {norm(n) for n in names}
    return out


def rigid_set(data: dict, module: str, concept: str) -> set[str] | None:
    """Engine rigid-zone field names for a module concept: its record types' own fields plus their row fields
    (a Blueprint may model rows inline or as child_table entities). None when the concept is not in the list or a
    record's `fields` or row group is not a dict of lists (fail closed)."""
    records = data["concepts"].get(f"{module}.{concept}")
    if not isinstance(records, list):
        return None
    out: set[str] = set()
    types = as_dict(data.get("recordTypes"))
    for rt in records:
        rec = types.get(rt)
        if not isinstance(rec, dict):
            return None
        groups = [rec.get("fields")]
        rows = rec.get("rows", {})
        if not isinstance(rows, dict):
            return None
        groups += list(rows.values())
        for g in groups:
            names = _names(g)
            if names is None:
                return None
            out |= names
    return out


def _entities(bp: dict) -> dict[str, tuple[int, dict]]:
    return {e["id"]: (i, e) for i, e in items(bp.get("entities")) if sid(e.get("id"))}


def rule_modules(bp: dict, ctx: ValidationContext | None, rep: Report) -> None:
    modules = as_dict(bp.get("modules"))
    if not modules:
        return
    ents = _entities(bp)
    _rigid_fields(modules, ents, load_rigid_fields(ctx), rep)
    _view_dates(as_dict(modules.get("projects")), ents, rep)
    _invoicing(bp, as_dict(modules.get("projects")), ctx, rep)
    _warehouses(bp, as_dict(modules.get("manufacturing")), rep)
    mkt = as_dict(modules.get("marketing"))
    _messaging(bp, mkt, load_schema(ctx).get("x-messaging-connectors"), rep)
    _segment_identifiers(bp, mkt, as_dict(modules.get("crm")), ents, rep)
    _email_channel(bp, mkt, load_schema(ctx).get("x-email-connectors"), rep)
    _email_templates(bp, mkt, ents, rep)
    _ab_tests(mkt, rep)
    _send_windows(mkt, rep)


def _rows(eid: str, ents: dict) -> list[str]:
    """The bound entity and every entity reached from it through child_table relations, at any depth."""
    seen, todo = [eid], [eid]
    while todo:
        for _, rel in items(ents[todo.pop()][1].get("relations")):
            tgt = sid(rel.get("target"))
            if rel.get("kind") == "child_table" and tgt in ents and tgt not in seen:
                seen.append(tgt)
                todo.append(tgt)
    return seen


def _implementers(ents: dict, component: object) -> list[str]:
    """Entities whose components include the module component with mode implements (named binding or not)."""
    if not sid(component):
        return []
    return [eid for eid, (_, e) in ents.items()
            if any(c.get("component") == component and c.get("mode") == "implements" for _, c in items(e.get("components")))]


def _rigid_fields(modules: dict, ents: dict, data: dict | None, rep: Report) -> None:
    """BP-MOD-001: no Blueprint field, relation id or component parameter on a module-bound entity, on an entity that
    implements the module component, or on their child_table rows, declares, overrides, renames or sets a default or
    options on an engine rigid-zone field (contracts/engine-rigid-fields.json). Custom fields with any other name
    are plain data and pass. An entity that implements the module component without a named binding is checked
    against every concept of that module."""
    if data is None:
        rep.error("BP-MOD-001", ptr("modules"), "the engine rigid-zone field list is missing or unreadable")
        return
    for key, module in modules.items():
        module = as_dict(module)
        bound = {eid: concept for concept, eid in as_dict(module.get("entities")).items() if sid(eid) and eid in ents}
        targets: list[tuple[str, set[str], str]] = []  # (entity id, rigid names, label)
        for concept, eid in as_dict(module.get("entities")).items():
            if not sid(eid) or eid not in ents:
                continue
            rigid = rigid_set(data, key, concept)
            if rigid is None:
                rep.error("BP-MOD-001", ptr("modules", key, "entities", concept),
                          f"no usable engine rigid-zone field list for concept {key}.{concept}")
                continue
            targets.append((eid, rigid, f"{key}.{concept}"))
        loose = [e for e in _implementers(ents, module.get("component")) if e not in bound]
        if loose:
            union: set[str] | None = set()
            for name in (n for n in data["concepts"] if n.startswith(f"{key}.")):
                one = rigid_set(data, key, name.split(".", 1)[1])
                union = None if one is None or union is None else union | one
            if not union:
                for eid in loose:
                    rep.error("BP-MOD-001", ptr("modules", key, "component"),
                              f"entity '{eid}' implements the {key} component but no usable engine rigid-zone field list exists for module {key}")
            else:
                targets += [(eid, union, f"{key} (implements the module component)") for eid in loose]
        for eid, rigid, label in targets:
            for row in _rows(eid, ents):
                i, ent = ents[row]
                where = f"{label} entity '{eid}'" + (f" (row entity '{row}')" if row != eid else "")
                for j, f in items(ent.get("fields")):
                    fid = sid(f.get("id")) or ""
                    if fid and norm(fid) in rigid:
                        rep.error("BP-MOD-001", ptr("entities", i, "fields", j, "id"),
                                  f"field '{fid}' on {where} is an engine rigid-zone field (engine or certified component only)")
                for r, rel in items(ent.get("relations")):
                    rid = sid(rel.get("id")) or ""
                    if rid and norm(rid) in rigid:
                        rep.error("BP-MOD-001", ptr("entities", i, "relations", r, "id"),
                                  f"relation '{rid}' on {where} is an engine rigid-zone field (engine or certified component only)")
                for c, comp in items(ent.get("components")):
                    for pkey in as_dict(comp.get("parameters")):
                        if norm(pkey) in rigid:
                            rep.error("BP-MOD-001", ptr("entities", i, "components", c, "parameters", pkey),
                                      f"parameter '{pkey}' on {where} sets an engine rigid-zone field")


def _view_dates(projects: dict, ents: dict, rep: Report) -> None:
    """BP-MOD-002: timeline and calendar fields are date or datetime fields of the view's concept entity."""
    bound = as_dict(projects.get("entities"))
    for v, view in items(projects.get("views")):
        eid = sid(bound.get(view.get("concept")))
        if not eid or eid not in ents:
            continue
        types = {f.get("id"): f.get("type") for _, f in items(ents[eid][1].get("fields"))}
        for kind in ("timeline", "calendar"):
            for key, fid in as_dict(view.get(kind)).items():
                if key not in ("startField", "endField") or not sid(fid):
                    continue
                if types.get(fid) not in _DATE_TYPES:
                    rep.error("BP-MOD-002", ptr("modules", "projects", "views", v, kind, key),
                              f"'{fid}' is not a date or datetime field of entity '{eid}'")


def _invoicing(bp: dict, projects: dict, ctx: ValidationContext | None, rep: Report) -> None:
    """BP-MOD-003: the timesheet invoicing component is listed and, when the registry is known, rigid and provides an
    invoicing capability. Without a registry it gives a "not checked" warning."""
    comp = sid(as_dict(projects.get("timesheets")).get("invoicingComponent"))
    if not comp:
        return
    path = ptr("modules", "projects", "timesheets", "invoicingComponent")
    if comp not in {c.get("id") for _, c in items(bp.get("components"))}:
        rep.error("BP-MOD-003", path, f"invoicing component '{comp}' is not listed in components")
        return
    if not (ctx and ctx.registry is not None):
        rep.warn("BP-MOD-003", path, "invoicing component not checked: no registry")
        return
    if not any(isinstance(m, dict) for m in as_list(ctx.registry.get(comp))):
        rep.error("BP-MOD-003", path, f"invoicing component '{comp}' is not in the component registry")
        return
    # Only the manifest the Blueprint selects counts (#396 round-3 review M1): never another registry version.
    m = resolve_components(bp, ctx).get(comp)
    if m is None:
        rep.error("BP-MOD-003", path, f"no registry version of invoicing component '{comp}' satisfies its versionRange")
    elif m.get("kind") != "rigid":
        rep.error("BP-MOD-003", path, f"invoicing component '{comp}' is not a rigid (certified) component")
    elif not any(isinstance(p, dict) and isinstance(p.get("capability"), str)
                 and p["capability"].startswith(INVOICING_CAPABILITY_PREFIXES)
                 for p in as_list(m.get("provides"))):
        rep.error("BP-MOD-003", path, f"invoicing component '{comp}' does not provide an invoicing capability "
                                      f"({' or '.join(p + '*' for p in INVOICING_CAPABILITY_PREFIXES)})")


def _warehouses(bp: dict, mfg: dict, rep: Report) -> None:
    """BP-MOD-004: WIP, finished goods and scrap are locations of kind warehouse and three different ones."""
    wh = as_dict(mfg.get("warehouses"))
    kinds = {l.get("id"): l.get("kind") for _, l in items(bp.get("locations"))}
    seen: dict[str, str] = {}
    for key in ("workInProgress", "finishedGoods", "scrap"):
        lid = sid(wh.get(key))
        if not lid:
            continue
        path = ptr("modules", "manufacturing", "warehouses", key)
        if kinds.get(lid) != "warehouse":
            rep.error("BP-MOD-004", path, f"'{lid}' is not a location of kind warehouse")
        if lid in seen:
            rep.error("BP-MOD-004", path, f"{key} uses the same warehouse '{lid}' as {seen[lid]}")
        seen.setdefault(lid, key)


def _messaging(bp: dict, mkt: dict, allowed, rep: Report) -> None:
    """BP-MOD-005: an enabled messaging channel names an integration that resolves, sends out (direction out or
    both) and uses a DSC-022 messaging connector (#398 line-by-line items 15 and 56). It does not lean on the schema
    step for a missing integration."""
    msg = as_dict(as_dict(mkt.get("channels")).get("messaging"))
    ref = sid(msg.get("integration"))
    path = ptr("modules", "marketing", "channels", "messaging", "integration")
    if not ref:
        if msg.get("enabled") is True:
            rep.error("BP-MOD-005", ptr("modules", "marketing", "channels", "messaging"),
                      "messaging is enabled but names no integration")
        return
    it = next((it for _, it in items(bp.get("integrations")) if it.get("id") == ref), None)
    conn = sid(as_dict(it).get("connector"))
    if not conn:
        rep.error("BP-MOD-005", path, f"integration '{ref}' does not resolve to an integration with a connector")
    elif conn not in {c for c in as_list(allowed) if isinstance(c, str)}:
        rep.error("BP-MOD-005", path, f"integration '{ref}' uses connector '{conn}', not a DSC-022 messaging connector")
    elif it.get("direction") not in ("out", "both"):
        rep.error("BP-MOD-005", path, f"integration '{ref}' does not send out (direction must be out or both)")


_DISPLAY_TYPES = {"string", "text", "integer", "decimal", "money", "percent", "boolean", "date", "datetime", "select"}  # product block fields (fail closed: link, attachment and unknown types refused)
_IDENTIFIER_TYPES = {"phone", "email"}  # contact identifier field types (BP-MOD-006 segments, BP-MOD-008 product blocks)
_NUMERIC_TYPES = {"integer", "decimal", "money", "percent"}


def _email_channel(bp: dict, mkt: dict, allowed, rep: Report) -> None:
    """BP-MOD-007: channels.email.integration resolves to an integration on a DSC-025 email connector that sends out
    (direction out or both, as BP-MOD-005; #412 line-by-line item 38)."""
    ref = sid(as_dict(as_dict(mkt.get("channels")).get("email")).get("integration"))
    if not ref:
        return
    path = ptr("modules", "marketing", "channels", "email", "integration")
    it = next((it for _, it in items(bp.get("integrations")) if it.get("id") == ref), None)
    conn = sid(as_dict(it).get("connector"))
    if not conn:
        rep.error("BP-MOD-007", path, f"integration '{ref}' does not resolve to an integration with a connector")
    elif conn not in {c for c in as_list(allowed) if isinstance(c, str)}:
        rep.error("BP-MOD-007", path, f"integration '{ref}' uses connector '{conn}', not a DSC-025 email connector")
    elif it.get("direction") not in ("out", "both"):
        rep.error("BP-MOD-007", path, f"integration '{ref}' does not send out (direction must be out or both)")


def _email_templates(bp: dict, mkt: dict, ents: dict, rep: Report) -> None:
    """BP-MOD-008: one variant per locale, every meta.locales locale covered; saved block references resolve to a
    block of the same locale; a product block, inline or saved in emailBlocks (#412 line-by-line item 39), names a
    catalogue entity and fields of it."""
    saved = {b.get("id"): b.get("locale") for _, b in items(mkt.get("emailBlocks")) if sid(b.get("id"))}
    locales = {l for l in as_list(as_dict(bp.get("meta")).get("locales")) if isinstance(l, str)}
    catalogue = {sid(as_dict(as_dict(m).get("entities")).get("item")) for m in as_dict(bp.get("modules")).values()} - {None}
    hidden = {(sid(p.get("entity")), sid(f)) for _, r in items(bp.get("roles")) for _, p in items(r.get("permissions"))
              for f in as_list(p.get("hiddenFields"))}                   # a field any role may not see is not for every recipient
    readers: dict = {}                                              # entity -> roles that can read it (visibleToRoles is judged against these)
    for _, r in items(bp.get("roles")):
        for _, p in items(r.get("permissions")):
            if "read" in as_list(p.get("actions")):
                readers.setdefault(sid(p.get("entity")), set()).add(sid(r.get("id")))
    for i, entry in items(mkt.get("emailBlocks")):
        _email_block(as_dict(entry.get("block")), sid(entry.get("locale")), saved, ents, catalogue, hidden, readers,
                     ptr("modules", "marketing", "emailBlocks", i, "block"), rep)
    for t, tpl in items(mkt.get("emailTemplates")):
        seen: set = set()
        for v, var in items(tpl.get("variants")):
            loc = sid(var.get("locale"))
            vpath = ("modules", "marketing", "emailTemplates", t, "variants", v)
            if loc in seen:
                rep.error("BP-MOD-008", ptr(*vpath, "locale"), f"template '{tpl.get('id')}' has two '{loc}' variants")
            seen.add(loc)
            if loc and loc not in locales:
                rep.error("BP-MOD-008", ptr(*vpath, "locale"), f"variant locale '{loc}' is not in meta.locales")
            for b, block in items(var.get("blocks")):
                _email_block(block, loc, saved, ents, catalogue, hidden, readers, ptr(*vpath, "blocks", b), rep)
        for loc in sorted(locales - seen):
            rep.error("BP-MOD-008", ptr("modules", "marketing", "emailTemplates", t, "variants"),
                      f"template '{tpl.get('id')}' has no '{loc}' variant")


def _email_block(block: dict, loc, saved: dict, ents: dict, catalogue: set, hidden: set, readers: dict, path: str, rep: Report) -> None:
    if block.get("type") == "saved":
        ref = sid(block.get("ref"))
        if ref not in saved:
            rep.error("BP-MOD-008", path, f"saved block '{ref}' does not resolve")
        elif saved[ref] != loc:
            rep.error("BP-MOD-008", path, f"saved block '{ref}' is for locale '{saved[ref]}', not '{loc}'")
    elif block.get("type") == "product":
        eid = sid(block.get("entity"))
        if eid not in ents:
            rep.error("BP-MOD-008", path, f"product block entity '{eid}' does not resolve")
            return
        if eid not in catalogue:
            # one block goes into mail to many recipients: only catalogue records, never a person's or a document's
            rep.error("BP-MOD-008", path, f"product block entity '{eid}' is not a catalogue entity (bound to the item concept)")
            return
        fdefs = {sid(f.get("id")): f for _, f in items(ents[eid][1].get("fields"))}
        kinds = {k: f.get("type") for k, f in fdefs.items()}
        for fid in as_list(block.get("fields")):
            if not sid(fid) or fid not in kinds:
                rep.error("BP-MOD-008", path, f"product block field '{fid}' is not a field of entity '{eid}'")
            elif kinds[fid] in _IDENTIFIER_TYPES:
                rep.error("BP-MOD-008", path, f"product block field '{fid}' is a contact identifier ({kinds[fid]})")
            elif fdefs[fid].get("computed") is not None or (eid, fid) in hidden or _restricted(fdefs[fid], readers.get(eid, set())):
                rep.error("BP-MOD-008", path, f"product block field '{fid}' is computed or hidden from a role (hiddenFields or visibleToRoles); a campaign shows it to every recipient")
            elif kinds[fid] not in _DISPLAY_TYPES:
                rep.error("BP-MOD-008", path, f"product block field '{fid}' is a {kinds[fid]} field; only plain display types are allowed")


def _restricted(fdef: dict, readers: set) -> bool:
    """A non-empty visibleToRoles restricts the field unless it lists every role that can read the entity; with no such
    role it is still a restriction (fail closed). Empty or absent means every role with read access (blueprint schema)."""
    vis = {sid(r) for r in as_list(fdef.get("visibleToRoles"))}
    return bool(vis) and (not readers or bool(readers - vis))


_METRIC_TRACKING = {"clicks": "clicks"}  # conversions are counted by code; opens is no winner metric (Q-732)


def _ab_tests(mkt: dict, rep: Report) -> None:
    """BP-MOD-009: variant shares sum to 100; templates resolve; the winner metric has its tracking switched on."""
    templates = {sid(t.get("id")) for _, t in items(mkt.get("emailTemplates"))} - {None}
    tracking = as_dict(as_dict(as_dict(mkt.get("channels")).get("email")).get("tracking"))
    for a, test in items(mkt.get("abTests")):
        base = ("modules", "marketing", "abTests", a)
        shares = [v.get("sharePercent") for _, v in items(test.get("variants"))]
        if not all(type(s) is int for s in shares) or sum(shares) != 100:
            rep.error("BP-MOD-009", ptr(*base, "variants"), f"A/B test '{test.get('id')}' variant shares do not sum to 100")
        refs = [(ptr(*base, "templateId"), sid(test.get("templateId")))] if "templateId" in test else []
        refs += [(ptr(*base, "variants", v, "templateId"), sid(var.get("templateId")))
                 for v, var in items(test.get("variants")) if "templateId" in var]
        for path, ref in refs:
            if ref not in templates:
                rep.error("BP-MOD-009", path, f"email template '{ref}' does not resolve")
        metric = sid(as_dict(test.get("winnerRule")).get("metric"))
        if metric in _METRIC_TRACKING and tracking.get(_METRIC_TRACKING[metric]) is not True:
            rep.error("BP-MOD-009", ptr(*base, "winnerRule", "metric"),
                      f"winner metric '{metric}' needs channels.email.tracking.{_METRIC_TRACKING[metric]} switched on")


def _send_windows(mkt: dict, rep: Report) -> None:
    """BP-MOD-010: each window runs forward within one day; one window per country."""
    seen: set = set()
    for w, win in items(as_dict(as_dict(mkt.get("channels")).get("email")).get("sendWindows")):
        path = ptr("modules", "marketing", "channels", "email", "sendWindows", w)
        start, end = win.get("from"), win.get("to")
        if isinstance(start, str) and isinstance(end, str) and not start < end:
            rep.error("BP-MOD-010", path, f"send window {start} to {end} does not run forward")
        country = sid(win.get("country"))
        if country and country in seen:
            rep.error("BP-MOD-010", path, f"second send window for country '{country}'")
        seen.add(country)


_PRESENCE_OPS = {"is_set", "is_not_set"}
_DATE_TYPES = {"date", "datetime"}
_PHONE_MIN_DIGITS = 8  # 8 digits or more, no upper bound: padding or a second number must not slip through
_ISO_DATE = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})"
                       r"([T ]([0-9]{2}):([0-9]{2})(:([0-9]{2})(\.[0-9]+)?)?(Z|[+-]([0-9]{2}):?([0-9]{2}))?)?")
_ISO_YEARS = range(1900, 2101)  # a real business date; outside it a date-shaped literal is treated as a number
_LONG_WHOLE_NUMBER = 10_000_000  # 8 digits or more on a non-numeric field
_LONG_WHOLE_NUMERIC = 100_000_000  # 9 digits or more on a numeric field (a mobile without its country code); cap 1e9


def _ascii_digits(s: str) -> str:
    """Every Unicode decimal digit (Arabic-Indic, Eastern Arabic-Indic and the rest) as its ASCII digit."""
    return "".join(str(unicodedata.digit(c)) if c.isdigit() else c for c in s)


def _normalise_literal(s: str) -> str:
    """Drops Unicode format characters (category Cf: direction marks, zero-width joiners and the like) and reads
    every dash (category Pd: hyphen, en dash, em dash, minus variants) as '-', then maps digits to ASCII."""
    s = unicodedata.normalize("NFKC", s)   # full-width plus, at sign, brackets, dots and slashes read as ASCII
    out = "".join("-" if unicodedata.category(c) == "Pd" else c for c in s if unicodedata.category(c) != "Cf")
    return _ascii_digits(out)


def _is_real_iso_date(s: str) -> bool:
    """Strict YYYY-MM-DD with an optional time and offset, and a real calendar date and clock time in 1900-2100."""
    m = _ISO_DATE.fullmatch(s)
    if not m or int(m[1]) not in _ISO_YEARS:
        return False
    try:
        datetime.date(int(m[1]), int(m[2]), int(m[3]))
        if m[4]:
            datetime.time(int(m[5]), int(m[6]), int(m[8] or 0))
            if m[11] and not (int(m[11]) < 24 and int(m[12]) < 60):
                return False
    except ValueError:
        return False
    return True


def _resolve_field(field: str, ent: dict, ents: dict) -> tuple[str | None, str]:
    """(field type, '') for `leaf` on the audience entity or `owner.leaf` one hop away, where owner is a relation id
    (checked first) or a link field with a target; (None, reason) when any step does not resolve. A bare relation
    id resolves as type 'relation'."""
    owner, _, leaf = field.rpartition(".")
    target = ent
    if owner:
        rel = next((r for _, r in items(ent.get("relations")) if r.get("id") == owner), None)
        if rel is None:
            link = next((f for _, f in items(ent.get("fields")) if f.get("id") == owner and f.get("type") == "link"), None)
            tid = sid(as_dict(link).get("target")) if link else None
            if link is None:
                return None, f"'{owner}' is not a relation or link field of entity '{ent.get('id')}'"
        else:
            tid = sid(rel.get("target"))
        if tid not in ents:
            return None, f"'{owner}' points at entity '{tid}', which does not exist"
        target = ents[tid][1]
    fld = next((f for _, f in items(target.get("fields")) if f.get("id") == leaf), None)
    if fld is not None:
        return str(fld.get("type")), ""
    if not owner and any(r.get("id") == leaf for _, r in items(target.get("relations"))):
        return "relation", ""
    return None, f"'{leaf}' is not a declared field of entity '{target.get('id')}'"


def _identifier_literal(value: object, ftype: str) -> bool:
    """A literal that looks like a phone number or contains '@', or a whole number of 8 digits or more on a field
    that is not numeric, or of 9 digits or more on a numeric one. Phone check, fail closed: after NFKC and dropping
    Unicode format characters (direction marks and the like), every character that is not a digit of any script is
    a separator (a leading '+', 'tel:', 'ext', dashes, minus, '~', ':' and the rest all count for nothing), and the
    string is refused when it holds 8 or more digits. A real ISO date or datetime (calendar-valid, year 1900 to 2100)
    on a date or datetime field is not a phone number; any other date-shaped literal is refused."""
    for v in value if isinstance(value, list) else [value]:
        if isinstance(v, bool):
            continue
        if isinstance(v, str):
            s = _normalise_literal(v.strip())
            if "@" in s:
                return True
            if _ISO_DATE.fullmatch(s):
                if ftype in _DATE_TYPES and _is_real_iso_date(s):
                    continue
                return True  # date-shaped but not a real date on a date field: its 8 digits are phone-shaped
            if sum(c.isdecimal() for c in s) >= _PHONE_MIN_DIGITS:  # s is already ASCII-digit normalised
                return True
        elif isinstance(v, (int, float)) and float(v).is_integer() \
                and abs(v) >= (_LONG_WHOLE_NUMERIC if ftype in _NUMERIC_TYPES else _LONG_WHOLE_NUMBER):
            return True
    return False


def _hidden_by_role(bp: dict) -> tuple:
    """(role id -> {(entity id, field id)} the role's permissions list in hiddenFields,
    role id -> {entity id} the role holds a permission row on; every row includes read, schema)."""
    hidden: dict = {}
    rows: dict = {}
    for _, r in items(bp.get("roles")):
        rid = sid(r.get("id"))
        for _, p in items(r.get("permissions")):
            rows.setdefault(rid, set()).add(sid(p.get("entity")))
            for f in as_list(p.get("hiddenFields")):
                hidden.setdefault(rid, set()).add((sid(p.get("entity")), sid(f)))
    return hidden, rows


def _filter_visibility(field: str, eid: str, ents: dict, roles: set, hidden_by_role: tuple, presence: bool) -> str:
    """Reason a segment filter reads a field its roles may not see, or ''. A dotted path hops through a declared
    relation or link field of the audience entity to an entity that exists; otherwise it is refused (for a value
    op the resolve check reports it, so it is not reported twice). Steps judged: the link field of a link hop and
    the leaf. Every role of the segment needs a permission row on the audience entity and on the hop target; a
    child_table relation hop of the audience entity whose target is of kind child follows the parent's row (runtime
    UNVERIFIED); every other hop needs a row on its target. A link field that shares a relation's id is judged too,
    and its target needs a row as well. A bare relation id (no .field) needs a row on the relation's target, under
    the same child_table exemption (#616 review Low 4 and Low 5).
    An undeclared leaf has no definition to judge here; the resolve check in _segment_identifiers refuses it."""
    hidden, rows = hidden_by_role
    owner, _, leaf = field.rpartition(".")
    ent = ents[eid][1]
    steps = []
    row_entities = [eid]
    target_id = eid
    if owner:
        link = next((f for _, f in items(ent.get("fields")) if f.get("id") == owner and f.get("type") == "link"), None)
        rel = next((r for _, r in items(ent.get("relations")) if r.get("id") == owner), None)
        if rel is not None:
            target_id = sid(rel.get("target"))
            if link is not None:  # a link field sharing the relation's id is still judged, and its target needs a row
                steps.append((eid, owner, link))
                link_target = sid(link.get("target"))
                if link_target != target_id:
                    row_entities.append(link_target)
        elif link is not None:
            steps.append((eid, owner, link))
            target_id = sid(link.get("target"))
        else:
            return f"'{owner}' is not a relation or link field of entity '{eid}'" if presence else ""
        if target_id not in ents:
            return f"'{owner}' points at entity '{target_id}', which does not exist" if presence else ""
        child = rel is not None and rel.get("kind") == "child_table" and ents[target_id][1].get("kind") == "child"
        if not child:
            row_entities.append(target_id)
    else:
        bare = next((r for _, r in items(ent.get("relations")) if r.get("id") == leaf), None)
        if bare is not None:  # a bare relation id shows which members have a record in its target (#616 Low 4)
            bare_target = sid(bare.get("target"))
            if bare_target not in ents:
                return f"relation '{leaf}' points at entity '{bare_target}', which does not exist"
            if not (bare.get("kind") == "child_table" and ents[bare_target][1].get("kind") == "child"):
                row_entities.append(bare_target)
    for r in sorted(roles):
        missing = next((e for e in row_entities if e not in rows.get(r, ())), None)
        if missing is not None:
            return f"role '{r}' of the segment has no permission row on entity '{missing}'"
    fdef = next((f for _, f in items(ents[target_id][1].get("fields")) if f.get("id") == leaf), None)
    steps.append((target_id, leaf, fdef))
    return _judge(steps, roles, hidden)


def _judge(steps: list, roles: set, hidden: dict) -> str:
    for step_eid, fid, fd in steps:
        if any((step_eid, fid) in hidden.get(r, ()) for r in roles):
            return f"'{fid}' is in hiddenFields of a role that sees the segment"
        if fd is not None and fd.get("computed") is not None:
            return f"'{fid}' is a computed field"
        if fd is not None and _restricted(fd, roles):
            return f"'{fid}' is visible only to roles that do not include every role of the segment"
    return ""


def _segment_identifiers(bp: dict, mkt: dict, crm: dict, ents: dict, rep: Report) -> None:
    """BP-MOD-006 (#398 round-2 review M2, line-by-line items 53 and 57), fail closed. A filter with a value (any op
    other than is_set and is_not_set) is refused when its audience, relation hop or field does not resolve, when the
    field is a contact identifier (type phone or email, on the audience entity or one hop away through a relation or
    a link field), or when the value looks like a phone number or an email address (or is a long whole number on a
    non-numeric field) whatever the field type. A presence test carries no value, but its field must resolve too
    (BPL-060): an undeclared field cannot be hidden, so nothing could limit who sees the member count. On a dotted
    path, for every op, the owner must be a declared relation or link field of the audience entity and its target
    entity must exist. Literal values would keep personal data in Blueprint versions and diffs. Unresolved
    audience: one error per segment with a filter, at its audience.

    Field visibility (#398 post-merge review, finding 1; line-by-line items 3 and 15), every op including presence:
    a filter is refused when a field it reads (the leaf, and the link field of a link hop) is computed, is in
    `hiddenFields` of a role in the segment's `visibleToRoles`, or has its own `visibleToRoles` that lacks a role
    of the segment, or when a role of the segment has no permission row on the audience entity or the hop target
    (a child_table target follows the parent's row). Otherwise the member count or the recipients would reveal a
    value the role may not see."""
    bound = as_dict(crm.get("entities"))
    hidden_by_role = _hidden_by_role(bp)
    for i, seg in items(mkt.get("segments")):
        roles = {sid(r) for r in as_list(seg.get("visibleToRoles"))} - {None}
        for j, flt in items(seg.get("filters")):
            eid0 = sid(bound.get(seg.get("audience")))
            if eid0 in ents and isinstance(flt.get("field"), str):
                why = _filter_visibility(flt["field"], eid0, ents, roles, hidden_by_role,
                                         flt.get("op") in _PRESENCE_OPS)
                if why:
                    rep.error("BP-MOD-006", ptr("modules", "marketing", "segments", i, "filters", j),
                              f"segment filter on '{flt['field']}' is refused: {why}; the member count would reveal "
                              "a value the segment's roles may not see")
        filters = list(items(seg.get("filters")))
        if not list(items(seg.get("filters"))):
            continue
        concept = seg.get("audience")
        eid = sid(bound.get(concept))
        if not crm:
            why = "modules.crm is not on"
        elif not eid:
            why = f"CRM concept '{concept}' is not bound"
        elif eid not in ents:
            why = f"CRM concept '{concept}' names entity '{eid}', which does not exist"
        else:
            why = ""
        if why:
            rep.error("BP-MOD-006", ptr("modules", "marketing", "segments", i, "audience"),
                      f"segment audience does not resolve ({why}), so its filters cannot be checked")
            continue
        for j, flt in filters:
            field = flt.get("field")
            path = ptr("modules", "marketing", "segments", i, "filters", j)
            presence = flt.get("op") in _PRESENCE_OPS
            if presence and isinstance(field, str) and "." in field:
                continue  # a presence path is judged by _filter_visibility above
            ftype, why = _resolve_field(field, ents[eid][1], ents) if isinstance(field, str) else (None, "no field")
            if ftype is None:
                rep.error("BP-MOD-006", path, f"segment filter field '{field}' does not resolve: {why}")
            elif presence:
                continue
            elif ftype in _IDENTIFIER_TYPES:
                rep.error("BP-MOD-006", path, f"segment filter on identifier field '{field}' may only be is_set or is_not_set")
            elif _identifier_literal(flt.get("value"), ftype):
                rep.error("BP-MOD-006", path, f"segment filter on '{field}' has a value that looks like a phone number "
                                              "or email address; personal data never sits in a Blueprint")
