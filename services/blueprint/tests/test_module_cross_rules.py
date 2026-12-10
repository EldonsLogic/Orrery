"""BPL-060: module cross-rules (ADR-0079). Each case mutates the valid modules example."""
import copy
import re

import pytest

from fixture_registry import REPO, _manifest
from test_modules import entity, example, field
from validator import ValidationContext, validate
from validator.rules_module_cross import MODULE_METRICS, fixed_block_contrast_failures

CROSS = {f"BP-MOD-{n:03d}" for n in range(11, 23)} | {"BP-MOD-006"}
CAPS = {
    "core.customer": ["core.customer.entities"],
    "core.item": ["core.item.entities"],
    "purchasing.purchase_order": ["purchasing.purchase_order.entities"],
    "crm.core": ["crm.module", "crm.lead", "crm.opportunity", "crm.customer", "crm.contact", "crm.activity", "crm.campaign"],
    "projects.core": ["projects.module", "projects.project", "projects.task", "projects.timesheet"],
    "manufacturing.core": ["manufacturing.module"] + [f"manufacturing.{c}" for c in (
        "item", "bom", "work_order", "job_card", "operation", "workstation", "routing",
        "subcontracting_order", "subcontracting_receipt")],
    "marketing.core": ["marketing.module", "marketing.campaign", "marketing.messaging_campaign", "marketing.email_campaign"],
}


def registry(drop=()):
    out = {}
    for cid, caps in CAPS.items():
        m = _manifest(cid)
        m["provides"] = [{"capability": c, "artifacts": [{"type": "entity", "ref": "entity/x"}]} for c in caps if c not in drop]
        out[cid] = [m]
    return out


def errors(bp, ctx=None, code=None):
    return [i for i in validate(bp, ctx).errors if (i.code == code if code else i.code in CROSS)]


def mod(bp, key):
    return bp["modules"][key]


def role(bp, rid):
    return next(r for r in bp["roles"] if r["id"] == rid)


def perm(bp, rid, ent):
    return next(p for p in role(bp, rid)["permissions"] if p["entity"] == ent)


def drop_perm(bp, rid, ent):
    role(bp, rid)["permissions"] = [p for p in role(bp, rid)["permissions"] if p["entity"] != ent]


def refused(bp, code, ctx=None):
    assert errors(bp, ctx, code), [str(i) for i in validate(bp, ctx).errors]


def test_example_passes_with_and_without_a_registry():
    assert errors(example()) == []
    assert errors(example(), ValidationContext(registry=registry())) == []


# --- component (BP-MOD-011) ---
@pytest.mark.parametrize("key", ["crm", "projects", "manufacturing", "marketing"])
def test_module_component_must_be_listed(key):
    bp = example()
    mod(bp, key)["component"] = "ghost.component"
    refused(bp, "BP-MOD-011")


@pytest.mark.parametrize("key", ["crm", "projects", "manufacturing", "marketing"])
def test_module_component_must_provide_the_module_capability(key):
    refused(example(), "BP-MOD-011", ValidationContext(registry=registry(drop=(f"{key}.module",))))


def test_module_component_missing_from_the_registry_is_refused():
    reg = registry()
    del reg["crm.core"]
    refused(example(), "BP-MOD-011", ValidationContext(registry=reg))


def test_without_a_registry_the_capability_check_warns():
    assert "BP-MOD-011" in {i.code for i in validate(example()).warnings}


# --- concept bindings (BP-MOD-012) ---
@pytest.mark.parametrize("key,concept", [("crm", "lead"), ("projects", "task"), ("manufacturing", "bom"), ("marketing", "campaign")])
def test_ghost_concept_entity_is_refused(key, concept):
    bp = example()
    mod(bp, key)["entities"][concept] = "ghost"
    refused(bp, "BP-MOD-012")


def test_two_concepts_never_name_the_same_entity():
    bp = example()
    mod(bp, "crm")["entities"]["contact"] = "lead"
    assert any("same entity" in i.message for i in errors(bp, code="BP-MOD-012"))


@pytest.mark.parametrize("components", [
    [],
    [{"component": "crm.core", "mode": "extends"}],
    [{"component": "crm.core", "mode": "implements"}, {"component": "core.item", "mode": "implements"}],
    [{"component": "core.item", "mode": "implements"}],
])
def test_a_concept_has_exactly_one_implementer_of_the_right_kind(components):
    bp = example()
    entity(bp, "lead")["components"] = components
    refused(bp, "BP-MOD-012")


def test_implementer_must_provide_the_concept_capability():
    refused(example(), "BP-MOD-012", ValidationContext(registry=registry(drop=("crm.lead",))))


@pytest.mark.parametrize("cap", ["core.customer.entities", "core.item.entities", "marketing.campaign"])
def test_shared_implementer_must_provide_the_shared_capability(cap):
    refused(example(), "BP-MOD-012", ValidationContext(registry=registry(drop=(cap,))))


def test_module_component_may_implement_a_shared_concept_only_when_no_owner_is_listed():
    bp = example()
    entity(bp, "customer")["components"] = [{"component": "crm.core", "mode": "implements"}]
    refused(bp, "BP-MOD-012", ValidationContext(registry=registry()))
    bp["components"] = [c for c in bp["components"] if c["id"] != "core.customer"]
    assert errors(bp, ValidationContext(registry=registry()), "BP-MOD-012") == []


def test_removing_marketing_needs_crm_campaign_rebound_in_the_same_change():
    bp = example()
    del bp["modules"]["marketing"]
    refused(bp, "BP-MOD-012")
    entity(bp, "campaign")["components"] = [{"component": "crm.core", "mode": "implements"}]
    assert errors(bp, code="BP-MOD-012") == []


# --- module roles (BP-MOD-013) ---
@pytest.mark.parametrize("key", ["crm", "projects", "manufacturing", "marketing"])
@pytest.mark.parametrize("group", ["manage", "work", "view"])
def test_ghost_module_role_is_refused(key, group):
    bp = example()
    mod(bp, key)["roles"][group] = ["ghost"]
    refused(bp, "BP-MOD-013")


@pytest.mark.parametrize("rid,ent", [("sales_rep", "opportunity"), ("sales_rep", "task"),
                                     ("owner", "bom"), ("owner", "campaign")])
def test_module_role_needs_read_on_required_concept_entities(rid, ent):
    bp = example()
    drop_perm(bp, rid, ent)
    refused(bp, "BP-MOD-013")


def test_a_permission_row_without_read_is_not_enough():
    bp = example()
    perm(bp, "sales_rep", "opportunity")["actions"] = ["create"]
    refused(bp, "BP-MOD-013")


# --- metrics (BP-MOD-014) ---
def test_unknown_module_metric_is_refused():
    bp = example()
    bp["reports"][0]["metrics"][0]["ref"] = "crm.made_up"
    refused(bp, "BP-MOD-014")


@pytest.mark.parametrize("key", ["crm", "projects", "manufacturing", "marketing"])
def test_module_metric_needs_the_module_on(key):
    bp = example()
    del bp["modules"][key]
    refused(bp, "BP-MOD-014")


def test_module_metric_is_refused_when_there_are_no_modules_at_all():
    bp = example()
    del bp["modules"]
    refused(bp, "BP-MOD-014")


def test_metric_vocabulary_matches_the_contract_doc():
    doc = (REPO / "contracts" / "blueprint-modules.md").read_text(encoding="utf-8")
    listed = set()
    for line in doc.splitlines():
        if line.startswith("Metrics: "):
            listed |= set(re.findall(r"`([a-z_]+\.[a-z_]+)`", line))
    assert listed == {f"{k}.{m}" for k, names in MODULE_METRICS.items() for m in names}


# --- CRM lists (BP-MOD-015) ---
@pytest.mark.parametrize("path", [("pipeline", "stages"), ("leadSources",), ("lostReasons",)])
def test_duplicate_crm_ids_are_refused(path):
    bp = example()
    seq = mod(bp, "crm")
    for p in path:
        seq = seq[p]
    seq.append(copy.deepcopy(seq[-1]))
    refused(bp, "BP-MOD-015")


@pytest.mark.parametrize("second", [10, 5])
def test_open_stage_probabilities_strictly_increase(second):
    bp = example()
    mod(bp, "crm")["pipeline"]["stages"][1]["probabilityPercent"] = second
    refused(bp, "BP-MOD-015")


# --- projects (BP-MOD-016) ---
@pytest.mark.parametrize("key", ["taskStatuses", "views"])
def test_duplicate_project_ids_are_refused(key):
    bp = example()
    mod(bp, "projects")[key].append(copy.deepcopy(mod(bp, "projects")[key][0]))
    refused(bp, "BP-MOD-016")


def _columns(bp):
    return mod(bp, "projects")["views"][0]["board"]["columns"]


def m_ghost_status(bp):
    _columns(bp)[0]["statuses"].append("ghost")


def m_status_in_two_columns(bp):
    _columns(bp)[1]["statuses"].append("to_do")


def m_status_in_no_column(bp):
    _columns(bp)[1]["statuses"].remove("client_review")


def m_ghost_view_role(bp):
    mod(bp, "projects")["views"][0]["visibleToRoles"].append("ghost")


def m_view_role_without_read(bp):
    drop_perm(bp, "sales_rep", "task")


def m_view_concept_unbound(bp):
    mod(bp, "projects")["views"][0]["concept"] = "activity_type"


@pytest.mark.parametrize("mutate", [m_ghost_status, m_status_in_two_columns, m_status_in_no_column,
                                    m_ghost_view_role, m_view_role_without_read, m_view_concept_unbound])
def test_project_board_and_view_rules(mutate):
    bp = example()
    mutate(bp)
    refused(bp, "BP-MOD-016")


# --- manufacturing (BP-MOD-017, 018) ---
def _extra_implementer(bp):
    bp["entities"].append({"id": "stock_move", "labels": {"ar": "حركة", "en": "Move"},
                           "fields": [field("note", "string")],
                           "components": [{"component": "manufacturing.core", "mode": "implements"}],
                           "provenance": copy.deepcopy(entity(bp, "bom")["provenance"])})


def test_no_entity_implements_the_manufacturing_component_outside_its_concepts():
    bp = example()
    _extra_implementer(bp)
    refused(bp, "BP-MOD-017")


def test_rigid_fields_stay_refused_after_a_concept_is_unbound():
    bp = example()
    del mod(bp, "manufacturing")["entities"]["routing"]
    entity(bp, "routing")["fields"].append(field("valuation_rate", "money"))
    refused(bp, "BP-MOD-001")
    refused(bp, "BP-MOD-017")


def test_subcontracting_needs_a_listed_purchase_order_component():
    ctx = ValidationContext(registry=registry(drop=("purchasing.purchase_order.entities",)))
    refused(example(), "BP-MOD-017", ctx)
    bp = example()
    bp["components"] = [c for c in bp["components"] if c["id"] != "purchasing.purchase_order"]
    refused(bp, "BP-MOD-017", ValidationContext(registry=registry()))


def test_subcontracting_needs_a_role_that_holds_submit():
    bp = example()
    perm(bp, "owner", "subcontracting_receipt")["actions"] = ["read", "create", "update"]
    refused(bp, "BP-MOD-017")
    mod(bp, "manufacturing")["subcontracting"]["enabled"] = False
    assert errors(bp, code="BP-MOD-017") == []


@pytest.mark.parametrize("tool", ["subcontracting_receipt.submit", "subcontracting_receipt.cancel",
                                  "subcontracting_receipt.transition"])
def test_no_assistant_submits_or_cancels_a_subcontracting_receipt(tool):
    bp = example()
    bp["assistants"] = [{"id": "helper", "tools": [{"tool": tool}]}]
    refused(bp, "BP-MOD-017")


@pytest.mark.parametrize("allowed", [[], ["ghost"], None])
def test_a_receipt_workflow_move_needs_blueprint_roles(allowed):
    bp = example()
    move = {"id": "post", "from": "a", "to": "b"}
    if allowed is not None:
        move["allowedRoles"] = allowed
    bp.setdefault("workflows", []).append({"id": "receipt_flow", "entity": "subcontracting_receipt", "transitions": [move]})
    refused(bp, "BP-MOD-017")


@pytest.mark.parametrize("source", ["interview", "imported", "something_new", None])
def test_model_drafted_manufacturing_module_is_refused(source):
    bp = example()
    mod(bp, "manufacturing")["provenance"] = {"source": source, "humanEdited": False} if source else {}
    refused(bp, "BP-MOD-018")


@pytest.mark.parametrize("prov", [{"source": "interview", "humanEdited": True},
                                  {"source": "manual", "humanEdited": False},
                                  {"source": "template", "humanEdited": False}])
def test_human_or_template_manufacturing_module_passes(prov):
    bp = example()
    mod(bp, "manufacturing")["provenance"] = prov
    assert errors(bp, code="BP-MOD-018") == []


# --- marketing (BP-MOD-019, 020, 006) ---
def test_marketing_needs_crm_on():
    bp = example()
    del bp["modules"]["crm"]
    refused(bp, "BP-MOD-019")


def test_campaign_entity_is_shared_with_crm():
    bp = example()
    mod(bp, "marketing")["entities"]["campaign"] = "lead"
    refused(bp, "BP-MOD-019")


def test_duplicate_segment_ids_are_refused():
    bp = example()
    mod(bp, "marketing")["segments"].append(copy.deepcopy(mod(bp, "marketing")["segments"][0]))
    refused(bp, "BP-MOD-019")


def test_segment_roles_resolve():
    bp = example()
    mod(bp, "marketing")["segments"][0]["visibleToRoles"] = ["ghost"]
    refused(bp, "BP-MOD-019")


@pytest.mark.parametrize("op", ["is_set", "is_not_set"])
def test_presence_filter_field_must_resolve(op):
    bp = example()
    mod(bp, "marketing")["segments"][1]["filters"] = [{"field": "engine_only", "op": op}]
    refused(bp, "BP-MOD-006")


@pytest.mark.parametrize("ent", ["campaign", "messaging_campaign", "email_campaign"])
@pytest.mark.parametrize("verb", ["create", "update", "send", "transition", "anything_else"])
def test_no_assistant_writes_or_sends_campaign_records(ent, verb):
    bp = example()
    bp["assistants"] = [{"id": "helper", "tools": [{"tool": f"{ent}.{verb}"}]}]
    refused(bp, "BP-MOD-020")


@pytest.mark.parametrize("verb", ["get", "list", "export"])
def test_assistants_may_read_campaign_records(verb):
    bp = example()
    bp["assistants"] = [{"id": "helper", "tools": [{"tool": f"campaign.{verb}"}]}]
    assert errors(bp, code="BP-MOD-020") == []


# --- email (BP-MOD-021, 022) ---
def test_item_entity_may_not_also_be_another_concept():
    bp = example()
    mod(bp, "manufacturing")["entities"]["item"] = "customer"
    refused(bp, "BP-MOD-021")


@pytest.mark.parametrize("components", [[], [{"component": "crm.core", "mode": "implements"}]])
def test_item_entity_must_implement_the_item_concept(components):
    bp = example()
    entity(bp, "item")["components"] = components
    refused(bp, "BP-MOD-021")


def test_item_implementer_must_provide_the_item_capability():
    refused(example(), "BP-MOD-021", ValidationContext(registry=registry(drop=("core.item.entities",))))


GOOD = {"text": "#111111", "surface": "#FFFFFF", "background": "#F3F4F6"}


@pytest.mark.parametrize("themes", [
    {"light": {**GOOD, "text": "#999999"}, "dark": GOOD},
    {"light": GOOD, "dark": {**GOOD, "text": "#F0F0F0"}},
    {"light": GOOD},
    {"light": GOOD, "dark": {"text": "#111111"}},
    {"light": GOOD, "dark": {**GOOD, "text": "red"}},
    {},
])
def test_fixed_block_contrast_refuses_low_missing_or_bad_colours(themes):
    assert fixed_block_contrast_failures(themes)


def test_fixed_block_contrast_passes_readable_colours():
    assert fixed_block_contrast_failures({"light": GOOD, "dark": GOOD}) == []


def test_unreadable_platform_colours_refuse_the_blueprint(monkeypatch):
    import validator.rules_module_cross as cross
    monkeypatch.setattr(cross, "_platform_themes", lambda: {"light": {**GOOD, "text": "#EEEEEE"}, "dark": GOOD})
    refused(example(), "BP-MOD-022")

    def boom():
        raise OSError("tokens gone")
    monkeypatch.setattr(cross, "_platform_themes", boom)
    refused(example(), "BP-MOD-022")


# --- fail closed on bad shapes ---
@pytest.mark.parametrize("key", ["crm", "projects", "manufacturing", "marketing"])
@pytest.mark.parametrize("junk", [{"entities": [1], "roles": "x"}, {"component": 5, "entities": {"item": ["a"]}}, None])
def test_malformed_module_never_raises(key, junk):
    bp = example()
    bp["modules"][key] = junk
    rep = validate(bp)
    assert not rep.ok
    assert "BP-INTERNAL-001" not in rep.codes()
