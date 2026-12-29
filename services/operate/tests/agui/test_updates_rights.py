"""OPR-027, ADR-0097 item 3: the feed's screens, audience, records and fields follow the tenant's real roles. The tool
definitions come from the real generator and the caller's roles from the real identity service (control plane)."""
import copy
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from agui import Principal
from agui.notifications import Notification, message_for
from agui.outbox import OutboxNotificationFeed
from agui.ports import IdentityAdapter
from agui.rights import FeedRights, Record
from evstream import MemoryStore
from toolapi import generate_tool_api

from conftest import HOST, make  # noqa: F401  (make is a fixture)
from test_outbox_feed import emit
from test_updates import KEY, UpdatesConfig, cfg_for, collect, notes, updates

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "services/control-plane"))
from identity import (AuditLog, IdentityService, InMemoryRepository, Membership, MembershipStatus,  # noqa: E402
                      Person, Realm, RealmConfig, RoleInfo, TenantState, TestOnlyHmacSha256Signer)

T0 = 1_900_000_000


def text(value):
    return {"en": value, "ar": value}


def role(rid, scope, *permissions):
    return {"id": rid, "labels": text(rid), "function": "custom", "scope": scope, "permissions": [
        dict(p, actions=p.get("actions", ["read", "update"])) for p in permissions]}


BLUEPRINT = {
    "meta": {"id": "bp", "revision": 3},
    "entities": [{"id": e, "labels": text(e), "fields": [{"id": f, "type": "text", "labels": text(f)} for f in fields]}
                 for e, fields in {"task": ["subject"], "leave_request": ["reason", "employee_name"],
                                   "employee": ["employee_name", "iqama_number"]}.items()],
    "roles": [
        role("hr", {"type": "company"}, {"entity": "leave_request"}, {"entity": "employee"}),
        role("hr_lead", {"type": "company"}, {"entity": "leave_request"}),
        role("staff", {"type": "own_records"}, {"entity": "leave_request"}, {"entity": "task"}),
        role("branch_lead", {"type": "branch", "values": ["riyadh"]}, {"entity": "leave_request"}),
        role("auditor", {"type": "company"}, {"entity": "leave_request", "hiddenFields": ["employee_name"]}),
        role("picker", {"type": "assigned_records"}, {"entity": "task"}),
        role("sales", {"type": "company"}, {"entity": "task"})],
    "approvals": [{"id": "leave_ok", "labels": text("x"), "appliesTo": {"entity": "leave_request", "action": "update"},
                   "steps": [{"order": 1, "approverRole": "hr_lead", "mode": "any_one"}]}],
}


@pytest.fixture(scope="module")
def tools():
    result = generate_tool_api(BLUEPRINT, registry={"source": "test", "entity_classes": {
        "leave_request": "plain", "employee": "plain"}})
    assert result.ok, result.errors
    return result.tools


class Records:
    def __init__(self, *records):
        self.by_id = {r.id: r for r in records}
        self.asked = []

    def __call__(self, tenant_id, entity, record_id):
        self.asked.append((tenant_id, entity, record_id))
        return self.by_id.get(record_id)


LEAVE = Record("t_acme", "leave_request", "rec_1", owner="u_1", places=("riyadh",),
               title_field="employee_name", title="Layla")


BRANCHES = [{"id": "riyadh", "kind": "branch"}, {"id": "jeddah", "kind": "branch"}]


def rights_for(tools, *records, locations=BRANCHES):
    def plan(tenant_id):
        return SimpleNamespace(tenant_id=tenant_id, tools=tools if tenant_id == "t_acme" else [], locations=locations)

    return FeedRights(plan, Records(*(records or (LEAVE,))), agent=lambda t, sid: ("u_1", "sales"),
                      admins_of=lambda t: ())


def notice(rights, entity="leave_request", rid="rec_1", type=None):
    """What the feed makes of one event, as an owner of nothing sees it: before any person is judged."""
    store = MemoryStore()
    emit(store, entity, rid=rid, type=type)
    items, _ = OutboxNotificationFeed(store, rights.resolve).read_page(person("hr"), ("board", "inbox", "hr"), "0", 5)
    return items[0] if items else None


def person(*roles, subject="u_1", tenant="t_acme"):
    return Principal(tenant, subject, roles, "s1")


# -- the map from screen to role ------------------------------------------------------------------------------------
def test_a_screen_is_open_to_the_roles_that_may_read_something_on_it(tools):
    assert rights_for(tools).surface_roles("t_acme") == {
        "board": frozenset({"staff", "sales"}),  # picker: assigned_records cannot be applied yet
        "inbox": frozenset(),
        "hr": frozenset({"hr", "hr_lead", "staff", "branch_lead", "auditor"}),
        "agents": frozenset({"hr", "hr_lead", "staff", "branch_lead", "auditor", "picker", "sales"})}  # every role the
    # Blueprint gives anything to: an owner who lost the agent's role still hears of a pause; who sees what is asked for
    # each notice (ADR-0169 item 4)


def test_a_role_gives_nobody_a_notice_about_an_agent(tools):
    n = Notification(id="srun_1_end", tenant_id="t_acme", surface="agents", kind="run_done", ref_type="agent", ref_id="sch_1",
                     seq=1, audience_subjects=("u_1", "u_2"), audience_roles=("hr", "sales"))
    rights, everything = rights_for(tools), ("staff", "sales", "hr", "auditor")
    assert rights.authorize(person("sales"), n) == {"count"}
    assert rights.authorize(person(*everything, subject="u_2"), n) is None, "named, and not its owner"
    assert rights.authorize(person("hr"), n) is None, "its owner, without its role"
    assert rights.authorize(person("sales"), replace(n, audience_subjects=("u_2",))) is None, "not named"
    assert rights.authorize(person("sales"), replace(n, tenant_id="t_other")) is None
    assert rights.authorize(person("sales"), replace(n, kind="item_created")) is None


@pytest.mark.parametrize("requires", [None, {}, {"roles": "hr"}, {"roles": [None, 1]}])
def test_a_definition_without_roles_opens_the_agents_to_nobody(requires):
    assert rights_for([{"name": "task.get", "requires": requires}, None]).surface_roles("t_acme")["agents"] == frozenset()


def test_another_tenants_roles_open_nothing(tools):
    assert set(rights_for(tools).surface_roles("t_other").values()) == {frozenset()}


@pytest.mark.parametrize("break_it", [
    lambda t: t.update(kind="write"), lambda t: t.update(entity="customer"), lambda t: t.pop("requires"),
    lambda t: t["requires"].update(roles="hr_lead"), lambda t: t["requires"].update(scopes_by_role=None),
    lambda t: t["requires"]["scopes_by_role"].update(hr_lead={"type": "planet"})])
def test_a_definition_that_cannot_be_read_opens_nothing(tools, break_it):
    broken = copy.deepcopy(tools)
    rights = rights_for(broken)
    n = notice(rights)
    assert rights.authorize(person("hr_lead"), n) == {"name"} and "hr_lead" in n.audience_roles
    break_it(next(t for t in broken if t["name"] == "leave_request.get"))
    assert rights.authorize(person("hr_lead"), n) is None
    assert "hr_lead" not in rights.surface_roles("t_acme")["hr"]
    again = notice(rights)
    assert again is None or "hr_lead" not in again.audience_roles


def test_two_definitions_for_one_record_type_open_nothing(tools):
    doubled = tools + [t for t in tools if t["name"] == "leave_request.get"]
    assert rights_for(doubled).authorize(person("hr"), notice(rights_for(tools))) is None


# -- for whom an event is -------------------------------------------------------------------------------------------
def test_an_event_is_for_the_roles_that_read_it_and_carries_our_own_id(tools):
    n = notice(rights_for(tools))
    assert n.ref_id == "rec_1" and n.params == {"name": "Layla"} and n.entity == "leave_request"
    assert set(n.audience_roles) == {"hr", "hr_lead", "staff", "branch_lead", "auditor"} and n.audience_subjects == ()


def test_an_approval_notice_is_for_the_roles_that_approve_only(tools):
    rights = rights_for(tools)
    n = notice(rights, type="approval.requested")
    assert n.kind == "approval_needed" and n.audience_roles == ("hr_lead",)
    assert rights.authorize(person("hr_lead"), n) == {"name"}
    assert rights.authorize(person("hr"), n) is None  # reads the record, approves nothing
    # an audience that is too wide does not help either: the authorizer asks for itself
    assert rights.authorize(person("hr"), replace(n, audience_roles=("hr",))) is None


def removal(rights, rid="rec_1"):
    store = MemoryStore()
    emit(store, "leave_request", "deleted", rid=rid)
    items, _ = OutboxNotificationFeed(store, rights.resolve).read_page(person("hr"), ("hr",), "0", 5)
    return items[0] if items else None


@pytest.mark.parametrize("who,told", [
    (person("hr", subject="u_5"), True), (person("staff"), True), (person("branch_lead", subject="u_5"), True),
    (person("staff", subject="u_2"), False), (person("sales"), False), (person(), False),
    (person("staff", "branch_lead"), False)])
def test_a_removal_is_told_without_the_name_to_those_who_could_see_the_record(tools, who, told):
    rights = rights_for(tools, replace(LEAVE, deleted=True))
    n = removal(rights)
    assert (n.kind, n.change, n.ref_id, n.params) == ("item_removed", "removed", "rec_1", {})
    assert rights.authorize(who, n) == (frozenset() if told else None)


@pytest.mark.parametrize("record", [LEAVE, replace(LEAVE, id="rec_2", deleted=True)])
def test_a_removal_of_a_record_that_is_back_or_unknown_is_told_to_nobody(tools, record):
    rights = rights_for(tools, record)
    assert removal(rights) is None
    n = removal(rights_for(tools, replace(LEAVE, deleted=True)))
    assert rights.authorize(person("hr"), n) is None


def test_an_older_event_of_a_deleted_record_says_nothing_any_more(tools):
    rights = rights_for(tools)
    n = notice(rights)
    rights._record.by_id["rec_1"] = replace(LEAVE, deleted=True)
    assert rights.authorize(person("hr"), n) is None and notice(rights) is None


@pytest.mark.parametrize("locale,text_", [("en", "HR record removed"), ("ar", "إزالة: سجل في الموارد البشرية")])
def test_a_message_without_a_name_reads_as_a_sentence(locale, text_):
    assert message_for("notifications.hr.item_removed", locale, {}) == text_
    assert "Layla" in message_for("notifications.hr.item_removed", locale, {"name": "Layla"})


def test_nobody_is_told_about_a_record_that_is_gone_or_of_a_kind_nobody_reads(tools):
    assert notice(rights_for(tools), rid="rec_9") is None
    rights = rights_for(tools, Record("t_acme", "thread", "rec_1", title="x"))
    assert notice(rights, entity="thread") is None and rights._record.asked == []


def test_a_long_name_is_cut_not_dropped(tools):
    rights = rights_for(tools, replace(LEAVE, title="x" * 500))
    n = notice(rights)
    assert n.params == {"name": "x" * 200} and rights.authorize(person("hr"), n) == {"name"}


@pytest.mark.parametrize("wrong", [{"tenant_id": "t_other"}, {"entity": "task"}, {"id": "rec_2"}])
def test_a_reader_that_answers_with_another_record_is_a_fault_and_shows_nothing(tools, wrong):
    rights = rights_for(tools)
    n = notice(rights)
    rights._record.by_id["rec_1"] = replace(LEAVE, **wrong)
    with pytest.raises(ValueError):
        rights.authorize(person("hr"), n)
    assert type(notice(rights)).__name__ == "Unresolved"


@pytest.mark.parametrize("company", ["t_other", None, ""])
def test_a_plan_of_another_company_is_a_fault_and_gives_no_rights(tools, company):
    rights = rights_for(tools)
    n, plan = notice(rights), rights._plan
    rights._plan = lambda tenant_id: SimpleNamespace(**{**vars(plan(tenant_id)), "tenant_id": company})
    with pytest.raises(ValueError):
        rights.surface_roles("t_acme")
    with pytest.raises(ValueError):
        rights.authorize(person("hr"), n)
    assert type(notice(rights)).__name__ == "Unresolved"


# -- one person, one record, now ------------------------------------------------------------------------------------
@pytest.mark.parametrize("who,sees", [
    (person("hr", subject="u_5"), True), (person("staff"), True), (person("staff", subject="u_2"), False),
    (person("branch_lead", subject="u_5"), True), (person("sales"), False), (person(), False),
    (person("hr", "sales", subject="u_5"), True),
    (person("staff", "branch_lead"), False),  # two scopes on one record type: their union would open too much
    (person("staff", "hr"), False)])
def test_the_scope_of_the_callers_own_role_decides(tools, who, sees):
    rights = rights_for(tools)
    assert (rights.authorize(who, notice(rights)) is not None) is sees


@pytest.mark.parametrize("places,sees", [
    (("riyadh",), True), (("riyadh", "riyadh"), True), ((), False), (("jeddah",), False),
    (("riyadh", "jeddah"), False), (("jeddah", "riyadh"), False)])  # moved from one branch to the other: not to one lead
def test_every_place_of_a_record_has_to_be_one_the_role_names(tools, places, sees):
    rights = rights_for(tools, replace(LEAVE, places=places))
    assert (rights.authorize(person("branch_lead", subject="u_5"), notice(rights)) is not None) is sees


def test_the_record_is_judged_as_it_is_now(tools):
    rights = rights_for(tools)
    n = notice(rights)
    assert rights.authorize(person("staff"), n) and rights.authorize(person("branch_lead"), n)
    rights._record.by_id["rec_1"] = replace(LEAVE, owner="u_2", places=("jeddah",))
    assert rights.authorize(person("staff"), n) is None and rights.authorize(person("branch_lead"), n) is None
    rights._record.by_id["rec_1"] = replace(LEAVE, owner="", places=())
    assert rights.authorize(person("staff", subject=""), n) is None and rights.authorize(person("branch_lead"), n) is None
    rights._record.by_id.clear()
    assert rights.authorize(person("hr"), n) is None


def test_a_role_that_cannot_be_applied_yet_sees_nothing(tools):
    rights = rights_for(tools, Record("t_acme", "task", "rec_1", owner="u_1", title_field="subject", title="Call"))
    n = notice(rights, entity="task")
    assert rights.authorize(person("sales"), n) == {"name"} and rights.authorize(person("picker"), n) is None


def test_a_name_from_a_field_hidden_from_the_role_is_left_out(tools):
    rights = rights_for(tools)
    assert rights.authorize(person("auditor"), notice(rights)) == frozenset()


@pytest.mark.parametrize("hides", [True, False])
def test_a_name_made_through_a_link_to_a_hidden_record_is_left_out(hides):
    """OPR-004, ADR-0153 item 14: code writes the title of a leave request from the employee, and the plan hides a field of
    employees from this role. The leave request itself hides nothing, so its own definition alone would show the name."""
    plan = copy.deepcopy(BLUEPRINT)
    fields = plan["entities"][1]["fields"]
    fields += [{"id": "employee", "type": "link", "target": "employee", "labels": text("employee")},
               {"id": "title", "type": "string", "labels": text("title"), "readOnly": True,
                "computed": {"function": "sample.title", "inputs": ["employee"]}}]
    plan["roles"][1]["permissions"].append({"entity": "employee", "actions": ["read"],
                                            **({"hiddenFields": ["employee_name"]} if hides else {})})
    made = generate_tool_api(plan, registry={"source": "test", "entity_classes": {"leave_request": "plain", "employee": "plain"}})
    assert made.ok, made.errors
    rights = rights_for(made.tools, replace(LEAVE, title_field="title", title="Layla, 777"))
    assert rights.authorize(person("hr_lead"), notice(rights)) == (frozenset() if hides else {"name"})


@pytest.mark.parametrize("field", ["iqama_number", "not_a_field", ""])
def test_a_name_from_an_identity_field_or_no_known_field_is_shown_to_nobody(tools, field):
    rights = rights_for(tools, Record("t_acme", "employee", "rec_1", title_field=field, title="2345678901"))
    assert rights.authorize(person("hr"), notice(rights, entity="employee")) == frozenset()


# -- through the stream, with the real identity service --------------------------------------------------------------
class RoleStore:
    def __init__(self):
        self.held, self.hook = {}, None

    def roles_for(self, tenant_id, person_id):
        if self.hook:
            self.hook()
        return tuple(RoleInfo(r) for r in self.held.get((tenant_id, person_id), ()))

    def permissions_for(self, tenant_id, person_id):
        return frozenset()


@pytest.fixture
def world(make, tools):
    """One leave request of u_1, one of u_2, and people who sign in with a real token."""
    deps, _ = make()
    repo, roles = InMemoryRepository(), RoleStore()
    identity = IdentityService(repo=repo, roles=roles, audit=AuditLog(), clock=lambda: T0, **{
        name: RealmConfig(realm, f"https://{name}.example.test", f"app-{name}", TestOnlyHmacSha256Signer(name.encode() * 8, name))
        for name, realm in (("customer", Realm.CUSTOMER), ("staff", Realm.STAFF))})
    deps.verifier = IdentityAdapter(identity)
    store = MemoryStore()
    emit(store, "leave_request", rid="rec_1")
    emit(store, "leave_request", rid="rec_2")
    rights = rights_for(tools, LEAVE, replace(LEAVE, id="rec_2", owner="u_2", title="Omar", places=()))

    class World:
        def sign_in(self, who, *held, tenant="t_acme"):
            repo.put_tenant(TenantState(tenant))
            repo.put_person(Person(who, who))
            repo.put_membership(Membership(who, tenant))
            roles.held[tenant, who] = held
            return identity.issue_customer_token(who, tenant, mfa_satisfied=False, auth_time=T0).access_token

        def stream(self, token, polls=2, **kw):
            cfg = UpdatesConfig(feed=OutboxNotificationFeed(store, rights.resolve), surface_roles=rights.surface_roles,
                                authorize=rights.authorize, cursor_key=KEY, product_domain="example.test", **kw)
            return updates(deps, cfg=cfg, token=token, data={"surfaces": ["hr", "board"]}, polls=polls)

    w = World()
    w.identity, w.roles, w.records, w.deps, w.store = identity, roles, rights._record, deps, store
    return w


def test_each_person_gets_what_their_own_role_reads(world):
    seen = {}
    for who, held in {"u_1": "staff", "u_2": "staff", "u_3": "hr", "u_4": "branch_lead", "u_5": "auditor"}.items():
        evs, _ = collect(world.stream(world.sign_in(who, held)))
        assert evs[-1]["type"] == "RUN_FINISHED"
        seen[who] = [(n["refId"], n["params"].get("name")) for n in notes(evs)]
    assert seen == {"u_1": [("rec_1", "Layla")], "u_2": [("rec_2", "Omar")],
                    "u_3": [("rec_1", "Layla"), ("rec_2", "Omar")], "u_4": [("rec_1", "Layla")],
                    "u_5": [("rec_1", None), ("rec_2", None)]}


def test_a_person_whose_roles_read_nothing_there_gets_no_stream(world):
    assert world.stream(world.sign_in("u_6")).status == 403
    assert world.stream(world.sign_in("u_7", "no_such_role")).status == 403


def test_a_session_of_another_company_opens_nothing_here(world):
    assert world.stream(world.sign_in("u_8", "hr", tenant="t_other")).status == 401


def test_a_removal_reaches_the_screen_of_those_who_could_see_it_and_of_nobody_else(world):
    world.records.by_id["rec_1"] = replace(LEAVE, title="Layla", deleted=True)
    emit(world.store, "leave_request", "deleted", rid="rec_1")
    got = {}
    for who, held in {"u_1": "staff", "u_2": "staff", "u_3": "hr"}.items():
        evs, raw = collect(world.stream(world.sign_in(who, held)))
        assert "Layla" not in raw
        got[who] = [(n["refId"], n["change"], n["params"]) for n in notes(evs) if n["change"] == "removed"]
        assert ("rec_1" in raw) is bool(got[who])
    assert got == {"u_1": [("rec_1", "removed", {})], "u_2": [], "u_3": [("rec_1", "removed", {})]}


@pytest.mark.parametrize("read", [1, 2, 3, 4])
def test_a_role_taken_away_during_any_read_of_the_record_stops_what_follows(world, read):
    """Resolving reads the record once, the decision about the item once, and each of its two frames once more."""
    world.records.by_id.pop("rec_2")
    token, look, reads = world.sign_in("u_3", "hr"), world.records.__call__, []

    def taken_away(*a):
        reads.append(a)
        if len([r for r in reads if r[2] == "rec_1"]) == read and a[2] == "rec_1":
            world.roles.held["t_acme", "u_3"] = ()
        return look(*a)

    res = world.stream(token)
    world.deps.updates.authorize.__self__._record = taken_away
    evs, raw = collect(res)
    assert ("Layla" in raw) is (read == 4) and "live.update" not in raw and evs[-1]["code"] == "permission_denied"


def test_one_of_two_roles_withdrawn_just_before_the_first_frame_ends_the_stream(world):
    """The other role still opens the same screen and the same record, so only the changed roles say so."""
    world.records.by_id.pop("rec_2")
    token, look, reads = world.sign_in("u_3", "hr", "hr_lead"), world.records.__call__, []

    def withdrawn(*a):
        reads.append(a[2])
        if reads.count("rec_1") == 3:  # the look-up, the decision, and now the question before the first frame
            world.roles.held["t_acme", "u_3"] = ("hr",)
        return look(*a)

    res = world.stream(token)
    world.deps.updates.authorize.__self__._record = withdrawn
    evs, raw = collect(res)
    assert notes(evs) == [] and "rec_1" not in raw and evs[-1]["code"] == "permission_denied"


@pytest.mark.parametrize("read,name", [(2, "Nadia"), (3, "Nadia"), (4, "Layla")])
def test_a_rename_is_no_fault_and_costs_nobody_the_item(world, read, name):
    """The name is read when the item is looked up, for the decision and before each of the two frames. Before the first
    one the item is looked up again. After it the second one, which has no name, goes out as it is."""
    world.records.by_id.pop("rec_2")
    look, reads = world.records.__call__, []

    def renamed(*a):
        reads.append(a[2])
        if reads.count("rec_1") == read:
            world.records.by_id["rec_1"] = replace(LEAVE, title="Nadia")
        return look(*a)

    world.records.asked.clear()
    res = world.stream(world.sign_in("u_3", "hr"))
    world.deps.updates.authorize.__self__._record = renamed
    alerts, world.deps.updates._alerts = [], SimpleNamespace(send=lambda *a: alerts.append(a))
    evs, raw = collect(res)
    assert [n["params"] for n in notes(evs)] == [{"name": name}] and ("Layla" in raw) is (name == "Layla")
    assert len([e for e in evs if e.get("name") == "live.update"]) == 1 and evs[-1]["type"] == "RUN_FINISHED"
    assert alerts == [] and world.deps.updates.authorize_failed_count == 0
    assert "permission.denied" not in [e["type"] for e in world.store.read("t_acme", limit=1000)]


def test_a_role_taken_away_while_an_item_is_decided_shows_nothing_of_it(world):
    token = world.sign_in("u_3", "hr")
    read = world.records.__call__

    def taken_away(*a):
        world.roles.held["t_acme", "u_3"] = ()
        return read(*a)

    res = world.stream(token)
    world.deps.updates.authorize.__self__._record = taken_away
    evs, raw = collect(res)
    assert notes(evs) == [] and "rec_1" not in raw and evs[-1]["code"] == "permission_denied"


def test_a_membership_that_is_suspended_ends_the_stream(world):
    res = world.stream(world.sign_in("u_3", "hr"))
    world.identity.repo.bump_membership_session("u_3", "t_acme", status=MembershipStatus.SUSPENDED)
    evs, _ = collect(res)
    assert notes(evs) == [] and evs[-1]["code"] == "permission_denied"


def test_a_role_store_that_fails_at_connect_opens_nothing(world):
    token = world.sign_in("u_3", "hr")

    def down():
        raise RuntimeError("down")

    world.roles.hook = down
    assert world.stream(token).status == 401


def test_the_adapter_hands_on_role_ids_and_refuses_a_role_without_one():
    class Identity:
        roles = (RoleInfo("hr"),)

        def verify_customer_token(self, token, tenant_id):
            return type("Claims", (), {"tenant": tenant_id, "subject": "u", "token_id": "t", "session_id": "s",
                                      "kind": SimpleNamespace(value="human")})()

        def caller_roles(self, claims, tenant_id):
            return self.roles

    assert IdentityAdapter(Identity()).verify("tok", "t_acme").role_ids == ("hr",)
    Identity.roles = (RoleInfo(""),)
    with pytest.raises(PermissionError):
        IdentityAdapter(Identity()).verify("tok", "t_acme")


@pytest.mark.parametrize("roles", [None, {"inbox": ("sales",)}])
def test_the_route_is_off_without_a_map_that_asks_per_tenant(make, roles):
    deps, _ = make()
    cfg = cfg_for(None)
    cfg.surface_roles = roles
    assert updates(deps, cfg=cfg).status == 404


def test_a_map_that_fails_at_connect_opens_nothing_and_mid_stream_ends_it(make):
    from test_updates import FakeFeed, note, roles_of
    deps, _ = make()
    cfg = cfg_for(FakeFeed([note(1)]))
    cfg.surface_roles = lambda tenant_id: 1 / 0
    assert updates(deps, cfg=cfg).status == 500 and cfg._open == {}
    cfg.surface_roles = roles_of
    res = updates(deps, cfg=cfg)
    cfg.surface_roles = lambda tenant_id: 1 / 0
    evs, _ = collect(res)
    assert notes(evs) == [] and evs[-1]["code"] == "internal_error" and cfg._open == {}
