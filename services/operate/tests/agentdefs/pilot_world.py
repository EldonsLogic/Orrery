"""A made-up company around the pilot host: the generated Tool API, the real call service, a fake engine over the
synthetic sample, and stores a test can change while a run is under way. No network, no model, no engine."""
import copy
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from agentdefs import load_definition
from agentdefs.host import PilotHost
from agentdefs.inbox import DraftInbox
from agentdefs.usage import UsageStore
from runtime.schedule import Principal
from runtime.schedule_store import ScheduleStore
from toolapi import generate_tool_api
from toolapi.authorize import Allowed, Denied
from toolapi.calls import ToolCallService
from toolapi.dedup import DedupStore

BLUEPRINT = Path(__file__).resolve().parents[3] / "blueprint/fixtures/trading-distribution.blueprint.json"
TOOLS = generate_tool_api(json.loads(BLUEPRINT.read_text(encoding="utf-8"))).tools
NOW = datetime(2026, 12, 17, 9, 0, tzinfo=timezone.utc)
DAY = 86400
A, B = "t_qatar_pilot", "t_other"
WHO, WHO_B = Principal(A, "u_owner", ("accountant",)), Principal(B, "u_beta", ("accountant",))


def invoice(name, customer, due, value, state="submitted", **more):
    return {"id": name, "version": 1, "customer": customer, "due_date": due, "state": state,
            "outstanding_amount": {"currency": "QAR", "value": value}, "notes": "", **more}


def customer(cid, name, **more):
    return {"id": cid, "version": 1, "customer_name": name, "phone": "+974 5555 0100", "email": "x@example.com",
            "credit_limit": {"currency": "QAR", "value": "900.00"}, **more}


class Engine:
    """Answers the three reads from `books[tenant]`. `before(tenant, tool, args)` runs inside a call, ahead of it."""

    def __init__(self, books):
        self.books, self.asked, self.before = books, [], None

    def execute(self, tenant_id, user_id, tool, args):
        self.asked.append((tenant_id, user_id, tool["name"], copy.deepcopy(args)))
        if self.before:
            self.before(tenant_id, tool["name"], args)
        invoices, customers = self.books[tenant_id]
        if tool["name"] == "sales_invoice.list":                           # its place in the list is a plain count
            hit = sorted((r for r in invoices if all(self.fits(r, f) for f in args["filter"])),
                         key=lambda r: (r["due_date"], r["id"]))
            start = int(args.get("cursor", "at0")[2:])
            end = start + args["limit"]
            return {"rows": hit[start:end], "next_cursor": f"at{end}" if end < len(hit) else None}
        return next(r for r in (invoices if tool["name"] == "sales_invoice.get" else customers) if r["id"] == args["id"])

    @staticmethod
    def fits(row, f):
        if f["field"] == "outstanding_amount":
            return f["op"] == "gt" and float(row[f["field"]]["value"]) > float(f["value"])
        return {"lte": row[f["field"]] <= f["value"], "gte": row[f["field"]] >= f["value"]}[f["op"]]


class Rights:
    """The authorizer port. A test takes a right away by adding (tenant, tool) to `gone`."""

    def __init__(self):
        self.gone, self.seen = set(), []

    def authorize_call(self, req, tool):
        self.seen.append(req)
        if (req.tenant_id, tool["name"]) in self.gone:
            raise Denied("role")
        return Allowed(tool, tuple(req.role_ids), lambda result: result)

    def authorize_replay(self, req, tool, stored):
        raise Denied("role")


class Log(list):
    def write(self, rec):
        self.append(rec)


class Flags(dict):
    """The kill flags as `check_run` reads them; a flag nobody set is released."""

    def get(self, level, key):
        return dict.get(self, (level, key), False)


class Grants(dict):
    def current(self, tenant_id, agent_id):
        return copy.deepcopy(dict.get(self, (tenant_id, agent_id)))


class World:
    def __init__(self, tmp_path, books, **ports):
        self.t, self.events, self.audit = NOW.timestamp(), [], Log()
        self.engine, self.rights, self.flags, self.grants = Engine(books), Rights(), Flags(), Grants()
        self.roles = {(A, "u_owner"): ("accountant",), (B, "u_beta"): ("accountant",)}
        self.practice, self.zones = {A: True, B: True}, {A: "Asia/Qatar", B: "Asia/Riyadh"}
        self.inbox, self.usage = DraftInbox(), UsageStore(str(tmp_path / "usage.db"))
        self.dedup, self._service = str(tmp_path / "dedup.db"), None
        self.ports = dict(
            enabled=True, is_practice=self.practice.get, roles_of=lambda t, u: self.roles[(t, u)],
            tool_defs=lambda t: TOOLS, service_of=self.service, grants=self.grants, flags=self.flags, usage=self.usage,
            inbox=self.inbox, time_zone_of=self.zones.get, clock=lambda: self.t, emit=self.events.append,
            market_for=lambda t: "SA", person_class=lambda t, u: "C3", admins_of=lambda t: ("u_admin",)) | ports
        self.host = self.another_host()

    def another_host(self, **ports):
        return PilotHost(**{"store": ScheduleStore.in_memory()} | self.ports | ports)

    def service(self, tenant):
        if self._service is None:
            self._service = ToolCallService(TOOLS, store=DedupStore(self.dedup), engine=self.engine,
                                            authorizer=self.rights, audit=self.audit, clock=lambda: self.t)
        return self._service

    def allow(self, sch, **changes):
        """What a person with that right will do through the approval flow (OPR-007): permission for this one agent."""
        defn = load_definition()
        agent = f"ag_{sch.id}"
        self.grants[(sch.tenant_id, agent)] = {
            "grant_id": f"gr_{sch.id}", "version": 1, "agent_id": agent, "definition": "receivables_reminder.v1",
            "tenant_id": sch.tenant_id, "owner_id": sch.owner_id, "tools": list(defn["tools"]),
            "caps": copy.deepcopy(defn["caps"]), "expires_at": NOW + timedelta(days=30), "state": "active"} | changes
        return self.grants[(sch.tenant_id, agent)]

    def pilot(self, who=WHO, **changes):
        sch = self.host.set_up(who, "accountant")
        self.allow(sch, **changes)
        return sch

    def later(self, days=1):
        self.t += days * DAY

    def tools_asked(self, tenant=A):
        return [a[2] for a in self.engine.asked if a[0] == tenant]


BOOKS_B = ([invoice("B-1", "c_b", "2026-11-01", "77.00")], [customer("c_b", "Other Company Client")])
