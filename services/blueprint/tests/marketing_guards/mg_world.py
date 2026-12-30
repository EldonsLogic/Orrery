"""Synthetic world of the guards: one made-up company, its roles, segments and people. The tool definitions come from the
real generator (`toolapi`), so the scopes are read the way the product reads them."""
import copy
from types import SimpleNamespace

import pytest

from marketing_guards import Campaign, MarketingGuards, MarketingRefused, Principal, Record
from toolapi import generate_tool_api

TENANT = "t_acme"


def text(value):
    return {"en": value, "ar": value}


def role(rid, scope, *entities):
    return {"id": rid, "labels": text(rid), "function": "custom", "scope": scope,
            "permissions": [{"entity": e, "actions": ["read"]} for e in entities]}


def segment(sid, *roles, audience="contact", value="x"):
    return {"id": sid, "labels": text(sid), "audience": audience, "visibleToRoles": list(roles),
            "filters": [{"field": "note", "op": "eq", "value": value}]}


COMPANY = {"type": "company"}
BLUEPRINT = {
    "meta": {"id": "bp", "revision": 3},
    "entities": [{"id": e, "labels": text(e), "fields": [{"id": "note", "type": "text", "labels": text("note")}]}
                 for e in ("contact", "lead")],
    "roles": [
        role("owner", COMPANY, "contact", "lead"),
        role("marketer", COMPANY, "contact"),
        role("riyadh", {"type": "branch", "values": ["riyadh"]}, "contact"),
        role("jeddah", {"type": "branch", "values": ["jeddah"]}, "contact"),
        role("both_branches", {"type": "branch", "values": ["jeddah", "riyadh"]}, "contact"),
        role("rep", {"type": "own_records"}, "contact"),
        role("picker", {"type": "assigned_records"}, "contact"),
        role("outsider", COMPANY, "contact", "lead"),
        role("no_read", COMPANY, "lead"),
        role("lead_boss", COMPANY, "lead")],
    "locations": [*({"id": b, "kind": "branch"} for b in ("riyadh", "jeddah", "dammam")),
                  {"id": "riyadh_store", "kind": "warehouse", "parent": "riyadh"}],
    "modules": {
        "crm": {"entities": {"contact": "contact", "lead": "lead"}},
        "marketing": {"segments": [
            segment("vip", "owner", "marketer", "riyadh", "jeddah", "both_branches", "rep", "picker", "no_read"),
            segment("nobody"),
            segment("leads", "owner", "lead_boss", audience="lead")]}},
}


def tools_of(blueprint):
    out = generate_tool_api(blueprint, registry={"source": "test", "entity_classes": {"contact": "plain", "lead": "plain"}})
    assert out.ok, out.errors
    return out.tools


TOOLS = tools_of(BLUEPRINT)


def contact(rid, owner, *places, entity="contact", **more):
    return Record(TENANT, entity, rid, owner=owner, places=places, **more)


PEOPLE = [contact("c1", "u_rep", "riyadh"), contact("c2", "u_rep", "jeddah"), contact("c3", "u_2", "riyadh"),
          contact("c4", "u_2", "riyadh", "jeddah"), contact("c5", "u_2", "dammam"), contact("c6", "")]


def person(*roles, subject="u_rep", tenant=TENANT, kind="human"):
    return Principal(tenant, subject, tuple(roles), kind=kind)


class World:
    """The guards over a setup that a test may change after the fact, as an owner would."""

    def __init__(self, placeholders=("month", "offer_name")):
        self.blueprint = copy.deepcopy(BLUEPRINT)
        self.tools, self.tenant = copy.deepcopy(TOOLS), TENANT
        self.guards = MarketingGuards(
            lambda _tenant: SimpleNamespace(tenant_id=self.tenant, tools=self.tools, blueprint=self.blueprint), placeholders)

    def segment(self, sid="vip"):
        return next(s for s in self.blueprint["modules"]["marketing"]["segments"] if s["id"] == sid)

    def campaign(self, *sids, recipients=None, tenant=TENANT):
        frozen = tuple(copy.deepcopy(self.segment(s)) for s in sids or ("vip",))
        return Campaign(tenant, frozen, tuple(PEOPLE if recipients is None else recipients))


def refused(call, *args):
    """The refusal of a call. For every refusal of every test: its texts, and that no other error hangs on it."""
    with pytest.raises(MarketingRefused) as caught:
        call(*args)
    said = caught.value
    assert said.labels["en"] and said.labels["ar"] and "{" not in said.labels["en"] + said.labels["ar"]
    assert not any(ch.isdigit() for ch in said.labels["en"] + said.labels["ar"]), "a refusal gives no number away"
    assert said.__cause__ is None and said.__context__ is None, "an error tracker would follow this to the first error"
    return said


def ids(records):
    return [r.id for r in records]
