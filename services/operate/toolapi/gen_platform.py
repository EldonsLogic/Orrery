"""Platform tools: report.run, metric.query, approvals, propose_change (moved out of generate.py, Q-140 split)."""
from __future__ import annotations

from . import policy as P
from .gen_util import _ID
from .schema import object_schema


class PlatformTools:
    def registry_metric_tool(self, none) -> None:
        """`metric.query` from the platform metric registry (OPR-006, semantic-layer.md). Roles are the registry's
        roles intersected with the Blueprint's chat roles; the caller's own roles are applied again at run time."""
        roles = {m.id: sorted(set(m.roles) & self.chat_roles) for m in self.metric_defs.values()}
        roles = {k: v for k, v in sorted(roles.items()) if v}
        if not roles:
            return
        value = {"anyOf": [{"type": "string"}, {"type": "integer"}]}
        self.add("metric.query", "read", None, sorted({x for v in roles.values() for x in v}),
                 {"entity": None, "action": "metric.query"}, P.PLATFORM_RISK["metric.query"], dict(none), P.platform_approval("metric.query"),
                 object_schema({"metric": {"type": "string", "enum": sorted(roles)},
                                "period": {"type": "string", "pattern": "^[0-9]{4}-(0[1-9]|1[0-2])$"},
                                "as_of": {"type": "string", "format": "date"},
                                "currency": {"type": "string", "pattern": "^[A-Z]{3}$"}}, ["metric"]),
                 object_schema({"metric": {"type": "string"}, "label_key": {"type": "string"}, "unit": {"type": "string"},
                                "value": value, "currency": {"type": ["string", "null"]}, "params": {"type": "object"}},
                                ["metric", "value"]),
                 {"ar": "استعلام مقياس", "en": "Query a metric"}, "Query a governed metric by id. The value is computed by code.",
                 "metric.query", {"requires_by_value": {"argument": "metric", "roles": roles}})

    # ---- platform tools ------------------------------------------------------------------------------------------
    def platform_tools(self) -> None:
        bp = self.bp
        none = {k: False for k in P.EFFECT_KEYS}
        reports = bp.get("reports") or []
        rroles: dict[str, list[str]] = {}
        for i, r in enumerate(reports):
            rid = r.get("id")
            if rid in rroles:
                self.err("TAPI-NAME-001", f"/reports/{i}/id", f"duplicate report id {rid!r}")
                continue
            if r.get("entity") is not None and r.get("entity") not in self.entities:
                self.err("TAPI-REF-001", f"/reports/{i}/entity", f"unknown entity {r.get('entity')!r}")
            bad = [x for x in r.get("visibleToRoles") or [] if x not in self.roles]
            if bad:
                self.err("TAPI-REF-001", f"/reports/{i}/visibleToRoles", f"unknown role(s) {bad}")
                continue
            rroles[rid] = sorted(set(r.get("visibleToRoles") or []) & self.chat_roles)
        visible = {k: v for k, v in rroles.items() if v}
        if visible:
            fsch: dict[str, list] = {}
            places = any(x.get("kind") == "branch" for x in bp.get("locations") or [])
            for r in reports:
                if r.get("id") not in visible:
                    continue
                refs = [m.get("ref") for m in r.get("metrics") or []]
                if places and refs and "entity" not in r and all(
                        x in self.metric_defs and "branch_id" in self.metric_defs[x].dimensions for x in refs):
                    # Figures counted per branch (ADR-0168). The person's words, so no id or name of a branch stands here.
                    fsch["branch"] = [{"type": "string", "maxLength": 200}]
                    continue
                for f in r.get("filters") or []:
                    s = {"date_range": object_schema({"from": {"type": "string", "format": "date"},
                                                      "to": {"type": "string", "format": "date"}}, []),
                         "number_range": object_schema({"min": {"type": "string", "pattern": "^-?[0-9]{1,18}(\\.[0-9]{1,6})?$"},
                                                        "max": {"type": "string", "pattern": "^-?[0-9]{1,18}(\\.[0-9]{1,6})?$"}}, []),
                         }.get(f.get("type"), {"type": "string", "maxLength": 200 if f.get("type") == "text" else 64})
                    if not isinstance(f, dict) or not isinstance(f.get("field"), str) or not f["field"]:
                        self.err("TAPI-INPUT-003", f"/reports/{r.get('id')}/filters", "a report filter needs a field id")
                        continue
                    if not self.check_arg_name(f["field"], f"/reports/{r.get('id')}/filters"):
                        continue
                    lst = fsch.setdefault(f["field"], [])
                    if s not in lst:
                        lst.append(s)
            fprops = {k: (v[0] if len(v) == 1 else {"anyOf": sorted(v, key=lambda x: repr(sorted(x.items())))})
                      for k, v in sorted(fsch.items())}
            ids = sorted(visible)
            by_branch = ("`filters.branch` limits it to one branch: the person's own words for it, unchanged. Never leave a named "
                         "branch out; code finds it or asks back. " if "branch" in fprops else
                         "No report here can be limited to one branch: when the person names one, say so and give no figure for it. ")
            self.add("report.run", "read", None, sorted({x for v in visible.values() for x in v}),
                     {"entity": None, "action": "report.run"}, P.PLATFORM_RISK["report.run"], dict(none), P.platform_approval("report.run"),
                     object_schema({"report_id": {"type": "string", "enum": ids}, "filters": object_schema(fprops, []),
                                    "period": {"type": "string", "pattern": "^[0-9]{4}-(0[1-9]|1[0-2])$"},
                                    "as_of": {"type": "string", "format": "date"}}, ["report_id"]),
                     object_schema({"report_id": {"type": "string"}, "columns": {"type": "array", "items": {"type": "string"}},
                                    "rows": {"type": "array", "items": {"type": "object"}},
                                    "counting": object_schema({"ar": {"type": "string"}, "en": {"type": "string"}}, [])},
                                   ["report_id", "rows"]),
                     {"ar": "تشغيل تقرير", "en": "Run a report"},
                     "Run a saved report by id. `period` is one calendar month (YYYY-MM). `as_of` is a day (YYYY-MM-DD) for "
                     "balances; left out, the last day of that month, or today. If no month or day was named, ask which one. "
                     f"{by_branch}Code computes every figure and shows it to the person. Say which "
                     "time the figures cover and by which rule, as in `counting`.",
                     "report.run",
                     {"version": 2, "requires_by_value": {"argument": "report_id", "roles": {k: visible[k] for k in ids}}})
            metrics: dict[str, set] = {}
            group_fields: set[str] = set()
            for r in reports:
                if r.get("id") in visible:
                    for m in r.get("metrics") or []:
                        metrics.setdefault(m.get("ref"), set()).update(visible[r["id"]])
                        for g in m.get("groupBy") or []:
                            if isinstance(g, str) and _ID.match(g) and self.check_arg_name(g, f"/reports/{r['id']}/metrics"):
                                group_fields.add(g)
            group_by = ({"group_by": {"type": "array", "maxItems": 5, "uniqueItems": True,
                                      "items": {"type": "string", "enum": sorted(group_fields)}}} if group_fields else {})
            if metrics and not self.metric_defs:
                self.add("metric.query", "read", None, sorted({x for v in metrics.values() for x in v}),
                         {"entity": None, "action": "metric.query"}, P.PLATFORM_RISK["metric.query"], dict(none), P.platform_approval("metric.query"),
                         object_schema({"metric": {"type": "string", "enum": sorted(metrics)},
                                        **group_by,
                                        "period": object_schema({"from": {"type": "string", "format": "date"}, "to": {"type": "string", "format": "date"}}, [])},
                                       ["metric"]),
                         object_schema({"metric": {"type": "string"}, "rows": {"type": "array", "items": {"type": "object"}}}, ["metric", "rows"]),
                         {"ar": "استعلام مقياس", "en": "Query a metric"}, "Query a semantic-layer metric by id.", "metric.query",
                         {"requires_by_value": {"argument": "metric", "roles": {k: sorted(metrics[k]) for k in sorted(metrics)}}})
        self.registry_metric_tool(none)
        if self.approvals:
            approvers = {s["approverRole"] for a in self.approvals.values() for s in a.get("steps") or []}
            approvers |= {r for (e, a), rs in self.perms.items() if a == "approve" for r in rs}
            roles = sorted(approvers & self.chat_roles)
            self.add("approval.list_mine", "read", None, roles, {"entity": None, "action": "approval.list_mine"},
                     P.PLATFORM_RISK["approval.list_mine"],
                     dict(none), P.platform_approval("approval.list_mine"), object_schema({"limit": {"type": "integer", "minimum": 1, "maximum": 200}}, []),
                     object_schema({"rows": {"type": "array", "items": {"type": "object"}}}, ["rows"]),
                     {"ar": "موافقاتي", "en": "My approvals"}, "List approvals waiting for the caller.", "approval.list_mine")
            self.add("approval.decide", "write", None, roles, {"entity": None, "action": "approval.decide"},
                     P.PLATFORM_RISK["approval.decide"], dict(none),
                     P.platform_approval("approval.decide"),
                     object_schema({"approval_id": {"type": "string", "pattern": P.ID_PATTERN},
                                    "decision": {"type": "string", "enum": ["approve", "reject"]},
                                    "comment": {"type": "string", "maxLength": 500}}, ["approval_id", "decision"]),
                     object_schema({"approval_id": {"type": "string"}, "status": {"type": "string"}}, ["approval_id", "status"]),
                     {"ar": "قرار اعتماد", "en": "Decide an approval"},
                     "Human approvers only. Never reachable from an agent; the requester cannot approve their own request.",
                     "approval.decide")
        admins = sorted({rid for rid, r in self.roles.items() if r.get("isAdmin")} & self.chat_roles)
        self.add("blueprint.propose_change", "admin", None, admins, {"entity": None, "action": "blueprint.propose_change"},
                 P.PLATFORM_RISK["blueprint.propose_change"], dict(none), P.platform_approval("blueprint.propose_change"),
                 object_schema({"base_revision": {"type": "integer", "minimum": 1},
                                "operations": {"type": "array", "minItems": 1, "maxItems": 100, "items": object_schema({
                                    "op": {"type": "string", "enum": ["add", "replace", "remove"]},
                                    "pointer": {"type": "string", "pattern": "^/[A-Za-z0-9_/.~-]{0,200}$"},
                                    "value": {"type": ["string", "number", "boolean", "null"]}}, ["op", "pointer"])}},
                               ["base_revision", "operations"]),
                 object_schema({"proposal_id": {"type": "string"}, "diff_hash": {"type": "string"}}, ["proposal_id", "diff_hash"]),
                 {"ar": "اقتراح تعديل المخطط", "en": "Propose a Blueprint change"},
                 "Produces a diff for human review. Never applies a change.", "blueprint.propose_change")
