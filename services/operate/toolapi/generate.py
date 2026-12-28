"""generate_tool_api: Blueprint -> typed tool definitions. Pure and deterministic; the input is never mutated."""
from __future__ import annotations

import copy
from functools import cached_property

from . import classify as C
from . import policy as P
from .made_of import mark_rings, ours, sources
from .result import Issue, ToolApiResult, build_set
from .gen_platform import PlatformTools
from .gen_transitions import TransitionTools
from .gen_util import _ID, _RANK, MAX_NAME, _loc, filter_schema
from .provenance import resolved_components, source_component
from .schema import FieldError, field_schema, object_schema


class _Gen(TransitionTools, PlatformTools):
    def __init__(self, bp: dict, registry: dict | None, manifests: list | None = None, metrics: dict | None = None,
                 compiled=None):
        self.compiled = compiled
        self.bp = bp
        self.metric_defs = metrics or {}
        self.manifests = manifests
        self.errors: list[Issue] = []
        self.tools: list[dict] = []
        self.registry = registry if registry is not None else {}

    def err(self, code: str, ptr: str, fact: str) -> None:
        self.errors.append(Issue(code, ptr, fact))

    # ---- setup --------------------------------------------------------------------------------------------------
    def setup(self) -> bool:
        bp = self.bp
        self.policy = C.Policy(self.registry, self.manifests)
        self.errors.extend(self.policy.errors)
        if self.policy.errors:
            return False
        if not isinstance(bp, dict) or not isinstance(bp.get("entities"), list) or not isinstance(bp.get("roles"), list):
            self.err("TAPI-INPUT-001", "/", "Blueprint must be an object with entities and roles lists")
            return False
        self.entities: dict[str, dict] = {}
        for i, e in enumerate(bp["entities"]):
            eid = e.get("id") if isinstance(e, dict) else None
            if not isinstance(eid, str) or not _ID.match(eid):
                self.err("TAPI-NAME-004", f"/entities/{i}/id", f"entity id {eid!r} is not a snake_case id")
            elif eid in self.entities:
                self.err("TAPI-NAME-001", f"/entities/{i}/id", f"duplicate entity id {eid!r}")
            elif eid in P.PLATFORM_DOMAINS:
                self.err("TAPI-NAME-002", f"/entities/{i}/id", f"entity id {eid!r} collides with a platform tool domain")
            elif C.identity_entity(eid) or self.policy.permission_entity(eid):
                self.err("TAPI-DOMAIN-001", f"/entities/{i}/id",
                         f"entity id {eid!r} is in the identity and permission domain; such changes are never generated tools")
            else:
                self.entities[eid] = e
        self.cls_of: dict[str, str] = {}
        for eid, e in self.entities.items():
            if e.get("kind") == "child":
                continue
            cls = self.policy.entity_class(eid)
            if cls is None:
                self.err("TAPI-CLASS-001", f"/entities/{eid}",
                         f"entity {eid!r} has no reviewed class (plain, stock or ledger); refused, never assumed plain")
            else:
                self.cls_of[eid] = cls
        self.roles: dict[str, dict] = {}
        for i, r in enumerate(bp["roles"]):
            rid = r.get("id") if isinstance(r, dict) else None
            if not isinstance(rid, str) or not _ID.match(rid) or rid in self.roles:
                self.err("TAPI-NAME-004", f"/roles/{i}/id", f"role id {rid!r} is missing, malformed or duplicated")
            else:
                self.roles[rid] = r
        self.chat_roles = {rid for rid, r in self.roles.items() if r.get("canUseChatActions", True) is not False}
        self.approvals: dict[str, dict] = {}
        for i, a in enumerate(bp.get("approvals") or []):
            aid = a.get("id")
            if aid in self.approvals:
                self.err("TAPI-NAME-001", f"/approvals/{i}/id", f"duplicate approval id {aid!r}")
                continue
            self.approvals[aid] = a
            ap = a.get("appliesTo") or {}
            if ap.get("entity") not in self.entities:
                self.err("TAPI-REF-001", f"/approvals/{i}/appliesTo/entity", f"unknown entity {ap.get('entity')!r}")
            for j, s in enumerate(a.get("steps") or []):
                if s.get("approverRole") not in self.roles:
                    self.err("TAPI-REF-001", f"/approvals/{i}/steps/{j}/approverRole", f"unknown role {s.get('approverRole')!r}")
        self.workflows: dict[str, dict] = {}  # entity id -> workflow
        for i, w in enumerate(bp.get("workflows") or []):
            eid = w.get("entity")
            if eid not in self.entities:
                self.err("TAPI-REF-001", f"/workflows/{i}/entity", f"unknown entity {eid!r}")
            elif eid in self.workflows:
                self.err("TAPI-NAME-001", f"/workflows/{i}/entity", f"entity {eid!r} has more than one workflow")
            elif sum(1 for s in w.get("states") or [] if isinstance(s, dict) and s.get("kind") == "initial") != 1:
                self.err("TAPI-TRANS-002", f"/workflows/{i}/states", "a workflow needs exactly one initial state")
            else:
                self.workflows[eid] = w
        meta = bp.get("meta") if isinstance(bp.get("meta"), dict) else {}
        self.revision = meta.get("revision")
        self.resolved, issues = resolved_components(self.compiled, meta.get("id"), self.revision)  # Q-105
        self.errors.extend(issues)
        self.perms: dict[tuple[str, str], set[str]] = {}  # (entity, action) -> role ids
        for rid, r in self.roles.items():
            for j, p in enumerate(r.get("permissions") or []):
                if p.get("entity") not in self.entities:
                    self.err("TAPI-REF-001", f"/roles/{rid}/permissions/{j}/entity", f"unknown entity {p.get('entity')!r}")
                    continue
                here = {x.get("id") for k in ("fields", "relations") for x in self.entities[p["entity"]].get(k) or []}
                for f in [*(p.get("hiddenFields") or []), *(p.get("readOnlyFields") or [])]:
                    if f not in here:  # a rule the tools could not carry would be lost without a word
                        self.err("TAPI-REF-001", f"/roles/{rid}/permissions/{j}", f"{p['entity']!r} has no field {f!r}")
                for a in p.get("actions") or []:
                    self.perms.setdefault((p["entity"], a), set()).add(rid)
        return not self.errors

    # ---- helpers ---------------------------------------------------------------------------------------------------
    def effects(self, eid: str, write: bool) -> dict:
        return self.policy.effects(eid, self.cls_of[eid], write)

    def roles_with(self, eid: str, action: str) -> list[str]:
        return sorted(self.perms.get((eid, action), set()) & self.chat_roles)

    def check_arg_name(self, name: str, ptr: str) -> bool:
        if C.forbidden_arg(name):
            self.err("TAPI-ARG-001", ptr, f"{name!r} would name a caller, role, tenant, user, owner, approver or scope; refused")
            return False
        if name in P.RESERVED_ARG_NAMES:
            self.err("TAPI-NAME-003", ptr, f"{name!r} is reserved by the generator")
            return False
        return True

    def schema_fields(self, entity: dict, eptr: str, nested: bool = False, has_wf: bool = False):
        """-> (input_props, input_required, output_props, sensitive {class: {id: schema}}, required sensitive ids).

        Sensitive fields (bank target, contact, access) never enter the generic inputs: they go to their own R4 tool
        (inside a child table they have no write path at all). Status-like fields are output only.
        """
        ip, ir, op, seen = {}, [], {}, set()
        sens: dict[str, dict] = {}
        sens_req: list[str] = []

        def route(fid, s, required, sc):
            if sc:
                op[fid]["x-sensitive"] = sc
                if not nested:
                    sens.setdefault(sc, {})[fid] = dict(s, **{"x-sensitive": sc})
                    if required:
                        sens_req.append(fid)
                return
            ip[fid] = s
            if required:
                ir.append(fid)

        for j, f in enumerate(entity.get("fields") or []):
            fid, ptr = f.get("id"), f"{eptr}/fields/{j}"
            if not isinstance(fid, str) or not _ID.match(fid) or fid in seen:
                self.err("TAPI-NAME-004", ptr + "/id", f"field id {fid!r} is malformed or duplicated")
                continue
            seen.add(fid)
            if not self.check_arg_name(fid, ptr + "/id"):
                continue
            try:
                s = field_schema(f, set(self.entities))
            except FieldError as exc:
                self.err(exc.code, ptr, f"{fid}: {exc.fact}")
                continue
            op[fid] = copy.deepcopy(s)
            if not f.get("computed") and not f.get("readOnly") and not C.status_like(fid, has_wf):
                route(fid, s, f.get("required") and "default" not in f,
                      C.sensitivity(fid, f.get("type"), f.get("target") if f.get("type") == "link" else None))
        for k, rel in enumerate(entity.get("relations") or []):
            rid, ptr, kind = rel.get("id"), f"{eptr}/relations/{k}", rel.get("kind", "reference")
            if not isinstance(rid, str) or not _ID.match(rid) or rid in seen:
                self.err("TAPI-NAME-004", ptr + "/id", f"relation id {rid!r} is malformed or collides with a field")
                continue
            seen.add(rid)
            if not self.check_arg_name(rid, ptr + "/id"):
                continue
            target = self.entities.get(rel.get("target"))
            if target is None:
                self.err("TAPI-REF-001", ptr + "/target", f"unknown entity {rel.get('target')!r}")
                continue
            many = rel.get("cardinality") == "many"
            if kind == "child_table":
                if nested:
                    self.err("TAPI-REF-002", ptr, "child tables nested inside a child table are not supported")
                    continue
                cip, cir, cop, _, _ = self.schema_fields(target, f"/entities/{rel['target']}", nested=True)
                item_in, item_out = object_schema(cip, cir), object_schema(cop, [])
                arr_in = {"type": "array", "items": item_in, "maxItems": 500}
                if rel.get("required"):
                    arr_in["minItems"] = 1
                ip[rid] = arr_in
                op[rid] = {"type": "array", "items": item_out, "x-rows-of": rel["target"]}  # read by authorize.py
                if rel.get("required"):
                    ir.append(rid)
            else:
                ref = {"type": "string", "pattern": P.ID_PATTERN, "x-entity-ref": rel["target"]}
                s = {"type": "array", "items": ref, "maxItems": 500} if many else ref
                op[rid] = {**copy.deepcopy(s), "x-made-of": []}
                route(rid, s, bool(rel.get("required")), C.sensitivity(rid, None, rel["target"]))
        tables = [k for k, s in op.items() if "x-rows-of" in s]
        for f in entity.get("fields") or []:
            if f.get("id") in op:
                op[f["id"]]["x-made-of"] = sources(f, entity, tables)
        return ip, ir, op, sens, sens_req

    def field_access(self, eid: str, roles: list[str], said_only: bool = False) -> dict:
        """The plan's field rules per role, for the record (`customer`) and for the rows of each table inside it
        (`lines.unit_price`, from the rules of the entity those rows are made of; rows hold no further rows).
        `said_only`: `visibleToRoles`, which says who sees a field, counts only where the role may read: it says nothing
        against a role that does not read the record nor what its rows are made of."""
        parts = [("", eid)] + [(f"{r.get('id')}.", r["target"]) for r in self.entities[eid].get("relations") or []
                               if r.get("kind") == "child_table" and r.get("target") in self.entities]
        hidden: dict[str, set] = {}
        ro: dict[str, set] = {}
        for rid in roles:
            for at, part in parts:
                for p in self.roles[rid].get("permissions") or []:
                    if p.get("entity") == part:
                        hidden.setdefault(rid, set()).update(at + f for f in p.get("hiddenFields") or [])
                        ro.setdefault(rid, set()).update(at + f for f in p.get("readOnlyFields") or [])
                for f in self.entities[part].get("fields") or []:
                    vis = f.get("visibleToRoles")
                    if vis and rid not in vis and not (said_only and rid not in self.perms.get((part, "read"), ())):
                        hidden.setdefault(rid, set()).add(f"{at}{f.get('id')}")
        return {"hidden_by_role": {k: sorted(v) for k, v in sorted(hidden.items()) if v},
                "read_only_by_role": {k: sorted(v) for k, v in sorted(ro.items()) if v}}

    def hides(self, eid: str, rid: str) -> dict:
        """{role: the fields of this record that the plan hides from it}, whether or not the chat may act for the role."""
        may_read = rid in self.perms.get((eid, "read"), ())
        return self.field_access(eid, [rid], said_only=not may_read)["hidden_by_role"]

    @cached_property
    def unread_by_role(self) -> dict:
        """{role: the records of which the plan hides something from it and that no tool reads}: rows, and records that no role
        reads for which the chat may act. They have no `get` to carry the rule, so every other `get` names them."""
        out: dict[str, list] = {}
        for eid in sorted(self.entities):
            if self.entities[eid].get("kind") == "child" or not self.roles_with(eid, "read"):
                for rid in (r for r in self.roles if self.hides(eid, r)):
                    out.setdefault(rid, []).append(eid)
        return dict(sorted(out.items()))

    def approval_for(self, eid: str, verbs: tuple, explicit: str | None, risk: str, eff: dict) -> dict:
        ids = set()
        if explicit:
            if explicit in self.approvals:
                ids.add(explicit)
            else:
                self.err("TAPI-REF-001", f"/entities/{eid}", f"approval rule {explicit!r} does not exist")
        for aid, a in self.approvals.items():
            ap = a["appliesTo"]
            if ap.get("entity") == eid and set(verbs) & set(P.APPROVAL_ACTION_VERBS.get(ap.get("action"), ())):
                ids.add(aid)
        rules = sorted(ids)
        approvers = sorted({s["approverRole"] for r in rules for s in self.approvals[r].get("steps") or []})
        return {
            "required": bool(rules), "rule": rules[0] if rules else None, "rules": rules,
            "conditional": any(self.approvals[r].get("conditions") for r in rules),
            "approver_roles": approvers,
            "self_approval": any(self.approvals[r].get("selfApproval") for r in rules),
            "agent_required": bool(rules) or any(eff.values()) or _RANK[risk] >= _RANK["R3"],
        }

    def agent_ok(self, name: str, kind_key: str, risk: str) -> bool:
        return (_RANK[risk] <= _RANK[P.MAX_AGENT_RISK] and kind_key not in P.AGENT_FORBIDDEN_KINDS
                and name not in P.AGENT_FORBIDDEN_TOOLS)

    def labels_for(self, verb: str, labels: dict) -> dict:
        out = {}
        for loc, v in P.VERB_LABELS[verb].items():
            if loc in labels:
                out[loc] = f"{v} {labels[loc]}"
        return out

    def add(self, name, kind, entity, roles, perm, risk, eff, approval, in_schema, out_schema, labels, desc,
            kind_key, extra=None, source_component=None, limits_key=None):
        if not roles:
            return  # contract 3.2: a tool exists only if at least one role may call it
        if len(name) > MAX_NAME:
            self.err("TAPI-NAME-004", f"/tools/{name}", f"tool name is longer than {MAX_NAME} characters")
            return
        limits = P.tool_limits(name, limits_key or kind)
        t = {
            "name": name, "version": 1, "kind": kind, "labels": labels, "description": desc, "entity": entity,
            "requires": {
                "permission": perm, "roles": roles, "scope": "from_caller",
                "scopes_by_role": {r: copy.deepcopy(self.roles[r].get("scope")) for r in roles},
            },
            "approval": approval, "idempotency": "none" if kind == "read" else "required",
            "input_schema": in_schema, "output_schema": out_schema, "limits": limits, "effects": eff,
            "risk_class": risk, "agent_creatable": self.agent_ok(name, kind_key, risk),
            "source": {"blueprint_revision": self.revision, "component": source_component},
        }
        t.update(extra or {})
        self.tools.append(t)

    # ---- entities --------------------------------------------------------------------------------------------------
    def entity_tools(self, eid: str) -> None:
        e = self.entities[eid]
        eptr = f"/entities/{eid}"
        if e.get("kind") == "child":
            self.schema_fields(e, eptr, nested=True)  # validate types even when no parent embeds it
            return
        has_wf = eid in self.workflows
        ip, ir, op, sens, sens_req = self.schema_fields(e, eptr, has_wf=has_wf)
        cls = self.cls_of[eid]
        for rel in e.get("relations") or []:  # a child table never carries a riskier entity under a cheaper parent
            tgt = rel.get("target")
            tc = self.cls_of.get(tgt) or P.ENTITY_CLASS_DEFAULTS.get(tgt)
            if rel.get("kind") == "child_table" and tc and P.CLASS_RANK[tc] > P.CLASS_RANK[cls]:
                self.err("TAPI-CLASS-003", f"{eptr}/relations/{rel.get('id')}",
                         f"child table {tgt!r} is {tc} class, above its {cls} parent {eid!r}; refused")
                return
        labels = _loc(e.get("labels"))
        en = labels.get("en", eid)
        cid = next((c.get("component") for c in e.get("components") or [] if c.get("mode") == "implements"), None)
        comp, ok = source_component(cid, self.resolved)
        if not ok:
            self.err("TAPI-COMPILED-002", f"{eptr}/components",
                     f"the compiled artifact does not resolve component {cid!r} that {eid!r} implements")
            return
        record = object_schema({**ours({"id": {"type": "string", "pattern": P.ID_PATTERN},
                                        "version": {"type": "integer", "minimum": 1},
                                        **({"state": {"type": "string"}} if has_wf else {})}), **op},
                               ["id", "version"])
        id_prop = {"type": "string", "pattern": P.ID_PATTERN}
        ver_prop = {"type": "integer", "minimum": 1}

        def fa(action):
            return self.field_access(eid, self.roles_with(eid, action))

        def every_rule():
            """For `get`, which decides what a person may not see: what every role of the plan hides, also one that may not
            read the record and one that the chat may not act for. A person who holds it beside a role that gives the tool
            keeps the rule."""
            hidden = {}
            for rid in sorted(self.roles):
                hidden.update(self.hides(eid, rid))
            unread = {"unread_by_role": copy.deepcopy(self.unread_by_role)} if self.unread_by_role else {}
            return {**fa("read"), "hidden_by_role": hidden, **unread}

        def mk(verb, in_s, out_s, perm_action, extra=None, kind="write", risk=None, egress=False):
            risk = risk or P.RISK[cls][verb]
            eff = self.effects(eid, kind != "read" and not egress)
            roles = self.roles_with(eid, perm_action)
            appr = self.approval_for(eid, (verb,), None, risk, eff)
            if egress:  # data leaves the platform: a human confirms it, never an agent alone (PI 4.3, A06)
                appr["agent_required"] = True
            labels_ = self.labels_for(verb, labels)
            self.add(f"{eid}.{verb}", kind, eid, roles, {"entity": eid, "action": perm_action}, risk, eff, appr,
                     in_s, out_s, labels_,
                     f"{P.VERB_LABELS[verb]['en']} {en}. Generated from the Blueprint; arguments are typed and checked by code.",
                     verb, {"entity_class": cls, "field_access": fa(perm_action), **(extra or {})}, comp,
                     "export" if egress else None)

        base_filterable = sorted(fid for fid, s in op.items() if s.get("type") not in ("array",) and not s.get("x-attachment"))

        def filterable(action):
            """Fields every role that may call the tool can see: a hidden field is never a filter, sort or group key."""
            hidden = {f for v in fa(action)["hidden_by_role"].values() for f in v}
            return [f for f in base_filterable if f not in hidden]

        mk("get", object_schema({"id": id_prop}, ["id"]), record, "read", {"field_access": every_rule()}, kind="read")
        lf = filterable("read")
        mk("list", object_schema({
            "filter": filter_schema(lf), "limit": {"type": "integer", "minimum": 1, "maximum": P.LIMITS["read"]["max_rows"]},
            "cursor": {"type": "string", "maxLength": 512},
            "order_by": object_schema({"field": {"type": "string", "enum": lf},
                                       "direction": {"type": "string", "enum": ["asc", "desc"]}}, ["field"])}, []),
           object_schema({"rows": {"type": "array", "items": record}, "next_cursor": {"type": ["string", "null"]}}, ["rows"]),
           "read", kind="read")
        mk("export", object_schema({"filter": filter_schema(filterable("export")),
                                    "format": {"type": "string", "enum": ["csv", "xlsx"]}}, ["format"]),
           object_schema(ours({"file_id": id_prop, "row_count": {"type": "integer", "minimum": 0}}), ["file_id", "row_count"]),
           "export", egress=True)
        # a required sensitive field must be set at create: that create is then a protected (R4) write as a whole
        req_sens = {f: s for c in sens.values() for f, s in c.items() if f in sens_req}
        mk("create", object_schema({**ip, **req_sens}, ir + sorted(req_sens)), record, "create",
           risk="R4" if req_sens else None)
        mk("update", object_schema({"id": id_prop, "expected_version": ver_prop, **ip}, ["id", "expected_version"]),
           record, "update")
        for sc, verb in P.SENSITIVE_VERBS.items():
            if sc in sens:
                mk(verb, object_schema({"id": id_prop, "expected_version": ver_prop, **sens[sc]},
                                       ["id", "expected_version"]), record, "update")
        mk("delete", object_schema({"id": id_prop, "expected_version": ver_prop}, ["id", "expected_version"]),
           object_schema(ours({"id": id_prop, "deleted": {"type": "boolean", "const": True}}), ["id", "deleted"]), "delete")
        if not has_wf:
            for verb in ("submit", "cancel"):
                mk(verb, object_schema({"id": id_prop, "expected_version": ver_prop,
                                        "reason": {"type": "string", "maxLength": 500}}, ["id", "expected_version"]),
                   record, verb)
        else:
            self.transition_tool(eid, record, labels, en, cls, comp)


def generate_tool_api(blueprint, registry=None, manifests=None, metrics=None, compiled=None) -> ToolApiResult:
    """Return the tool set for a validated Blueprint, or a refusal (`ok` False, `errors` set, no tools).

    `registry` is optional L0 configuration: {"source": "<where it came from>", "entity_classes": {entity_id:
    plain|stock|ledger}, "entity_effects": {entity_id: {ledger|tax|external_send: bool}}, "draft_discard_evidence":
    {entity_id: {"posts_nothing": true, "basis": "<reviewed reference>"}}}. It may only raise a class and add effects;
    an attempt to lower one is refused (TAPI-REGISTRY-002). Draft-discard evidence keeps a pure draft discard of that
    entity at R1 instead of the R3 floor (OPR-028); malformed evidence is TAPI-REGISTRY-001. Its source and hash are
    recorded in the set.
    `manifests` is an optional list of resolved component manifests whose entity artifacts may declare `riskClass`
    (ADR-0037); same raise-only rule (TAPI-MANIFEST-002), recorded as `manifests`. `metrics` is an optional metric
    registry ({id: definition with .roles}); when given it, not the Blueprint reports, defines `metric.query`.
    `compiled` is the compiled artifact of this Blueprint revision: `source.component` is the resolved `id@version`
    from its `components` list, and null without it (unverified, Q-105). The input is never mutated.
    """
    g = _Gen(blueprint, registry, manifests, metrics, compiled)
    if g.setup():
        for eid in sorted(g.entities):
            g.entity_tools(eid)
        g.platform_tools()
    names: dict[str, int] = {}
    for t in g.tools:
        names[t["name"]] = names.get(t["name"], 0) + 1
    for n, c in sorted(names.items()):
        if c > 1:
            g.err("TAPI-NAME-001", f"/tools/{n}", f"tool name {n!r} is produced {c} times")
    g.errors = list(dict.fromkeys(g.errors))
    res = ToolApiResult(errors=g.errors, blueprint_revision=g.revision if not g.errors else None)
    res.registry = getattr(g, "policy", None) and g.policy.meta
    res.manifests = getattr(g, "policy", None) and g.policy.manifest_meta
    if g.errors:
        return res
    tools = sorted(g.tools, key=lambda t: t["name"])
    mark_rings(tools)
    try:
        res.content_hash = build_set(tools, g.revision, res.registry, res.manifests)["contentHash"]
    except (ValueError, UnicodeError) as exc:  # NaN, Infinity or text that cannot be encoded: not canonical JSON
        return ToolApiResult(errors=[Issue("TAPI-INPUT-001", "/", f"input is not canonical JSON ({type(exc).__name__})")])
    res.tools = tools
    return res
