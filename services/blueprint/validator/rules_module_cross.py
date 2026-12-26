"""Module cross-rules (BPL-060, ADR-0079, contracts/blueprint-modules.md): BP-MOD-011 to BP-MOD-022.

Everything the Blueprint alone can show is checked always. What needs component manifests (the capabilities a
component provides) is checked when a registry is supplied; without one it gives a "not checked" warning, as
BP-MOD-003 does.
"""
from __future__ import annotations

from tokens.brand_tools import load as load_brand_tools

from .colour import HEX_RE
from .report import Report, ValidationContext, as_dict, as_list, items, ptr, sid
from .rules_components import resolve_components
from .schema_step import load_schema

MODULE_KEYS = ("crm", "projects", "manufacturing", "marketing")
# The "Metrics:" lines of contracts/blueprint-modules.md; a test keeps them in step.
MODULE_METRICS = {
    "crm": {"pipeline_value", "weighted_pipeline_value", "win_rate", "stage_conversion", "leads_by_source",
            "lost_by_reason", "activities_due"},
    "projects": {"tasks_by_status", "overdue_tasks", "hours_logged", "billable_hours", "project_progress"},
    "manufacturing": {"work_orders_by_status", "planned_vs_produced", "job_card_hours", "material_shortages",
                      "open_subcontracting"},
    "marketing": {"campaign_reach", "opt_in_rate", "unsubscribes", "delivery_rate", "leads_from_campaign",
                  "email_clicks", "email_opens", "ab_test_results"},
}
PURCHASE_ORDER_CAPABILITY = "purchasing.purchase_order.entities"
# A manufacturing module from these sources is not model-drafted; anything else needs a human edit (Q-421).
_HUMAN_SOURCES = {"template", "manual"}
_CAMPAIGN_CONCEPTS = ("campaign", "messaging_campaign", "email_campaign")
_READ_VERBS = {"get", "list", "export"}
_RECEIPT_VERBS = {"get", "list", "create", "update", "export"}
_MIN_TEXT_CONTRAST = 4.5  # WCAG AA


def rule_module_cross(bp: dict, ctx: ValidationContext | None, rep: Report) -> None:
    modules = as_dict(bp.get("modules"))
    _metrics(bp, modules, rep)
    if not modules:
        return
    ents = {e["id"]: (i, e) for i, e in items(bp.get("entities")) if sid(e.get("id"))}
    roles = {r["id"]: r for _, r in items(bp.get("roles")) if sid(r.get("id"))}
    reg = _Registry(bp, ctx)
    schema = load_schema(ctx, bp)
    shared = as_dict(schema.get("x-module-shared-concepts"))
    for key in MODULE_KEYS:
        if key not in modules:
            continue
        module = as_dict(modules[key])
        _component(key, module, reg, rep)
        _concepts(key, module, modules, ents, shared, reg, rep)
        required = as_list(as_dict(as_dict(as_dict(as_dict(schema.get("$defs")).get(f"{key}Module")).get("properties"))
                                   .get("entities")).get("required"))
        _module_roles(key, module, required, ents, roles, rep)
    _crm(as_dict(modules.get("crm")), rep)
    _projects(as_dict(modules.get("projects")), roles, rep)
    if "manufacturing" in modules:
        _manufacturing(bp, as_dict(modules["manufacturing"]), ents, roles, reg, rep)
    if "marketing" in modules:
        _marketing(bp, as_dict(modules["marketing"]), modules, roles, rep)
        _catalogue(modules, ents, shared, reg, rep)
        _fixed_block_contrast(as_dict(modules["marketing"]), rep)


class _Registry:
    """The listed components and, when a registry is supplied, the capabilities their selected manifests provide."""

    def __init__(self, bp: dict, ctx: ValidationContext | None):
        self.listed = {c["id"] for _, c in items(bp.get("components")) if sid(c.get("id"))}
        self.known = bool(ctx and ctx.registry is not None)
        self.caps = {cid: {p.get("capability") for _, p in items(m.get("provides")) if sid(p.get("capability"))}
                     for cid, m in resolve_components(bp, ctx).items()}

    def provides(self, cid: str, capabilities) -> bool:
        return bool(self.caps.get(cid, set()) & set(capabilities))


def _bound(module: dict) -> dict[str, str]:
    return {c: e for c, e in as_dict(module.get("entities")).items() if sid(e)}


def _implements(ent: dict) -> list[str]:
    return [c["component"] for _, c in items(ent.get("components"))
            if c.get("mode") == "implements" and sid(c.get("component"))]


def _can(role: dict, eid: str, action: str) -> bool:
    return any(p.get("entity") == eid and action in as_list(p.get("actions")) for _, p in items(role.get("permissions")))


def _duplicates(seq: object, path: tuple, code: str, what: str, rep: Report) -> None:
    seen: set = set()
    for i, it in items(seq):
        v = sid(it.get("id"))
        if v is not None and v in seen:
            rep.error(code, ptr(*path, i, "id"), f"duplicate {what} id '{v}'")
        seen.add(v)


def _component(key: str, module: dict, reg: _Registry, rep: Report) -> None:
    """BP-MOD-011: the module component is listed in components and provides <module>.module."""
    comp = sid(module.get("component"))
    path = ptr("modules", key, "component")
    if comp not in reg.listed:
        rep.error("BP-MOD-011", path, f"the {key} component '{comp}' is not listed in components")
    elif not reg.known:
        rep.warn("BP-MOD-011", path, f"capability '{key}.module' not checked: no registry")
    elif not reg.provides(comp, [f"{key}.module"]):
        rep.error("BP-MOD-011", path, f"component '{comp}' does not provide '{key}.module' in a listed version")


def _concepts(key: str, module: dict, modules: dict, ents: dict, shared: dict, reg: _Registry, rep: Report) -> None:
    """BP-MOD-012: every concept entity resolves, no two concepts share one, and each has exactly one implementer:
    the module component, or for a shared concept the component that owns it elsewhere, never both."""
    comp = sid(module.get("component"))
    seen: dict[str, str] = {}
    for concept, eid in as_dict(module.get("entities")).items():
        path = ptr("modules", key, "entities", concept)
        if not sid(eid) or eid not in ents:
            rep.error("BP-MOD-012", path, f"{key}.{concept} names an entity that does not exist: '{eid}'")
            continue
        if eid in seen:
            rep.error("BP-MOD-012", path, f"{key}.{concept} and {key}.{seen[eid]} name the same entity '{eid}'")
        seen.setdefault(eid, concept)
        problem = _implementer_problem(key, concept, comp, ents[eid][1], modules, shared, reg)
        if problem:
            rep.error("BP-MOD-012", path, f"{key}.{concept} entity '{eid}' {problem}")
        elif not reg.known:
            rep.warn("BP-MOD-012", path, f"capability of the {key}.{concept} implementer not checked: no registry")


def _implementer_problem(key: str, concept: str, comp: str | None, ent: dict, modules: dict, shared: dict,
                         reg: _Registry) -> str:
    impls = _implements(ent)
    if len(impls) != 1:
        return f"needs exactly one implementing component, found {len(impls)}"
    owner = impls[0]
    caps = [c for c in as_list(shared.get(f"{key}.{concept}")) if sid(c)]
    # A capability of a module that is off cannot own the concept: removing marketing means crm.campaign is
    # implemented by the CRM component in the same change.
    caps = [c for c in caps if c.split(".")[0] not in MODULE_KEYS or c.split(".")[0] in modules]
    if owner == comp:
        if reg.known and not reg.provides(owner, [f"{key}.{concept}"]):
            return f"is implemented by '{owner}', which does not provide '{key}.{concept}'"
        other = next((c for c in sorted(reg.listed - {owner}) if reg.provides(c, caps)), None)
        if other:
            return f"must be implemented by the listed owner of the shared concept, '{other}', not by '{owner}'"
        return ""
    if not caps:
        return f"must be implemented by the {key} component, not '{owner}'"
    # Another module's component can own a shared concept only through a capability of that module.
    for k in MODULE_KEYS:
        if as_dict(modules.get(k)).get("component") == owner and not any(c.startswith(f"{k}.") for c in caps):
            return f"is implemented by the {k} component, which does not own {key}.{concept}"
    if reg.known and not reg.provides(owner, caps):
        return f"is implemented by '{owner}', which does not provide {' or '.join(caps)}"
    return ""


def _module_roles(key: str, module: dict, required: list, ents: dict, roles: dict, rep: Report) -> None:
    """BP-MOD-013: every module role resolves and holds read on each required concept entity."""
    bound = _bound(module)
    for group, ids in as_dict(module.get("roles")).items():
        for i, rid in enumerate(as_list(ids)):
            path = ptr("modules", key, "roles", group, i)
            if not sid(rid) or rid not in roles:
                rep.error("BP-MOD-013", path, f"role '{rid}' does not exist")
                continue
            for concept in required:
                eid = bound.get(concept)
                if eid in ents and not _can(roles[rid], eid, "read"):
                    rep.error("BP-MOD-013", path, f"role '{rid}' has no read on {key}.{concept} entity '{eid}'")


def _metrics(bp: dict, modules: dict, rep: Report) -> None:
    """BP-MOD-014: a metric id with a module prefix needs that module on and must be in its vocabulary."""
    for i, report in items(bp.get("reports")):
        for j, metric in items(report.get("metrics")):
            ref = sid(metric.get("ref")) or ""
            key, _, name = ref.partition(".")
            if key not in MODULE_METRICS:
                continue
            path = ptr("reports", i, "metrics", j, "ref")
            if key not in modules:
                rep.error("BP-MOD-014", path, f"metric '{ref}' needs the {key} module")
            elif name not in MODULE_METRICS[key]:
                rep.error("BP-MOD-014", path, f"'{ref}' is not a metric of the {key} module")


def _crm(crm: dict, rep: Report) -> None:
    """BP-MOD-015: unique stage, lead source and lost reason ids; open-stage probabilities strictly increase."""
    stages = as_dict(crm.get("pipeline")).get("stages")
    base = ("modules", "crm")
    _duplicates(stages, base + ("pipeline", "stages"), "BP-MOD-015", "pipeline stage", rep)
    _duplicates(crm.get("leadSources"), base + ("leadSources",), "BP-MOD-015", "lead source", rep)
    _duplicates(crm.get("lostReasons"), base + ("lostReasons",), "BP-MOD-015", "lost reason", rep)
    last = None
    for i, stage in items(stages):
        if stage.get("kind") != "open":
            continue
        p = stage.get("probabilityPercent")
        if not isinstance(p, (int, float)) or (last is not None and p <= last):
            rep.error("BP-MOD-015", ptr(*base, "pipeline", "stages", i, "probabilityPercent"),
                      "open stage probabilities must increase from one stage to the next")
        if isinstance(p, (int, float)):
            last = p


def _projects(projects: dict, roles: dict, rep: Report) -> None:
    """BP-MOD-016: unique task status and view ids; each status sits in exactly one column of a board; view roles
    resolve and hold read on the view's concept entity."""
    base = ("modules", "projects")
    _duplicates(projects.get("taskStatuses"), base + ("taskStatuses",), "BP-MOD-016", "task status", rep)
    _duplicates(projects.get("views"), base + ("views",), "BP-MOD-016", "view", rep)
    statuses = [s["id"] for _, s in items(projects.get("taskStatuses")) if sid(s.get("id"))]
    bound = _bound(projects)
    for v, view in items(projects.get("views")):
        if view.get("kind") == "board":
            path = ptr(*base, "views", v, "board", "columns")
            placed = [s for _, col in items(as_dict(view.get("board")).get("columns"))
                      for s in as_list(col.get("statuses")) if sid(s)]
            for s in sorted(set(placed) - set(statuses)):
                rep.error("BP-MOD-016", path, f"task status '{s}' does not exist")
            for s in dict.fromkeys(statuses):
                if placed.count(s) != 1:
                    rep.error("BP-MOD-016", path, f"task status '{s}' must sit in exactly one column, found {placed.count(s)}")
        eid = bound.get(sid(view.get("concept")))
        if eid is None:
            rep.error("BP-MOD-016", ptr(*base, "views", v, "concept"),
                      f"view concept '{view.get('concept')}' is not bound to an entity")
        for k, rid in enumerate(as_list(view.get("visibleToRoles"))):
            path = ptr(*base, "views", v, "visibleToRoles", k)
            if not sid(rid) or rid not in roles:
                rep.error("BP-MOD-016", path, f"role '{rid}' does not exist")
            elif eid is not None and not _can(roles[rid], eid, "read"):
                rep.error("BP-MOD-016", path, f"role '{rid}' has no read on entity '{eid}'")


def _assistant_tools(bp: dict, eids: set):
    """(path, entity id, verb) for every assistant tool on one of these entities."""
    for i, assistant in items(bp.get("assistants")):
        for j, tool in items(assistant.get("tools")):
            domain, _, verb = (sid(tool.get("tool")) or "").partition(".")
            if domain in eids:
                yield ptr("assistants", i, "tools", j, "tool"), domain, verb


def _manufacturing(bp: dict, mfg: dict, ents: dict, roles: dict, reg: _Registry, rep: Report) -> None:
    """BP-MOD-017 (structure and the subcontracting receipt's human floor) and BP-MOD-018 (no model-drafted module)."""
    prov = as_dict(mfg.get("provenance"))
    if prov.get("humanEdited") is not True and prov.get("source") not in _HUMAN_SOURCES:
        rep.error("BP-MOD-018", ptr("modules", "manufacturing", "provenance"),
                  "a model-drafted manufacturing module cannot be built until a person has reviewed and edited it")
    comp = sid(mfg.get("component"))
    bound = _bound(mfg)
    for eid, (i, ent) in ents.items():
        if comp and comp in _implements(ent) and eid not in bound.values():
            rep.error("BP-MOD-017", ptr("entities", i, "components"),
                      f"entity '{eid}' implements the manufacturing component but is not one of its concepts")
    enabled = as_dict(mfg.get("subcontracting")).get("enabled") is True
    sub = ptr("modules", "manufacturing", "subcontracting")
    if enabled:
        if not reg.known:
            rep.warn("BP-MOD-017", sub, "purchase order component not checked: no registry")
        elif not any(reg.provides(c, [PURCHASE_ORDER_CAPABILITY]) for c in reg.listed):
            rep.error("BP-MOD-017", sub, "subcontracting needs a listed component that provides purchase orders")
    receipt = bound.get("subcontracting_receipt")
    if enabled and not (receipt and any(_can(r, receipt, "submit") for r in roles.values())):
        rep.error("BP-MOD-017", sub, "subcontracting needs at least one role that may submit the subcontracting receipt")
    if not receipt:
        return
    for path, _, verb in _assistant_tools(bp, {receipt}):
        if verb not in _RECEIPT_VERBS:
            rep.error("BP-MOD-017", path, "only a person with a role may submit, cancel or move a subcontracting receipt")
    for w, flow in items(bp.get("workflows")):
        if flow.get("entity") != receipt:
            continue
        for t, move in items(flow.get("transitions")):
            allowed = as_list(move.get("allowedRoles"))
            if not allowed or not all(sid(r) in roles for r in allowed):
                rep.error("BP-MOD-017", ptr("workflows", w, "transitions", t),
                          "every move on the subcontracting receipt must name roles of this Blueprint")


def _marketing(bp: dict, mkt: dict, modules: dict, roles: dict, rep: Report) -> None:
    """BP-MOD-019 (CRM on, one campaign entity, segment ids and roles) and BP-MOD-020 (campaign records are not
    written or sent by an assistant)."""
    base = ("modules", "marketing")
    bound = _bound(mkt)
    if "crm" not in modules:
        rep.error("BP-MOD-019", ptr(*base), "the marketing module needs the crm module")
    crm_campaign = _bound(as_dict(modules.get("crm"))).get("campaign")
    if crm_campaign and bound.get("campaign") and crm_campaign != bound["campaign"]:
        rep.error("BP-MOD-019", ptr(*base, "entities", "campaign"),
                  f"campaign must be the same entity as the CRM campaign '{crm_campaign}'")
    _duplicates(mkt.get("segments"), base + ("segments",), "BP-MOD-019", "segment", rep)
    for i, seg in items(mkt.get("segments")):
        for k, rid in enumerate(as_list(seg.get("visibleToRoles"))):
            if not sid(rid) or rid not in roles:
                rep.error("BP-MOD-019", ptr(*base, "segments", i, "visibleToRoles", k), f"role '{rid}' does not exist")
    records = {bound[c] for c in _CAMPAIGN_CONCEPTS if c in bound}
    for path, eid, verb in _assistant_tools(bp, records):
        if verb not in _READ_VERBS:
            rep.error("BP-MOD-020", path, f"an assistant may only read '{eid}' records; campaigns are written and sent by people")


def _catalogue(modules: dict, ents: dict, shared: dict, reg: _Registry, rep: Report) -> None:
    """BP-MOD-021: the entity bound to `item` really implements the item concept and nothing else, so a product
    block shows a catalogue record."""
    for key in MODULE_KEYS:
        module = as_dict(modules.get(key))
        eid = _bound(module).get("item")
        if eid not in ents:
            continue
        path = ptr("modules", key, "entities", "item")
        others = sorted(f"{k}.{c}" for k in MODULE_KEYS for c, e in _bound(as_dict(modules.get(k))).items()
                        if e == eid and c != "item")
        if others:
            rep.error("BP-MOD-021", path, f"catalogue entity '{eid}' is also bound as {', '.join(others)}")
        problem = _implementer_problem(key, "item", sid(module.get("component")), ents[eid][1], modules, shared, reg)
        if problem:
            rep.error("BP-MOD-021", path, f"catalogue entity '{eid}' {problem}")


def _platform_themes() -> dict:
    """Text, surface and background of both themes. A Blueprint cannot override these three."""
    themelib, _ = load_brand_tools()
    return {mode: themelib.v1_base(mode) for mode in ("light", "dark")}


def fixed_block_contrast_failures(themes: dict) -> list[str]:
    """WCAG AA check for the unsubscribe and footer blocks (tone `text`) on both surfaces of both themes. Returns
    what fails; a missing or malformed colour fails. The email renderer must refuse to send when this is not empty."""
    themelib, _ = load_brand_tools()
    out = []
    for mode in ("light", "dark"):
        colours = as_dict(as_dict(themes).get(mode))
        for surface in ("surface", "background"):
            fg, bg = colours.get("text"), colours.get(surface)
            if not (isinstance(fg, str) and isinstance(bg, str) and HEX_RE.fullmatch(fg) and HEX_RE.fullmatch(bg)):
                out.append(f"{mode} text on {surface}: colour missing or invalid")
            elif themelib.ratio(fg, bg) < _MIN_TEXT_CONTRAST:
                out.append(f"{mode} text on {surface} is below {_MIN_TEXT_CONTRAST}:1")
    return out


def _fixed_block_contrast(mkt: dict, rep: Report) -> None:
    """BP-MOD-022: with email templates, the unsubscribe and footer text must be readable."""
    if not as_list(mkt.get("emailTemplates")):
        return
    path = ptr("modules", "marketing", "emailTemplates")
    try:
        failures = fixed_block_contrast_failures(_platform_themes())
    except Exception as exc:  # brand tools unavailable: fail closed
        failures = [f"colours could not be checked ({type(exc).__name__})"]
    for why in failures:
        rep.error("BP-MOD-022", path, f"unsubscribe and footer text may be unreadable: {why}")
