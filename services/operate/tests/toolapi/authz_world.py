"""One made-up company around the real authorizer, call service, identity service and flag evaluator (OPR-004).

`Data` is both the record reader and the engine. As an engine it does whatever it is asked and leaks on purpose: only
the code under test protects anything."""
import copy
import itertools
import sys
from pathlib import Path

OPERATE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(OPERATE))
sys.path.insert(0, str(OPERATE.parent / "control-plane"))

from featureflags import AuditSealer, FlagDef, FlagEvaluator, InMemoryAnchor, InMemoryFlagStore, Registry  # noqa: E402
from identity import (AuditLog, Channel, IdentityService, InMemoryRepository, Membership, Person, Realm,  # noqa: E402
                      RealmConfig, RoleInfo, TenantState, TestOnlyHmacSha256Signer)

from toolapi.authorize import AppliedPlan, RecordFacts, ToolAuthorizer  # noqa: E402
from toolapi.calls import CallRequest, ToolCallService  # noqa: E402
from toolapi.controlplane import FLAG, ControlPlaneAccess  # noqa: E402
from toolapi.dedup import DedupStore  # noqa: E402
from toolapi.generate import generate_tool_api  # noqa: E402

T0 = 1_900_000_000
ON = FlagDef(FLAG, "rollout", default=True)  # the real one is agent_authority and starts off (test_the_flag_starts_off)


class Clock:
    def __init__(self):
        self.t = T0

    def __call__(self):
        return self.t


class Resolver:
    """The role assignments. A test changes them while a call runs."""

    def __init__(self):
        self.roles = {}

    def roles_for(self, tenant_id, person_id):
        held = self.roles.get((tenant_id, person_id), ())
        if isinstance(held, Exception):
            raise held
        return tuple(RoleInfo(r) for r in held)

    def permissions_for(self, tenant_id, person_id):
        return frozenset()


class Data:
    def __init__(self):
        self.records, self.calls, self.during, self.result, self.down = {}, [], None, None, False
        self.tools, self.reads = [], 0

    def put(self, entity, rid, tenant="t-a", owner="", assignees=(), places=(), **fields):
        self.records[(tenant, entity, rid)] = (RecordFacts(tenant, entity, rid, owner, tuple(assignees), tuple(places)), fields)

    def facts(self, tenant_id, entity, ids):
        self.reads += 1
        if self.down:
            raise OSError("record store down")
        return {i: self.records[(tenant_id, entity, i)][0] for i in ids if (tenant_id, entity, i) in self.records}

    def execute(self, tenant_id, user_id, tool, arguments):
        self.calls.append((tenant_id, user_id, tool["name"], arguments))
        self.tools.append(tool)
        if self.during:
            self.during()
        if self.result is not None:
            return copy.deepcopy(self.result)
        entity, verb = tool["entity"], tool["name"].rpartition(".")[2]
        if entity is None:
            return {"rows": []}
        if verb == "list":
            return {"rows": [self.row(k[2], v) for k, v in sorted(self.records.items()) if k[:2] == (tenant_id, entity)]}
        if verb == "export":
            return {"file_id": "F-1", "row_count": 1}
        if "id" in arguments:
            return self.row(arguments["id"], self.records.get((tenant_id, entity, arguments["id"]), (None, {})))
        rid = f"NEW-{len(self.calls)}"
        self.put(entity, rid, tenant_id, owner=user_id)
        return self.row(rid, (None, arguments))

    @staticmethod
    def row(rid, rec):
        return {"id": rid, "version": 1, "engine_secret": "x", **rec[1]}


class Audit:
    def __init__(self):
        self.records = []

    def write(self, rec):
        self.records.append(rec)


class World:
    def __init__(self, bp, folder, registry=None, flag=ON, **agent):
        self.bp = bp
        made = generate_tool_api(bp, registry)
        assert made.ok, made.errors
        self.tools = made.tools
        self.clock, self.resolver, self.data, self.audit = Clock(), Resolver(), Data(), Audit()
        repo = self.repo = InMemoryRepository()
        self.identity = IdentityService(
            repo=repo, roles=self.resolver, audit=AuditLog(), clock=self.clock,
            customer=RealmConfig(Realm.CUSTOMER, "https://id.example.test", "platform-app", TestOnlyHmacSha256Signer(b"c" * 32, "c1")),
            staff=RealmConfig(Realm.STAFF, "https://staff-id.example.test", "platform-staff", TestOnlyHmacSha256Signer(b"s" * 32, "s1")))
        for t in ("t-a", "t-b"):
            repo.put_tenant(TenantState(t))
        self.flags = FlagEvaluator(Registry([flag] if flag else []),
                                   InMemoryFlagStore(AuditSealer({"k1": b"k" * 32}, "k1"), InMemoryAnchor()), self.clock)
        self.plans = {"t-a": AppliedPlan("t-a", copy.deepcopy(self.tools), *(copy.deepcopy(bp.get(k, [])) for k in ("locations", "entities", "workflows")))}
        self.access = ControlPlaneAccess(self.identity, self.flags, **agent)
        self.authorizer = ToolAuthorizer(access=self.access, plans=self.plans.__getitem__, records=self.data)
        self.store = DedupStore(str(folder / "calls.sqlite"), clock=self.clock)
        self.service = self.make_service(self.tools)
        self._claims, self._keys = {}, itertools.count(1)

    def make_service(self, tools):
        return ToolCallService(tools, store=self.store, engine=self.data, authorizer=self.authorizer, audit=self.audit, clock=self.clock)

    def member(self, pid, *roles, tenant="t-a"):
        if (pid, tenant) not in self._claims:
            self.repo.put_person(Person(pid, pid, frozenset({Channel("email", f"{pid}@example.test")})))
            self.repo.put_membership(Membership(pid, tenant))
            token = self.identity.issue_customer_token(pid, tenant, mfa_satisfied=True, auth_time=self.clock())
            self._claims[(pid, tenant)] = self.identity.verify_customer_token(token.access_token, tenant)
        self.resolver.roles[(tenant, pid)] = roles
        return self._claims[(pid, tenant)]

    def key(self):
        return f"01JQK{next(self._keys):021d}"

    def req(self, pid, tool, args, tenant="t-a", **kw):
        """A clean human request; `role_ids` stays what the request claims, which nothing may trust."""
        write = next((t["idempotency"] == "required" for t in self.tools if t["name"] == tool), True)
        return CallRequest(**{**dict(tool=tool, arguments=args, idempotency_key=self.key() if write else None, tenant_id=tenant,
                                     user_id=pid, role_ids=(), session_id="s1", agent_class=False, tainted=False,
                                     claims=self._claims[(pid, tenant)]), **kw})

    def call(self, *a, **kw):
        return self.service.call(self.req(*a, **kw))

    def tool(self, name):
        return next(t for t in self.tools if t["name"] == name)


def code(resp):
    return resp["error"]["code"] if resp["status"] == "error" else resp["status"]


def value_for(schema, places, links):
    """The smallest valid value for one argument. `places`: location ids to choose from; `links(entity)`: a record id."""
    if "x-entity-ref" in schema:
        return links(schema["x-entity-ref"])
    if schema.get("enum"):
        return next((p for p in places if p in schema["enum"]), schema["enum"][0])
    kind = schema.get("type")
    if kind == "object":
        return {k: value_for(schema["properties"][k], places, links) for k in schema.get("required", [])}
    if kind == "array":
        return [value_for(schema["items"], places, links)] * schema.get("minItems", 0)
    if kind == "integer":
        return schema.get("minimum", 1)
    if kind == "boolean":
        return True
    if schema.get("format"):
        return {"date": "2030-01-15", "date-time": "2030-01-15T08:00:00Z", "email": "a@example.test"}[schema["format"]]
    pattern = schema.get("pattern", "")
    return "SAR" if "[A-Z]{3}" in pattern else "+966500000000" if "{5,20}" in pattern else "1"


def args_for(tool, places=(), links=lambda entity: "LINK", rid="R-1"):
    schema = tool["input_schema"]
    args = value_for(schema, places, links)
    if "id" in schema["properties"]:
        args["id"] = rid
    return args
