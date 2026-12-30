"""BPL-090, guards 1 and 3: who sees the count, the people, the frozen list and the reach, and who may approve."""
import copy
import json
from dataclasses import replace
from types import SimpleNamespace

import pytest
from mg_world import PEOPLE, TENANT, World, contact, ids, person, refused, tools_of

from agui import rights
from marketing_guards import Campaign, MarketingGuards, Principal, guards


@pytest.fixture
def world():
    return World()


def everything(world, who, campaign=None, sid="vip"):
    """Each way to learn something about a segment, or to act on it."""
    g, campaign = world.guards, campaign or world.campaign(sid)
    return [(g.member_count, who, sid, PEOPLE), (g.members, who, sid, PEOPLE), (g.recipients, who, campaign),
            (g.reach, who, campaign), (g.check_approval, who, campaign)]


# ---- 1. the count is cut to the viewer's row scope -------------------------------------------------------------------
@pytest.mark.parametrize("who, sees", [
    (person("owner"), ["c1", "c2", "c3", "c4", "c5", "c6"]),
    (person("riyadh"), ["c1", "c3"]),  # c4 is in Riyadh and in Jeddah: every place has to be one of the role's
    (person("jeddah"), ["c2"]),
    (person("both_branches"), ["c1", "c2", "c3", "c4"]),
    (person("rep"), ["c1", "c2"]),
    (person("rep", subject="u_9"), []),
])
def test_a_count_holds_only_people_inside_the_viewers_scope(world, who, sees):
    assert ids(world.guards.members(who, "vip", PEOPLE)) == sees
    assert world.guards.member_count(who, "vip", PEOPLE) == len(sees)
    assert ids(world.guards.recipients(who, world.campaign())) == sees
    assert world.guards.reach(who, world.campaign()) == len(sees)


def test_the_ids_of_these_tests_are_the_same_in_every_run(request):
    """`pytest -n` stops when two workers collect different ids, and an id made from an object holds its address."""
    assert not [i.nodeid for i in request.session.items if "marketing_guards" in i.nodeid and " at 0x" in i.nodeid]


def test_the_people_come_back_without_the_title_the_caller_put_in(world):
    """The guard knows no field rights, so it hands on no field: a name is read through the ordinary record read."""
    people = [replace(p, title_field="mobile", title="+966500000001") for p in PEOPLE]
    for seen in (world.guards.members(person("owner"), "vip", people),
                 world.guards.recipients(person("owner"), world.campaign(recipients=people))):
        assert seen == tuple(PEOPLE) and "+966" not in repr(seen)


def test_the_rule_on_places_is_the_shared_one():
    assert (guards._inside, guards._readers, guards._reading) == (rights._inside, rights._readers, rights._reading)


def test_a_branch_sees_the_people_of_its_warehouses_as_the_tool_calls_do(world):
    people = [contact("c7", "u_2", "riyadh_store")]
    assert ids(world.guards.members(person("riyadh"), "vip", people)) == ["c7"]
    assert ids(world.guards.members(person("jeddah"), "vip", people)) == []


@pytest.mark.parametrize("locations", [None, [{"kind": "branch"}], [{"id": "riyadh"}]])
def test_locations_that_cannot_be_read_open_nothing(world, locations):
    world.blueprint["locations"] = locations
    for call in everything(world, person("riyadh"))[:4]:
        assert refused(*call).code == "MKG-003"


@pytest.mark.parametrize("roles", [("riyadh", "jeddah"), ("rep", "marketer"), ("riyadh", "outsider"), ("owner", "picker"), ("owner", "riyadh")])
def test_roles_with_different_scopes_are_never_added_up(world, roles):
    for call in everything(world, person(*roles)):
        refused(*call)


def test_one_id_in_two_record_types_is_two_people(world):
    """Two record types may use the same ids: only the same id of the same type is a doubled entry."""
    mixed = world.campaign("vip", "leads", recipients=[contact("x1", "u_2"), contact("x1", "u_2", entity="lead")])
    assert world.guards.reach(person("owner"), mixed) == 2
    assert world.guards.check_approval(person("owner"), mixed) is None


def test_a_scope_nobody_can_apply_yet_shows_nothing(world):
    assert refused(world.guards.member_count, person("picker"), "vip", PEOPLE).code == "MKG-001"


def test_a_deleted_person_is_not_counted(world):
    people = [PEOPLE[0], replace(PEOPLE[1], deleted=True)]
    assert world.guards.member_count(person("owner"), "vip", people) == 1


@pytest.mark.parametrize("people", [
    None, "c1", {"c1": PEOPLE[0]}, pytest.param(iter(PEOPLE), id="an iterator"), 7, ["c1"], [{"id": "c1"}], [None],
    [PEOPLE[0], PEOPLE[0]],
    [PEOPLE[0], replace(PEOPLE[0], owner="u_9")],
    [replace(PEOPLE[0], tenant_id="t_other")],
    [replace(PEOPLE[0], entity="lead")],
    [replace(PEOPLE[0], id="")], [replace(PEOPLE[0], id=1)],
    [replace(PEOPLE[0], owner=None)],
    [replace(PEOPLE[0], places=None)], [replace(PEOPLE[0], places="riyadh")], [replace(PEOPLE[0], places=(1,))],
    [replace(PEOPLE[0], deleted="no")],
], ids=repr)
def test_a_list_of_people_that_cannot_be_trusted_is_refused_whole(world, people):
    for who in (person("owner"), person("riyadh")):
        assert refused(world.guards.member_count, who, "vip", people).code == "MKG-004"
        assert refused(world.guards.reach, who, Campaign(TENANT, (world.segment(),), people)).code == "MKG-004"
    assert refused(world.guards.check_approval, person("owner"), Campaign(TENANT, (world.segment(),), people)).code == "MKG-004"


# ---- only a verified human is a user (Q-431, Q-672(a)) ---------------------------------------------------------------
NOT_HUMAN = ["agent", "service", "", None, "robot", "Human", "HUMAN", "human ", "user", True, ("human",), ["human"], {"human": 1}]


@pytest.mark.parametrize("kind", NOT_HUMAN, ids=repr)
@pytest.mark.parametrize("roles", [("owner",), ("marketer",), ("owner", "marketer")], ids=repr)
def test_only_a_human_approves(world, kind, roles):
    """The same answer as to a role that may not approve, whatever is on the list."""
    assert world.guards.check_approval(person(*roles), world.campaign()) is None
    outsider = refused(world.guards.check_approval, person("outsider"), world.campaign())
    for people in (PEOPLE, PEOPLE[:1], [], None, [PEOPLE[0], PEOPLE[0]]):
        said = refused(world.guards.check_approval, person(*roles, kind=kind), Campaign(TENANT, (world.segment(),), people))
        assert (said.code, said.labels, said.where) == (outsider.code, outsider.labels, outsider.where) == ("MKG-002", outsider.labels, "")


@pytest.mark.parametrize("kind", NOT_HUMAN, ids=repr)
def test_only_a_human_sees_people_and_counts(world, kind):
    """The same answer as for a segment that is not shared."""
    for call in everything(world, person("owner", kind=kind))[:4]:
        said = refused(*call)
        assert (said.code, said.where) == ("MKG-001", "")


def test_a_person_whose_kind_was_never_set_is_no_human(world):
    for call in everything(world, Principal(TENANT, "u_rep", ("owner",))):
        refused(*call)


# ---- 3. a role outside visibleToRoles --------------------------------------------------------------------------------
@pytest.mark.parametrize("who", [
    person("outsider"), person("no_read"), person(), person("Owner"), person("OWNER"), person("owner "), person("own"),
], ids=lambda p: repr(p.role_ids))
def test_a_role_outside_the_list_gets_nothing_at_all(world, who):
    for call in everything(world, who):
        refused(*call)


@pytest.mark.parametrize("who", [person("owner"), person("marketer"), person("riyadh"), person("outsider")])
def test_an_empty_list_means_nobody(world, who):
    for call in everything(world, who, sid="nobody"):
        refused(*call)


def test_the_role_that_is_named_has_to_read_the_people_itself(world):
    """`no_read` is named but reads no contact, `outsider` reads contacts but is not named: together they open nothing."""
    for call in everything(world, person("no_read", "outsider")):
        refused(*call)


@pytest.mark.parametrize("roles", [None, "owner", "marketer owner", {"owner": True}, ("owner", None), ("owner", ""), ("owner", 1),
                                   ("owner", "ghost"), [["owner"]], 7], ids=repr)
def test_roles_of_the_wrong_shape_or_unknown_open_nothing(world, roles):
    for call in everything(world, replace(person("owner"), role_ids=roles)):
        assert refused(*call).code == "MKG-003"


def test_a_role_as_text_is_no_list_of_roles(world):
    """Text gives its letters one by one: for a role with a name of one letter that would be a list of one role."""
    for part in (world.blueprint["roles"], world.segment()["visibleToRoles"], world.tools):
        part[:] = json.loads(json.dumps(part).replace('"marketer"', '"m"'))
    assert world.guards.member_count(person("m"), "vip", PEOPLE) == len(PEOPLE)
    for call in everything(world, replace(person("owner"), role_ids="m")):
        assert refused(*call).code == "MKG-003"


@pytest.mark.parametrize("who", [None, "u_rep", {"role_ids": ["owner"]}, SimpleNamespace(tenant_id=TENANT, subject="u", role_ids=("owner",)),
                                 SimpleNamespace(tenant_id=TENANT, subject="u", role_ids=("owner",), kind="human"),
                                 person("owner", subject=""), person("owner", subject=None), person("owner", tenant=""),
                                 person("owner", tenant="t_other")], ids=repr)
def test_nobody_is_judged_without_a_verified_person_of_this_company(world, who):
    for call in everything(world, who):
        assert refused(*call).code == "MKG-003"


@pytest.mark.parametrize("named", [None, "owner", "the owner", {"owner": True}, ["owner", 1], [["owner"]], 7, True], ids=repr)
def test_a_list_of_roles_of_the_wrong_shape_opens_nothing(world, named):
    """`"owner" in "the owner"` is true in Python; here it opens nothing."""
    world.segment()["visibleToRoles"] = named
    for call in everything(world, person("owner")):
        refused(*call)


def test_a_segment_without_a_list_of_roles_opens_nothing(world):
    del world.segment()["visibleToRoles"]
    for call in everything(world, person("owner")):
        refused(*call)


def break_plan(world, how):
    def boom(_tenant):
        raise OSError("secret-host:5432 is down")

    if how == "down":
        world.guards = MarketingGuards(boom)
    elif how == "none":
        world.guards = MarketingGuards(lambda _tenant: None)
    elif how == "other company":
        world.tenant = "t_other"
    elif how == "no tools":
        world.tools = None
    elif how == "no roles":
        del world.blueprint["roles"]
    elif how == "a role twice":
        world.blueprint["roles"].append(copy.deepcopy(world.blueprint["roles"][0]))


@pytest.mark.parametrize("how", ["down", "none", "other company", "no tools", "no roles", "a role twice"])
def test_a_permission_source_that_fails_opens_nothing(world, how):
    calls = everything(world, person("owner"))
    break_plan(world, how)
    for call in calls:
        said = refused(getattr(world.guards, call[0].__name__), *call[1:])
        assert said.code == "MKG-003" and "secret-host" not in f"{said} {said.where} {said.labels}"
        assert said.where != "" or how in ("other company", "a role twice"), "the kind of the error is kept for our log"


def test_definitions_that_cannot_be_read_open_nothing(world):
    doubled = world.tools + [t for t in world.tools if t["name"] == "contact.get"]
    for tools in ([], doubled, [{**t, "requires": None} for t in world.tools]):
        world.tools = tools
        for call in everything(world, person("owner")):
            refused(*call)


@pytest.mark.parametrize("sid", ["ghost", "VIP", "", None, 7, ["vip"]], ids=repr)
def test_an_unknown_segment_answers_like_one_that_is_not_shared(world, sid):
    unknown = refused(world.guards.member_count, person("owner"), sid, PEOPLE)
    hidden = refused(world.guards.member_count, person("outsider"), "vip", PEOPLE)
    assert (unknown.code, unknown.labels, unknown.where) == (hidden.code, hidden.labels, hidden.where)


def test_two_segments_with_one_id_open_nothing(world):
    world.blueprint["modules"]["marketing"]["segments"].append(copy.deepcopy(world.segment()))
    refused(world.guards.member_count, person("owner"), "vip", PEOPLE)


@pytest.mark.parametrize("change", [
    lambda s: s.pop("visibleToRoles"), lambda s: s.update(visibleToRoles="outsider"), lambda s: s.pop("audience"),
    lambda s: s.update(audience="supplier"), lambda s: s.pop("filters"),
], ids=["no list", "text for a list", "no audience", "unknown audience", "no filters"])
def test_a_broken_segment_answers_an_outsider_like_one_that_does_not_exist(world, change):
    change(world.segment())
    broken = refused(world.guards.member_count, person("outsider"), "vip", PEOPLE)
    unknown = refused(world.guards.member_count, person("outsider"), "ghost", PEOPLE)
    assert (broken.code, broken.where) == (unknown.code, unknown.where) == ("MKG-001", "")


@pytest.mark.parametrize("people", [PEOPLE, [], PEOPLE[:1], None, [PEOPLE[0], PEOPLE[0]]], ids=["all", "none", "one", "broken", "twice"])
def test_the_answer_to_an_outsider_does_not_depend_on_the_people(world, people):
    for who, codes in ((person("outsider"), ("MKG-001", "MKG-002")), (person("riyadh"), (None, "MKG-002"))):
        campaign = Campaign(TENANT, (world.segment(),), people)
        if codes[0]:
            assert refused(world.guards.member_count, who, "vip", people).code == codes[0]
            assert refused(world.guards.reach, who, campaign).code == codes[0]
        assert refused(world.guards.check_approval, who, campaign).code == codes[1]


# ---- 3. the campaign -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("who", [person("owner"), person("marketer"), person("owner", "marketer")], ids=lambda p: repr(p.role_ids))
def test_a_named_role_over_the_whole_company_may_approve(world, who):
    assert world.guards.check_approval(who, world.campaign()) is None


@pytest.mark.parametrize("who", [person("riyadh"), person("both_branches"), person("rep"), person("outsider")], ids=lambda p: repr(p.role_ids))
def test_a_role_that_would_not_see_every_recipient_may_not_approve(world, who):
    """The same answer when every recipient is inside the scope: else the refusal would say that there are others."""
    inside = world.campaign(recipients=[PEOPLE[0]])
    assert {refused(world.guards.check_approval, who, c).code for c in (inside, world.campaign())} == {"MKG-002"}


def test_a_campaign_needs_the_right_to_every_segment_it_uses(world):
    mixed = world.campaign("vip", "leads", recipients=[PEOPLE[0], contact("l1", "u_2", "riyadh", entity="lead")])
    assert ids(world.guards.recipients(person("owner"), mixed)) == ["c1", "l1"]
    assert world.guards.check_approval(person("owner"), mixed) is None
    for call in everything(world, person("marketer"), mixed)[2:]:
        refused(*call)


def test_an_approver_covers_every_segment_not_only_one(world):
    """Contacts and leads, each through a role of its own. One of the two roles over the whole company is not enough."""
    mixed = world.campaign("vip", "leads", recipients=[PEOPLE[0], contact("l1", "u_2", "riyadh", entity="lead")])
    assert world.guards.check_approval(person("marketer", "lead_boss"), mixed) is None
    for roles in (("riyadh", "lead_boss"), ("rep", "lead_boss"), ("lead_boss",), ("marketer",)):
        assert refused(world.guards.check_approval, person(*roles), mixed).code == "MKG-002"
    assert ids(world.guards.recipients(person("riyadh", "lead_boss"), mixed)) == ["c1", "l1"]


@pytest.mark.parametrize("recipients", [(), (PEOPLE[0],)], ids=["nobody", "one"])
def test_a_campaign_without_segments_is_nobodys(world, recipients):
    """No segment names a role, so nobody may see it: also when its list is empty."""
    for who in (person("owner"), person("outsider")):
        for call in everything(world, who, Campaign(TENANT, (), recipients))[2:]:
            assert refused(*call).code == ("MKG-002" if call[0] == world.guards.check_approval else "MKG-001")


def frozen_then(world, change):
    campaign = world.campaign()
    change(world.segment())
    return campaign


def test_a_role_taken_off_the_segment_after_the_freeze_loses_the_frozen_list(world):
    campaign = frozen_then(world, lambda s: s["visibleToRoles"].remove("marketer"))
    for call in everything(world, person("marketer"), campaign):
        refused(*call)


def test_a_role_added_after_the_freeze_does_not_get_the_older_list(world):
    campaign = frozen_then(world, lambda s: s["visibleToRoles"].append("outsider"))
    for call in everything(world, person("outsider"), campaign)[2:]:
        refused(*call)


def test_one_role_has_to_be_named_then_and_now(world):
    def swap(seg):
        seg["visibleToRoles"] = ["outsider"]
    campaign = frozen_then(world, swap)
    for call in everything(world, person("owner", "outsider"), campaign)[2:]:
        refused(*call)


@pytest.mark.parametrize("change", [
    lambda s: s["filters"][0].update(value="y"), lambda s: s["filters"].append({"field": "note", "op": "is_set"}),
    lambda s: s["visibleToRoles"].append("outsider"), lambda s: s["filters"][0].update(value=True),
], ids=["value", "filter", "role", "type of a value"])
def test_a_segment_changed_after_the_freeze_stops_the_approval_but_not_the_look_back(world, change):
    world.segment()["filters"][0]["value"] = 1  # equal to True in Python, another rule in a segment
    campaign = frozen_then(world, change)
    assert refused(world.guards.check_approval, person("owner"), campaign).code == "MKG-005"
    assert world.guards.reach(person("owner"), campaign) == len(PEOPLE)


def test_the_order_of_the_keys_of_a_segment_is_no_change(world):
    """The frozen copy may come back from a store that keeps another order."""
    def turn(seg):
        turned = dict(reversed(seg.items()))
        seg.clear()
        seg.update(turned)
    assert world.guards.check_approval(person("owner"), frozen_then(world, turn)) is None


def test_a_new_audience_stops_the_approval(world):
    campaign = frozen_then(world, lambda s: s.update(audience="lead"))
    assert refused(world.guards.check_approval, person("owner"), campaign).code == "MKG-005"


def test_a_role_narrowed_after_the_freeze_is_judged_as_it_is_now(world):
    campaign = world.campaign()
    next(r for r in world.blueprint["roles"] if r["id"] == "marketer")["scope"] = {"type": "own_records"}
    world.tools = tools_of(world.blueprint)
    assert ids(world.guards.recipients(person("marketer"), campaign)) == ["c1", "c2"]
    assert refused(world.guards.check_approval, person("marketer"), campaign).code == "MKG-002"


def test_a_list_of_another_record_type_than_the_audience_of_today_is_refused(world):
    campaign = world.campaign()
    world.blueprint["modules"]["crm"]["entities"]["contact"] = "lead"
    for call in everything(world, person("owner"), campaign):
        assert refused(*call).code == "MKG-004"


def test_a_new_name_of_the_segment_changes_nothing(world):
    campaign = frozen_then(world, lambda s: s.update(labels={"en": "New", "ar": "جديد"}))
    assert world.guards.check_approval(person("owner"), campaign) is None


def test_a_segment_that_is_gone_closes_its_campaigns(world):
    campaign = world.campaign()
    world.blueprint["modules"]["marketing"]["segments"] = []
    for call in everything(world, person("owner"), campaign):
        refused(*call)


@pytest.mark.parametrize("campaign", [
    None, {}, "c", Campaign(TENANT, (), tuple(PEOPLE)), Campaign(TENANT, None, tuple(PEOPLE)), Campaign(TENANT, ("vip",), tuple(PEOPLE)),
    Campaign(TENANT, ({},), tuple(PEOPLE)), Campaign("t_other", (BP_SEGMENT := World().segment(),), tuple(PEOPLE)),
    Campaign(TENANT, BP_SEGMENT, tuple(PEOPLE)),
], ids=["none", "dict", "text", "no segments", "segments missing", "segment by name", "empty segment", "other company", "bare segment"])
def test_a_broken_campaign_is_refused(world, campaign):
    for call in (world.guards.recipients, world.guards.reach, world.guards.check_approval):
        refused(call, person("owner"), campaign)


@pytest.mark.parametrize("recipients", [(), (PEOPLE[0], replace(PEOPLE[1], deleted=True))], ids=["nobody", "one is deleted"])
def test_an_approver_never_approves_a_list_that_is_empty_or_out_of_date(world, recipients):
    assert refused(world.guards.check_approval, person("owner"), world.campaign(recipients=recipients)).code == "MKG-004"
