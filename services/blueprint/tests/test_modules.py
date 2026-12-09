"""Module validator rules (ADR-0079, contracts/blueprint-modules.md): each case mutates the valid modules example."""
import copy
import json

import pytest

from fixture_registry import REPO
from validator import validate
from validator.rules_modules import _DISPLAY_TYPES

EXAMPLE = REPO / "contracts" / "examples" / "blueprint-modules-minimal.json"
TRADING = REPO / "services" / "blueprint" / "fixtures" / "trading-distribution.blueprint.json"
MOD_CODES = {f"BP-MOD-{n:03d}" for n in range(1, 11)}


def example():
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


def entity(bp, ident):
    return next(e for e in bp["entities"] if e["id"] == ident)


def field(fid, ftype="decimal"):
    return {"id": fid, "type": ftype, "labels": {"ar": "حقل", "en": "Field"}}


def codes(bp):
    return validate(bp).codes() & MOD_CODES


def test_example_has_no_module_errors():
    assert codes(example()) == set()


def bind_child(bp, parent, child_id, fields, rel_id="lines"):
    """Add a child entity reached from `parent` through a child_table relation."""
    bp["entities"].append({"id": child_id, "kind": "child", "labels": {"ar": "بند", "en": "Line"},
                           "fields": fields, "provenance": copy.deepcopy(entity(bp, parent)["provenance"])})
    entity(bp, parent).setdefault("relations", []).append(
        {"id": rel_id, "target": child_id, "cardinality": "many", "kind": "child_table"})


# Engine rigid-zone fields (contracts/engine-rigid-fields.json): a Blueprint may not declare or override them.
def m_timesheet_billing_rate(bp):          # Timesheet Detail row field, declared inline on the timesheet
    entity(bp, "timesheet")["fields"].append(field("billing_rate", "money"))


def m_timesheet_base_costing_rate(bp):
    entity(bp, "timesheet")["fields"].append(field("base_costing_rate", "money"))


def m_timesheet_sales_invoice(bp):
    entity(bp, "timesheet")["fields"].append(field("sales_invoice", "string"))


def m_activity_type_rate(bp):
    bp["entities"].append({"id": "activity_type", "labels": {"ar": "نوع", "en": "Activity type"},
                           "fields": [field("activity_type_name", "string"), field("billing_rate", "money")],
                           "components": [{"component": "projects.core", "mode": "implements"}],
                           "provenance": copy.deepcopy(entity(bp, "timesheet")["provenance"])})
    bp["modules"]["projects"]["entities"]["activity_type"] = "activity_type"


def m_customer_tax_category(bp):
    entity(bp, "customer")["fields"].append(field("tax_category", "string"))


def m_customer_receivable_account(bp):     # Party Account row field
    entity(bp, "customer")["fields"].append(field("advance_account", "string"))


def m_project_cost_center(bp):
    entity(bp, "project")["fields"].append(field("cost_center", "string"))


def m_customer_parameter_override(bp):     # setting the engine field through component parameters
    entity(bp, "customer")["components"][0]["parameters"] = {"tax_withholding_category": "wht_default"}


def m_timesheet_line_child(bp):            # child_table rows of a bound entity are followed
    bind_child(bp, "timesheet", "timesheet_line", [field("hours", "decimal"), field("costing_amount", "money")])


def m_timesheet_line_nested_child(bp):     # and so are rows of those rows
    bind_child(bp, "timesheet", "timesheet_line", [field("hours", "decimal")])
    bind_child(bp, "timesheet_line", "timesheet_line_split", [field("base_billing_rate", "money")], "splits")


def m_timesheet_line_is_billable(bp):      # #396 review H1: the flag that picks lines for the sales invoice
    bind_child(bp, "timesheet", "timesheet_line", [field("hours", "decimal"), field("is_billable", "boolean")])


def m_timesheet_customer(bp):
    entity(bp, "timesheet")["fields"].append(field("customer", "link"))


def m_timesheet_currency(bp):
    entity(bp, "timesheet")["fields"].append(field("currency", "string"))


def m_timesheet_company(bp):
    entity(bp, "timesheet")["fields"].append(field("company", "string"))


def m_project_customer(bp):
    entity(bp, "project")["fields"].append(field("customer", "link"))


def m_timesheet_billing_hours(bp):         # item 5, 44: Timesheet Detail row field declared inline
    entity(bp, "timesheet")["fields"].append(field("billing_hours", "decimal"))


def m_timesheet_line_billing_hours(bp):    # item 44: and on a child_table row entity
    bind_child(bp, "timesheet", "timesheet_line", [field("billing_hours", "decimal")])


def m_project_sales_order(bp):
    entity(bp, "project")["fields"].append(field("sales_order", "link"))


def m_customer_accounts_child_table(bp):   # item 44: the relation id is the engine's `accounts` table field
    bind_child(bp, "customer", "customer_account", [field("note", "string")], rel_id="accounts")


@pytest.mark.parametrize("mutate", [m_timesheet_line_is_billable, m_timesheet_customer, m_timesheet_currency,
                                    m_timesheet_company, m_project_customer, m_timesheet_billing_hours,
                                    m_timesheet_line_billing_hours, m_project_sales_order])
def test_engine_billing_field_on_bound_entity_is_refused(mutate):
    bp = example()
    mutate(bp)
    assert "BP-MOD-001" in codes(bp)


def test_child_row_is_billable_error_points_at_the_child_field():
    bp = example()
    m_timesheet_line_is_billable(bp)
    i = next(k for k, e in enumerate(bp["entities"]) if e["id"] == "timesheet_line")
    assert f"/entities/{i}/fields/1/id" in [e.path for e in validate(bp).errors if e.code == "BP-MOD-001"]


@pytest.mark.parametrize("mutate", [m_timesheet_billing_rate, m_timesheet_base_costing_rate, m_timesheet_sales_invoice,
                                    m_activity_type_rate, m_customer_tax_category, m_customer_receivable_account,
                                    m_project_cost_center, m_customer_parameter_override, m_timesheet_line_child,
                                    m_timesheet_line_nested_child])
def test_engine_rigid_field_on_bound_entity_is_refused(mutate):
    bp = example()
    mutate(bp)
    assert "BP-MOD-001" in codes(bp)


def test_child_row_error_points_at_the_child_field():
    bp = example()
    m_timesheet_line_child(bp)
    i = next(k for k, e in enumerate(bp["entities"]) if e["id"] == "timesheet_line")
    assert f"/entities/{i}/fields/1/id" in [e.path for e in validate(bp).errors if e.code == "BP-MOD-001"]


# Custom fields with any name stay plain data (they never feed posting, valuation or tax), money-typed included.
@pytest.mark.parametrize("ent,fid,ftype", [
    ("customer", "relationship_owner", "string"), ("customer", "tax_id", "string"), ("customer", "rate_limit", "integer"),
    ("customer", "accountability", "string"), ("customer", "taxonomy", "string"), ("opportunity", "amount", "money"),
    ("opportunity", "deal_value", "money"), ("opportunity", "rated", "boolean"),
    ("crm_activity", "tax_template", "string"), ("opportunity", "posting_account", "string"),
    ("timesheet", "amount", "money"), ("timesheet", "billed_value", "money"), ("project", "budget_amount", "money"),
])
def test_custom_field_with_any_name_validates(ent, fid, ftype):
    bp = example()
    entity(bp, ent)["fields"].append(field(fid, ftype))
    assert codes(bp) == set()


def test_unbound_entity_may_carry_an_amount():
    bp = example()
    bp["entities"].append({"id": "expense_note", "labels": {"ar": "ملاحظة", "en": "Expense note"},
                           "fields": [field("amount", "money"), field("valuation_rate", "money")],
                           "provenance": copy.deepcopy(entity(bp, "timesheet")["provenance"])})
    assert "BP-MOD-001" not in codes(bp)


def test_reference_relation_is_not_followed():
    bp = example()
    bind_child(bp, "timesheet", "rate_card", [field("billing_rate", "money")])
    entity(bp, "timesheet")["relations"][-1]["kind"] = "reference"
    assert "BP-MOD-001" not in codes(bp)


# A Blueprint field never carries computation (schema): no formula, expression, fetch-from, depends-on or
# default expression, on any entity, bound or not.
@pytest.mark.parametrize("key,value", [
    ("formula", "qty * rate"), ("expression", "qty * rate"), ("fetch_from", "item.valuation_rate"),
    ("fetchFrom", "item.valuation_rate"), ("depends_on", "eval:doc.is_billable"), ("dependsOn", "is_billable"),
    ("default", "eval:doc.qty * doc.rate"), ("default", "=qty*rate"), ("default", " :Company"),
])
def test_field_computation_keys_are_refused(key, value):
    bp = example()
    f = entity(bp, "customer")["fields"][0]
    f[key] = value
    assert "BP-SCHEMA-001" in validate(bp).codes()


def test_literal_default_is_allowed():
    bp = example()
    entity(bp, "customer")["fields"].append(dict(field("credit_days", "integer"), default=30))
    entity(bp, "customer")["fields"].append(dict(field("segment", "string"), default="retail"))
    assert "BP-SCHEMA-001" not in validate(bp).codes()


def test_rigid_list_missing_fails_closed(monkeypatch):
    import validator.rules_modules as rm
    monkeypatch.setattr(rm, "load_rigid_fields", lambda ctx=None: None)
    assert "BP-MOD-001" in codes(example())


def _view(bp, kind):
    return next(v for v in bp["modules"]["projects"]["views"] if v["kind"] == kind)


@pytest.mark.parametrize("kind,key,value", [
    ("timeline", "startField", "subject"),      # a string field, not a date
    ("timeline", "endField", "no_such_field"),  # does not resolve
    ("calendar", "startField", "project"),      # a link field
])
def test_view_date_fields(kind, key, value):
    bp = example()
    _view(bp, kind)[kind][key] = value
    assert "BP-MOD-002" in codes(bp)


def test_billable_needs_listed_invoicing_component():
    bp = example()
    bp["modules"]["projects"]["timesheets"] = {"enabled": True, "billable": True, "invoicingComponent": "core.sales_invoice"}
    assert "BP-MOD-003" in codes(bp)
    bp["components"].append({"id": "core.sales_invoice", "versionRange": "^0.1.0"})
    assert "BP-MOD-003" not in {e.code for e in validate(bp).errors}


def test_invoicing_component_missing_from_known_registry_fails_closed():
    from validator.report import ValidationContext
    bp = example()
    bp["modules"]["projects"]["timesheets"] = {"enabled": True, "billable": True, "invoicingComponent": "core.sales_invoice"}
    bp["components"].append({"id": "core.sales_invoice", "versionRange": "^0.1.0"})
    errs = [e for e in validate(bp, ValidationContext(registry={})).errors if e.code == "BP-MOD-003"]
    assert errs and "not in the component registry" in errs[0].message


# Item 17 (#396 line-by-line review): billing, company, price, terms and commission selectors are rigid too.
# Names confirmed in the pinned erpnext doctype JSON (v15.124.5) on 2026-12-05.
@pytest.mark.parametrize("ent,fid", [
    ("project", "sales_order"), ("project", "company"), ("task", "company"),
    ("customer", "default_price_list"), ("customer", "payment_terms"), ("customer", "credit_limits"),
    ("customer", "default_commission_rate"), ("customer", "default_bank_account"),
    ("opportunity", "currency"), ("opportunity", "conversion_rate"), ("opportunity", "company"),
    ("timesheet", "billing_hours"),
])
def test_item_17_rigid_field_additions_are_refused(ent, fid):
    bp = example()
    entity(bp, ent)["fields"].append(field(fid, "string"))
    assert "BP-MOD-001" in codes(bp)


@pytest.mark.parametrize("name", ["billingHours", "Billing_Hours", "BILLINGHOURS"])
def test_rigid_names_match_in_any_case_style(name):
    bp = example()
    entity(bp, "timesheet")["fields"].append(field(name, "decimal"))
    assert "BP-MOD-001" in codes(bp)


# Item 44, 48: a relation id equal to a rigid field is refused on the bound entity and on its rows.
def test_child_table_relation_named_accounts_on_bound_customer_is_refused():
    bp = example()
    m_customer_accounts_child_table(bp)
    errs = [e for e in validate(bp).errors if e.code == "BP-MOD-001"]
    ci = next(k for k, e in enumerate(bp["entities"]) if e["id"] == "customer")
    assert any(e.path == f"/entities/{ci}/relations/0/id" for e in errs), [e.path for e in errs]


def test_reference_relation_named_like_a_rigid_field_is_refused_too():
    bp = example()
    entity(bp, "customer").setdefault("relations", []).append(
        {"id": "default_price_list", "target": "contact", "cardinality": "one", "kind": "reference"})
    assert "BP-MOD-001" in codes(bp)


def test_relation_id_on_a_row_entity_is_refused():
    bp = example()
    bind_child(bp, "timesheet", "timesheet_line", [field("hours", "decimal")])
    bind_child(bp, "timesheet_line", "timesheet_line_split", [field("hours", "decimal")], "base_billing_rate")
    assert "BP-MOD-001" in codes(bp)


def test_relation_with_a_custom_id_on_a_bound_entity_passes():
    bp = example()
    bind_child(bp, "customer", "customer_note", [field("note", "string")], rel_id="notes_list")
    assert "BP-MOD-001" not in codes(bp)


# Item 48: an entity that implements the module component is checked even with no named binding.
def test_unbound_entity_implementing_the_module_component_is_checked():
    bp = example()
    bp["entities"].append({"id": "project_extra", "labels": {"ar": "إضافة", "en": "Extra"},
                           "fields": [field("billing_rate", "money")],
                           "components": [{"component": "projects.core", "mode": "implements"}],
                           "provenance": copy.deepcopy(entity(bp, "timesheet")["provenance"])})
    assert "BP-MOD-001" in codes(bp)


def test_unbound_implementer_with_a_custom_field_passes():
    bp = example()
    bp["entities"].append({"id": "project_extra", "labels": {"ar": "إضافة", "en": "Extra"},
                           "fields": [field("site_notes", "string")],
                           "components": [{"component": "projects.core", "mode": "implements"}],
                           "provenance": copy.deepcopy(entity(bp, "timesheet")["provenance"])})
    assert "BP-MOD-001" not in codes(bp)


# Item 47: rigid_set fails closed on a malformed list.
@pytest.mark.parametrize("patch", [
    lambda d: d["recordTypes"]["Project"].update(fields=["customer"]),
    lambda d: d["recordTypes"]["Project"]["fields"].update(posting="customer"),
    lambda d: d["recordTypes"]["Project"]["fields"].update(posting=[1]),
    lambda d: d["recordTypes"]["Timesheet"]["rows"].update({"Timesheet Detail": ["billing_rate"]}),
    lambda d: d["recordTypes"]["Timesheet"].update(rows=["Timesheet Detail"]),
])
def test_rigid_set_returns_none_on_malformed_list(patch):
    import validator.rules_modules as rm
    data = json.loads(rm.RIGID_FIELDS_PATH.read_text(encoding="utf-8"))
    assert rm.rigid_set(data, "projects", "project") is not None
    patch(data)
    assert rm.rigid_set(data, "projects", "project") is None or rm.rigid_set(data, "projects", "timesheet") is None


def test_malformed_rigid_list_fails_closed(monkeypatch):
    import validator.rules_modules as rm
    data = json.loads(rm.RIGID_FIELDS_PATH.read_text(encoding="utf-8"))
    data["recordTypes"]["Project"]["fields"] = ["customer"]
    monkeypatch.setattr(rm, "load_rigid_fields", lambda ctx=None: data)
    assert "BP-MOD-001" in codes(example())


def test_rigid_list_path_follows_ctx_schema_path(tmp_path):
    import shutil
    from validator.report import ValidationContext
    import validator.rules_modules as rm
    rm._load.cache_clear()
    shutil.copy(REPO / "contracts" / "blueprint.schema.json", tmp_path / "blueprint.schema.json")
    ctx = ValidationContext(schema_path=tmp_path / "blueprint.schema.json")   # no engine-rigid-fields.json beside it
    assert rm.load_rigid_fields(ctx) is None
    assert "BP-MOD-001" in {e.code for e in validate(example(), ctx).errors}
    assert rm.load_rigid_fields(None) is not None


# Item 49, 36: BP-MOD-003 needs an invoicing capability and warns when no registry was supplied.
def _billable(bp, comp="core.sales_invoice"):
    bp["modules"]["projects"]["timesheets"] = {"enabled": True, "billable": True, "invoicingComponent": comp}
    bp["components"].append({"id": comp, "versionRange": "^0.1.0"})


def test_invoicing_component_not_checked_without_registry_warns():
    bp = example()
    _billable(bp)
    rep = validate(bp)
    assert [w.message for w in rep.warnings if w.code == "BP-MOD-003"] == ["invoicing component not checked: no registry"]
    assert not [e for e in rep.errors if e.code == "BP-MOD-003"]


def test_invoicing_component_must_provide_an_invoicing_capability():
    from validator.report import ValidationContext
    bp = example()
    _billable(bp, "core.customer")                      # rigid, but provides no invoicing capability
    reg = {"core.customer": [{"id": "core.customer", "version": "0.1.0", "kind": "rigid", "provides": [{"capability": "core.customer.entities"}]}]}
    errs = [e for e in validate(bp, ValidationContext(registry=reg)).errors if e.code == "BP-MOD-003"]
    assert errs and "invoicing capability" in errs[0].message
    reg["core.customer"][0]["provides"].append({"capability": "core.sales_invoice.entities"})
    assert not [e for e in validate(bp, ValidationContext(registry=reg)).errors if e.code == "BP-MOD-003"]


def test_invoicing_component_with_no_provides_is_refused():
    from validator.report import ValidationContext
    bp = example()
    _billable(bp)
    reg = {"core.sales_invoice": [{"id": "core.sales_invoice", "version": "0.1.0", "kind": "rigid"}]}
    assert "BP-MOD-003" in {e.code for e in validate(bp, ValidationContext(registry=reg)).errors}


# Manufacturing (#397 re-review): the engine's own valuation, costing, tax and ledger fields on item, BOM and every
# manufacturing-bound entity are refused; ordinary item master data is not.
@pytest.mark.parametrize("eid,fid", [
    ("item", "valuation_rate"), ("item", "valuation_method"), ("item", "item_tax_template"),  # Item Tax row
    ("item", "income_account"),                                                              # Item Default row
    ("bom", "rm_cost_as_per"), ("bom", "operating_cost"), ("bom", "rate"),                   # BOM Item row inline
    ("work_order", "total_operating_cost"), ("work_order", "wip_warehouse"), ("job_card", "hour_rate"),
    ("workstation", "hour_rate_electricity"), ("subcontracting_order", "service_cost_per_qty"),
    ("subcontracting_receipt", "expense_account"),
])
def test_engine_rigid_field_on_manufacturing_entity(eid, fid):
    bp = example()
    entity(bp, eid)["fields"].append(field(fid, "money"))
    assert "BP-MOD-001" in codes(bp)


# #397 review M4: stock-shaping and warehouse fields (read from the pinned v15.124.5 doctypes, 2026-11-27).
@pytest.mark.parametrize("eid,fid", [
    ("work_order", "skip_transfer"), ("work_order", "from_wip_warehouse"), ("work_order", "use_multi_level_bom"),
    ("bom", "transfer_material_against"), ("bom", "is_default"), ("bom", "currency"),
    ("subcontracting_order", "set_warehouse"), ("subcontracting_order", "supplier_warehouse"),
    ("subcontracting_receipt", "set_warehouse"), ("subcontracting_receipt", "supplier_warehouse"),
    ("subcontracting_receipt", "rejected_warehouse"), ("item", "standard_rate"),
])
def test_stock_shaping_engine_field_on_manufacturing_entity(eid, fid):
    bp = example()
    entity(bp, eid)["fields"].append(field(fid, "string"))
    assert "BP-MOD-001" in codes(bp)


def test_bom_line_child_rows_are_followed():
    """BOM lines are the real costing carrier: a child_table row entity of the bound BOM may not declare rate or amount."""
    bp = example()
    bind_child(bp, "bom", "bom_line", [field("component_item", "string"), field("qty"), field("rate", "money"),
                                       field("base_amount", "money")], "items")
    i = next(k for k, e in enumerate(bp["entities"]) if e["id"] == "bom_line")
    paths = {e.path for e in validate(bp).errors if e.code == "BP-MOD-001"}
    assert paths == {f"/entities/{i}/fields/2/id", f"/entities/{i}/fields/3/id"}


def test_bom_line_with_plain_fields_passes():
    bp = example()
    bind_child(bp, "bom", "bom_line", [field("component_item", "string"), field("qty"), field("scrap_note", "text")], "items")
    assert codes(bp) == set()


def test_trading_fixture_plus_manufacturing_validates():
    """The standard trading item keeps cost_price, selling_price and vat_rate (custom master data, never posting)."""
    mods = example()
    bp = json.loads(TRADING.read_text(encoding="utf-8"))
    mfg = copy.deepcopy(mods["modules"]["manufacturing"])
    mfg["warehouses"] = {"workInProgress": "wh_riyadh", "finishedGoods": "wh_jeddah"}
    bp["modules"] = {"manufacturing": mfg}
    bp["components"].append({"id": "manufacturing.core", "versionRange": "^0.1.0"})
    bp["entities"] += [copy.deepcopy(e) for e in mods["entities"] if e["id"] in set(mfg["entities"].values()) - {"item"}]
    assert {"cost_price", "selling_price", "vat_rate"} <= {f["id"] for f in entity(bp, "item")["fields"]}
    rep = validate(bp)
    assert not {e.code for e in rep.errors} & (MOD_CODES | {"BP-SCHEMA-001"}), [str(e) for e in rep.errors]


def _wh(bp):
    return bp["modules"]["manufacturing"]["warehouses"]


def _add_store(bp, ident, kind="warehouse"):
    bp["locations"].append({"id": ident, "kind": kind, "parent": "hq", "labels": {"ar": "مخزن", "en": "Store"}})


@pytest.mark.parametrize("update", [
    {"finishedGoods": "wip_store"},                 # WIP and finished goods are the same warehouse
    {"scrap": "wip_store"},                         # scrap equals WIP
    {"scrap": "fg_store"},                          # scrap equals finished goods
    {"workInProgress": "hq"},                       # a branch, not a warehouse
    {"scrap": "no_such_store"},                     # does not resolve
])
def test_manufacturing_warehouses(update):
    bp = example()
    _wh(bp).update(update)
    assert "BP-MOD-004" in codes(bp)


@pytest.mark.parametrize("connector", ["messaging.meta_business", "msg.telegram", "file.excel_upload"])
def test_marketing_messaging_needs_a_dsc022_connector(connector):
    """#398 review: channels.messaging.integration resolves to an integration on a DSC-022 connector id."""
    bp = example()
    ref = bp["modules"]["marketing"]["channels"]["messaging"]["integration"]
    next(i for i in bp["integrations"] if i["id"] == ref)["connector"] = connector
    assert "BP-MOD-005" in codes(bp)


def test_marketing_messaging_integration_must_resolve():
    bp = example()
    bp["modules"]["marketing"]["channels"]["messaging"]["integration"] = "no_such_integration"
    assert "BP-MOD-005" in codes(bp)


def test_distinct_scrap_warehouse_passes():
    bp = example()
    _add_store(bp, "scrap_store")
    _wh(bp)["scrap"] = "scrap_store"
    assert codes(bp) == set()


# Email (BPL-066): connector, templates, A/B tests and send windows.
def _mkt(bp):
    return bp["modules"]["marketing"]


def _email(bp):
    return _mkt(bp)["channels"]["email"]


def _ab(bp):
    return _mkt(bp)["abTests"][0]


def _variant(bp, locale="ar"):
    return next(v for v in _mkt(bp)["emailTemplates"][0]["variants"] if v["locale"] == locale)


@pytest.mark.parametrize("connector", ["msg.meta_whatsapp", "email.zeptomail", "smtp.generic"])
def test_email_channel_needs_a_dsc025_connector(connector):
    bp = example()
    next(i for i in bp["integrations"] if i["id"] == _email(bp)["integration"])["connector"] = connector
    assert codes(bp) == {"BP-MOD-007"}


@pytest.mark.parametrize("direction", ["in", None])
def test_email_integration_must_send_out(direction):
    """#412 line-by-line item 38: like BP-MOD-005, the email integration sends out (direction out or both)."""
    bp = example()
    it = next(i for i in bp["integrations"] if i["id"] == _email(bp)["integration"])
    if direction is None:
        it.pop("direction", None)
    else:
        it["direction"] = direction
    assert "BP-MOD-007" in codes(bp)


@pytest.mark.parametrize("block", [
    {"type": "product", "entity": "contact", "fields": ["name"]},     # not a catalogue entity
    {"type": "product", "entity": "item", "fields": ["no_such"]},     # field does not exist
    {"type": "product", "entity": "no_such_entity", "fields": ["name"]},
])
def test_saved_email_blocks_are_checked_like_inline_ones(block):
    """#412 line-by-line item 39: a saved emailBlocks entry gets the same BP-MOD-008 product block checks."""
    bp = example()
    _mkt(bp)["emailBlocks"][0]["block"] = block
    assert "BP-MOD-008" in codes(bp)


def test_email_integration_must_resolve():
    bp = example()
    _email(bp)["integration"] = "no_such_integration"
    assert codes(bp) == {"BP-MOD-007"}


def test_ab_variants_must_sum_to_100():
    bp = example()
    _ab(bp)["variants"][0]["sharePercent"] = 60
    assert codes(bp) == {"BP-MOD-009"}


@pytest.mark.parametrize("metric,tracking", [("clicks", {"opens": False, "clicks": False}), ("clicks", {})])
def test_ab_winner_metric_needs_its_tracking(metric, tracking):
    """Clicks only when click tracking is on; conversions always (opens is not a winner metric, Q-732)."""
    bp = example()
    _email(bp)["tracking"] = tracking
    _ab(bp)["winnerRule"]["metric"] = metric
    assert codes(bp) == {"BP-MOD-009"}


@pytest.mark.parametrize("metric,tracking", [("clicks", {"clicks": True}), ("conversions", {})])
def test_ab_winner_metric_with_its_tracking_passes(metric, tracking):
    bp = example()
    _email(bp)["tracking"] = tracking
    _ab(bp)["winnerRule"]["metric"] = metric
    assert codes(bp) == set()


def test_ab_template_must_resolve():
    bp = example()
    _ab(bp)["templateId"] = "no_such_template"
    assert codes(bp) == {"BP-MOD-009"}


def test_ab_content_variant_template_must_resolve():
    bp = example()
    ab = _ab(bp)
    ab["on"] = "content"
    del ab["templateId"]
    for v in ab["variants"]:
        del v["subject"]
        v["templateId"] = "monthly_offer"
    assert codes(bp) == set()
    ab["variants"][1]["templateId"] = "no_such_template"
    assert codes(bp) == {"BP-MOD-009"}


def test_saved_block_must_resolve_in_the_same_locale():
    bp = example()
    saved = next(b for b in _variant(bp)["blocks"] if b["type"] == "saved")
    saved["ref"] = "no_such_block"
    assert codes(bp) == {"BP-MOD-008"}
    bp = example()
    _variant(bp, "en")["blocks"].append({"id": "header", "type": "saved", "ref": "brand_header"})  # an ar block
    assert codes(bp) == {"BP-MOD-008"}


@pytest.mark.parametrize("edit", [lambda b: b.update(entity="no_such_entity"), lambda b: b.update(fields=["no_such_field"])])
def test_product_block_entity_and_fields_resolve(edit):
    bp = example()
    edit(next(b for b in _variant(bp)["blocks"] if b["type"] == "product"))
    assert codes(bp) == {"BP-MOD-008"}


@pytest.mark.parametrize("ent,fields", [("contact", ["full_name"]), ("customer", ["customer_name"]), ("lead", ["lead_name"])])
def test_product_block_refuses_non_catalogue_entities(ent, fields):
    """BPL-066 review M4: a product block shows catalogue records only (the entity bound to the `item` concept);
    a person's record would put one person's data into mail sent to many recipients."""
    bp = example()
    block = next(b for b in _variant(bp)["blocks"] if b["type"] == "product")
    block.update(entity=ent, fields=fields)
    assert codes(bp) == {"BP-MOD-008"}


@pytest.mark.parametrize("ftype", ["phone", "email"])
def test_product_block_refuses_contact_identifier_fields(ftype):
    bp = example()
    entity(bp, "item")["fields"].append(field("supplier_contact", ftype))
    next(b for b in _variant(bp)["blocks"] if b["type"] == "product")["fields"].append("supplier_contact")
    assert codes(bp) == {"BP-MOD-008"}


@pytest.mark.parametrize("ftype", ["link", "attachment"])
def test_product_block_refuses_link_and_attachment_fields(ftype):
    """#412 review M1: only plain display types go into a product block; a link names another record and an
    attachment is a file, neither is catalogue display data."""
    bp = example()
    entity(bp, "item")["fields"].append(field("extra", ftype))
    next(b for b in _variant(bp)["blocks"] if b["type"] == "product")["fields"].append("extra")
    assert "BP-MOD-008" in codes(bp)


def test_product_block_without_item_concept_is_refused():
    bp = example()
    del bp["modules"]["manufacturing"]["entities"]["item"]
    assert "BP-MOD-008" in codes(bp)


def test_template_variant_locale_must_be_in_meta_locales():
    """BPL-066 review item 9."""
    bp = example()
    variants = _mkt(bp)["emailTemplates"][0]["variants"]
    extra = copy.deepcopy(variants[1])
    extra["locale"] = "fr"
    variants.append(extra)
    assert "BP-MOD-008" in codes(bp)


def test_template_has_one_variant_per_locale():
    bp = example()
    variants = _mkt(bp)["emailTemplates"][0]["variants"]
    variants.append(copy.deepcopy(variants[0]))
    assert "BP-MOD-008" in codes(bp)


@pytest.mark.parametrize("window", [{"country": "SA", "from": "20:00", "to": "10:00"},
                                    {"country": "SA", "from": "10:00", "to": "10:00"}])
def test_send_window_runs_forward(window):
    bp = example()
    _email(bp)["sendWindows"] = [window]
    assert codes(bp) == {"BP-MOD-010"}


def test_send_window_one_per_country():
    bp = example()
    _email(bp)["sendWindows"].append(dict(_email(bp)["sendWindows"][0]))
    assert codes(bp) == {"BP-MOD-010"}


def test_template_without_unsubscribe_block_is_refused():
    """The schema refuses it; the validator report carries the schema error (fail closed)."""
    bp = example()
    del _variant(bp)["unsubscribe"]
    assert not validate(bp).ok


@pytest.mark.parametrize("flt", [
    {"field": "mobile", "op": "eq", "value": "+966500000000"},
    {"field": "mobile", "op": "in", "value": ["+966500000000"]},
    {"field": "mobile", "op": "neq", "value": "+966500000000"},
])
def test_segment_filter_on_identifier_field_allows_only_presence(flt):
    """#398 round-2 review M2: a literal value on a phone or email field would keep personal data in the Blueprint."""
    bp = example()
    bp["modules"]["marketing"]["segments"][0]["filters"][0] = flt
    assert "BP-MOD-006" in codes(bp)


@pytest.mark.parametrize("op", ["is_set", "is_not_set"])
def test_segment_filter_presence_on_identifier_field_passes(op):
    bp = example()
    bp["modules"]["marketing"]["segments"][0]["filters"][0] = {"field": "mobile", "op": op}
    assert "BP-MOD-006" not in codes(bp)


def test_segment_filter_literal_on_a_plain_field_passes():
    bp = example()
    bp["modules"]["marketing"]["segments"][1]["filters"][0] = {"field": "campaign", "op": "eq", "value": "spring"}
    assert "BP-MOD-006" not in codes(bp)


@pytest.mark.parametrize("flt", [
    {"field": "mobile", "op": "is_set", "value": "+966500000000"},
    {"field": "mobile", "op": "is_set", "value": ["+966500000000", "+966500000001"]},
    {"field": "mobile", "op": "is_not_set", "value": ["+9665000%05d" % n for n in range(20)]},
    {"field": "mobile", "op": "is_set", "value": ""},
    {"field": "campaign", "op": "eq"},
])
def test_segment_presence_ops_carry_no_value_and_other_ops_need_one(flt):
    """#398 round-2 fix-check M1: a value on is_set or is_not_set would keep personal data at rest in the Blueprint."""
    bp = example()
    bp["modules"]["marketing"]["segments"][0]["filters"][0] = flt
    assert "BP-SCHEMA-001" in validate(bp).codes()


# --- #398 line-by-line review (Eldon), items 15, 53, 56, 57 ---

def _messaging_integration(bp):
    ref = bp["modules"]["marketing"]["channels"]["messaging"]["integration"]
    return next(i for i in bp["integrations"] if i["id"] == ref)


def test_marketing_messaging_instagram_is_blocked_until_q724():
    """Item 3 and 9: msg.meta_instagram is out of x-messaging-connectors until DSC-022 Q-724 closes."""
    bp = example()
    _messaging_integration(bp)["connector"] = "msg.meta_instagram"
    assert "BP-MOD-005" in codes(bp)


def test_marketing_messaging_integration_must_send_out():
    """Items 15 and 56: an inbound-only integration cannot carry a marketing send."""
    bp = example()
    _messaging_integration(bp)["direction"] = "in"
    assert "BP-MOD-005" in codes(bp)


@pytest.mark.parametrize("direction", ["out", "both"])
def test_marketing_messaging_outbound_directions_pass(direction):
    bp = example()
    _messaging_integration(bp)["direction"] = direction
    assert "BP-MOD-005" not in codes(bp)


def test_marketing_messaging_enabled_without_integration_is_refused_by_the_rule_too():
    """Item 56: the rule does not lean on the schema step for a missing integration."""
    bp = example()
    del bp["modules"]["marketing"]["channels"]["messaging"]["integration"]
    assert "BP-MOD-005" in codes(bp)


def _seg(bp, i):
    return bp["modules"]["marketing"]["segments"][i]


PHONE = "+966500000000"


@pytest.mark.parametrize("name,edit", [
    ("crm module removed", lambda bp: bp["modules"].pop("crm")),
    ("audience concept unbound", lambda bp: bp["modules"]["crm"]["entities"].pop("contact")),
    ("audience entity missing", lambda bp: bp["modules"]["crm"]["entities"].__setitem__("contact", "no_such_entity")),
])
def test_bp_mod_006_fails_closed_when_the_audience_does_not_resolve(name, edit):
    """Items 53 and 57: an unresolved audience no longer skips the identifier check."""
    bp = example()
    _seg(bp, 0)["filters"][0] = {"field": "mobile", "op": "in", "value": [PHONE]}
    edit(bp)
    assert "BP-MOD-006" in codes(bp), name


def test_bp_mod_006_fails_closed_when_the_field_is_not_declared():
    bp = example()
    _seg(bp, 0)["filters"][0] = {"field": "mobile_no", "op": "eq", "value": "x1"}
    assert "BP-MOD-006" in codes(bp)


@pytest.mark.parametrize("field", ["no_such_relation.mobile", "campaign.no_such_field"])
def test_bp_mod_006_fails_closed_when_the_hop_does_not_resolve(field):
    bp = example()
    _seg(bp, 1)["filters"][0] = {"field": field, "op": "eq", "value": "x1"}
    assert "BP-MOD-006" in codes(bp)


def _lead_links_contact(bp, as_relation=False):
    lead = entity(bp, "lead")
    if as_relation:
        lead.setdefault("relations", []).append(
            {"id": "contact", "target": "contact", "cardinality": "one", "kind": "reference"})
    else:
        lead["fields"].append(dict(field("contact", "link"), target="contact"))


@pytest.mark.parametrize("as_relation", [False, True])
def test_bp_mod_006_follows_link_fields_and_relations(as_relation):
    """Item 57: contact.mobile through a link field (or a relation) is an identifier field one hop away."""
    bp = example()
    _lead_links_contact(bp, as_relation)
    _seg(bp, 1)["filters"][0] = {"field": "contact.mobile", "op": "eq", "value": "x1"}
    assert "BP-MOD-006" in codes(bp)


def test_bp_mod_006_link_field_with_a_missing_target_fails_closed():
    bp = example()
    entity(bp, "lead")["fields"].append(dict(field("contact", "link"), target="no_such_entity"))
    _seg(bp, 1)["filters"][0] = {"field": "contact.full_name", "op": "eq", "value": "x1"}
    assert "BP-MOD-006" in codes(bp)


def test_bp_mod_006_presence_on_an_identifier_one_hop_away_passes():
    bp = example()
    _lead_links_contact(bp)
    _seg(bp, 1)["filters"][0] = {"field": "contact.mobile", "op": "is_set"}
    assert "BP-MOD-006" not in codes(bp)


def test_bp_mod_006_plain_value_one_hop_away_passes():
    bp = example()
    _seg(bp, 1)["filters"][0] = {"field": "campaign.campaign_name", "op": "eq", "value": "spring_launch"}
    assert "BP-MOD-006" not in codes(bp)


@pytest.mark.parametrize("value", [
    PHONE, "966500000000", "+966 50 123 4567", "(050) 123-4567", "050.123.4567", "a@example.com",
    ["spring", PHONE], ["+9665000%05d" % n for n in range(20)],
])
def test_bp_mod_006_refuses_phone_or_email_literals_on_any_field(value):
    """Items 24 and 57: a phone- or email-shaped literal is refused whatever the field type (closes the string gap)."""
    bp = example()
    _seg(bp, 1)["filters"][0] = {"field": "lead_name", "op": "in" if isinstance(value, list) else "eq", "value": value}
    assert "BP-MOD-006" in codes(bp)


def test_bp_mod_006_refuses_a_long_whole_number_on_a_non_numeric_field():
    bp = example()
    _seg(bp, 1)["filters"][0] = {"field": "lead_name", "op": "eq", "value": 500000000}
    assert "BP-MOD-006" in codes(bp)


@pytest.mark.parametrize("ftype,value", [("money", 99999999), ("decimal", 12500000.5), ("integer", 1234567),
                                         ("decimal", 123456789.5)])
def test_bp_mod_006_numbers_on_numeric_fields_pass(ftype, value):
    """Real counts and amounts up to 8 whole digits, or with a fraction, stay allowed on numeric fields."""
    bp = example()
    entity(bp, "lead")["fields"].append(field("amount", ftype))
    _seg(bp, 1)["filters"][0] = {"field": "amount", "op": "gte", "value": value}
    assert "BP-MOD-006" not in codes(bp)


@pytest.mark.parametrize("ftype,value", [("money", 500000000), ("integer", 501234567), ("decimal", 971501234.0),
                                         ("integer", -501234567), ("money", 999999999)])
def test_bp_mod_006_nine_digit_whole_numbers_on_numeric_fields_are_phone_literals(ftype, value):
    """Fable finding on #398: a 9-digit whole number (a Gulf mobile without its country code, under the schema's 1e9
    cap) is refused even on a numeric field. Design choice: a segment threshold of 100 million or more as a whole
    number is not a real filter for a 10-100 staff company, so the numeric exemption stops at 8 whole digits."""
    bp = example()
    entity(bp, "lead")["fields"].append(field("amount", ftype))
    _seg(bp, 1)["filters"][0] = {"field": "amount", "op": "gte", "value": value}
    assert "BP-MOD-006" in codes(bp)


@pytest.mark.parametrize("value", [
    "٠٥٠١٢٣٤٥٦٧",  # Arabic-Indic 0501234567
    "+٩٦٦٥٠١٢٣٤٥٦٧",  # Arabic-Indic +966501234567
    "۰۵۰۱۲۳۴۵۶۷",  # Eastern Arabic-Indic 0501234567
    "٠٥٠ ١٢٣ ٤٥٦٧",  # Arabic-Indic with spaces
    "tel:+966501234567", "TEL:+966-50-123-4567", "tel:0501234567",
    "050/123/4567", "+966/50/123/4567", "05/12/2026",  # slash dates are not ISO, so they fail closed too
])
def test_bp_mod_006_refuses_arabic_digit_tel_prefixed_and_slash_separated_phones(value):
    """Fable finding on #398: Arabic-Indic and Eastern Arabic-Indic digits, a 'tel:' prefix and '/' separators do not
    hide a phone literal. Any Unicode decimal digit counts as its ASCII digit."""
    bp = example()
    _seg(bp, 1)["filters"][0] = {"field": "lead_name", "op": "eq", "value": value}
    assert "BP-MOD-006" in codes(bp)


@pytest.mark.parametrize("value", [
    "\u200f0501234567",  # right-to-left mark in front
    "050\u200e1234567",  # left-to-right mark inside
    "٠٥٠\u2013١٢٣\u2013٤٥٦٧",  # Arabic-Indic digits with en dashes
    "050\u20121234567", "050\u2014123\u20144567", "+966\u200f-50-123-4567",
    "\uff0b966501234567", "lead\uff20example.com", "lead\ufe6bexample.com", "966_50_123_4567",
    "\uff08966\uff09\uff10\uff15\uff10\uff0e123\uff0f4567", "966,50,123,4567", "966*50*123*4567",
])
def test_bp_mod_006_direction_marks_and_any_dash_do_not_hide_a_phone(value):
    """Eldon re-check on #398: Unicode format characters (Cf) are dropped and every dash (Pd) is a separator."""
    bp = example()
    _seg(bp, 1)["filters"][0] = {"field": "lead_name", "op": "eq", "value": value}
    assert "BP-MOD-006" in codes(bp)


@pytest.mark.parametrize("ftype,value", [
    ("date", "5512-34-56"), ("date", "0501-23-45"), ("date", "2026-13-01"), ("date", "2026-02-30"),
    ("date", "1066-05-12"), ("date", "2999-05-12"), ("datetime", "5512-34-56T09:30:00Z"),
    ("datetime", "2026-01-01T25:30:00Z"), ("string", "0501-23-4567"),
    ("string", "2026-01-01"), ("text", "1990-05-12"), ("integer", "2026-01-01"),
])
def test_bp_mod_006_date_exemption_needs_a_real_date_on_a_date_field(ftype, value):
    """#398 item 57 re-check: the ISO date exemption holds only on a date or datetime field and only for a real
    calendar date (strict YYYY-MM-DD, year 1900 to 2100, valid month and day, valid time and offset), so a phone
    number written in date shape is refused, and on any other field type a date-shaped literal is a phone literal."""
    bp = example()
    entity(bp, "lead")["fields"].append(field("created_on", ftype))
    _seg(bp, 1)["filters"][0] = {"field": "created_on", "op": "gt", "value": value}
    assert "BP-MOD-006" in codes(bp)


@pytest.mark.parametrize("value", ["spring", "2026", 1234567, True, ["spring", "summer"]])
def test_bp_mod_006_short_plain_literals_pass(value):
    bp = example()
    _seg(bp, 1)["filters"][0] = {"field": "lead_name", "op": "in" if isinstance(value, list) else "eq", "value": value}
    assert "BP-MOD-006" not in codes(bp)


def test_bp_mod_006_presence_on_an_undeclared_field_carries_no_data_and_passes():
    """Deliberate: a presence test has no value, so an engine field the Blueprint may not declare (BP-MOD-001) can
    still be tested for presence."""
    bp = example()
    _seg(bp, 1)["filters"][0] = {"field": "company", "op": "is_set"}
    assert "BP-MOD-006" not in codes(bp)


@pytest.mark.parametrize("ftype,value", [("date", "2026-01-01"), ("datetime", "2026-01-01T09:30:00Z"),
                                         ("datetime", "2026-01-01 09:30"),
                                         ("date", "2024-02-29"), ("date", "1900-01-01"), ("date", "2100-12-31"),
                                         ("datetime", "2026-12-05T23:59:59.5+03:00")])
def test_bp_mod_006_iso_dates_are_not_phone_numbers(ftype, value):
    """Advisor check on the line-by-line fix: removing separators must not turn an ISO date into a phone number."""
    bp = example()
    entity(bp, "lead")["fields"].append(field("created_on", ftype))
    _seg(bp, 1)["filters"][0] = {"field": "created_on", "op": "gt", "value": value}
    assert "BP-MOD-006" not in codes(bp)


@pytest.mark.parametrize("value", [
    "050−1234567", "050−123−4567",  # U+2212 minus sign (category Sm, not a dash)
    "050~1234567", "050:1234567", "050#1234567", "050;1234567", "050|1234567", "050=1234567", "050'1234567",
    "050・1234567", "050•1234567", "050·1234567", "050⋅1234567",  # middle dots and bullets
    "050 ext 1234567", "050 ext. 1234567", "0501234567 x", "phone 050 1234567", "+966 (0) 50 123 4567 ext",
    "1234567890123456", "+966 50 123 4567 0000", "+966501234567,+966501234568",  # no upper bound on digits
    "፩፪፫፬፭፮፯፰",  # Ethiopic digits (unicodedata digit but not decimal)
])
def test_bp_mod_006_any_non_digit_character_is_a_separator(value):
    """Eldon re-check on #398: a separator list cannot be complete, so every non-digit character is dropped and the
    digits are counted (fail closed)."""
    bp = example()
    _seg(bp, 1)["filters"][0] = {"field": "lead_name", "op": "eq", "value": value}
    assert "BP-MOD-006" in codes(bp)


@pytest.mark.parametrize("value", [
    "spring_launch", "Riyadh branch 2", "VIP 100", "ID 1234567", "A-1234-B", "1234567", "10 20 30 4",
    "Q4 2026", "", "+966",
])
def test_bp_mod_006_short_numbers_and_prose_with_few_digits_pass(value):
    """Strings with fewer than 8 digits are not phone-shaped and stay allowed."""
    bp = example()
    _seg(bp, 1)["filters"][0] = {"field": "lead_name", "op": "eq", "value": value}
    assert "BP-MOD-006" not in codes(bp)


def _add_product_field(bp, fld):
    entity(bp, "item")["fields"].append(fld)
    next(b for b in _variant(bp)["blocks"] if b["type"] == "product")["fields"].append(fld["id"])


def test_product_block_refuses_a_computed_field():
    """#412 re-check B1: a computed field (cost, margin) is internal; a campaign mails it to every recipient."""
    bp = example()
    _add_product_field(bp, {**field("margin"), "computed": {"function": "pricing.margin", "inputs": []}})
    assert codes(bp) == {"BP-MOD-008"}


def test_product_block_refuses_a_field_any_role_hides():
    """#412 re-check B1: a field some role may not see (selling price, credit limit) is not for every recipient."""
    bp = example()
    _add_product_field(bp, field("cost_price", "money"))
    bp["roles"][0]["permissions"].append({"entity": "item", "actions": ["read"], "hiddenFields": ["cost_price"]})
    assert codes(bp) == {"BP-MOD-008"}


def _readers(bp, *role_ids):
    """Give each named role read access to the item entity (the example's own roles keep theirs). Each new role is a
    copy of an example role, so it passes the schema (labels, function, scope, homeView, provenance)."""
    for rid in role_ids:
        role = copy.deepcopy(bp["roles"][0])
        role.update(id=rid, permissions=[{"entity": "item", "actions": ["read"]}])
        bp["roles"].append(role)


def _schema_clean(bp):
    """codes() keeps only module codes, so a schema error would pass unseen; the fixtures here must be valid."""
    assert "BP-SCHEMA-001" not in validate(bp).codes()


def test_readers_fixture_is_schema_valid():
    """#412 Opus Low: the reader roles pass the schema, so the positive cases below do not rest on an invalid Blueprint."""
    bp = example()
    _readers(bp, "viewer")
    _schema_clean(bp)


def test_product_block_refuses_a_field_restricted_by_visible_to_roles():
    """#412 round 5 Medium: visibleToRoles that leaves out a role with read access to the entity restricts the field."""
    bp = example()
    _add_product_field(bp, {**field("cost_price", "money"), "visibleToRoles": [bp["roles"][0]["id"]]})
    _readers(bp, "viewer")
    assert codes(bp) == {"BP-MOD-008"}


def test_product_block_refuses_a_restricted_field_in_a_saved_block_too():
    bp = example()
    entity(bp, "item")["fields"].append({**field("cost_price", "money"), "visibleToRoles": [bp["roles"][0]["id"]]})
    _readers(bp, "viewer")
    _mkt(bp)["emailBlocks"][0]["block"] = {"type": "product", "entity": "item", "fields": ["cost_price"]}
    assert "BP-MOD-008" in codes(bp)


def test_product_block_refuses_a_restricted_field_when_no_role_reads_the_entity():
    """Fail closed: a non-empty visibleToRoles with no role that can read the entity is still a restriction."""
    bp = example()
    for r in bp["roles"]:
        r["permissions"] = [p for p in r.get("permissions", []) if p.get("entity") != "item"]
    _add_product_field(bp, {**field("cost_price", "money"), "visibleToRoles": [bp["roles"][0]["id"]]})
    assert codes(bp) == {"BP-MOD-008"}


def test_product_block_allows_visible_to_roles_that_covers_every_reader_or_is_empty():
    bp = example()
    _readers(bp, "viewer")
    readers = [r["id"] for r in bp["roles"] if any(p.get("entity") == "item" and "read" in p.get("actions", []) for p in r.get("permissions", []))]
    _add_product_field(bp, {**field("shown", "money"), "visibleToRoles": readers})
    _add_product_field(bp, {**field("also_shown", "text"), "visibleToRoles": []})
    _schema_clean(bp)
    assert codes(bp) == set()


@pytest.mark.parametrize("ftype", sorted(_DISPLAY_TYPES))
def test_product_block_allows_each_plain_display_type(ftype):
    bp = example()
    _add_product_field(bp, field("shown", ftype))
    assert codes(bp) == set()


def test_product_block_refuses_an_unknown_field_type():
    bp = example()
    _add_product_field(bp, field("odd", "mystery"))
    assert codes(bp) == {"BP-MOD-008"}


def test_product_block_rule_prose_names_display_types_computed_and_hidden():
    """#412 re-check B2: schema rule text, README and module contract match the validator."""
    schema = (REPO / "contracts" / "blueprint.schema.json").read_text(encoding="utf-8")
    readme = (REPO / "services" / "blueprint" / "README.md").read_text(encoding="utf-8")
    assert "of a plain display type" in schema and "never a computed field or one hidden from any role" in schema
    assert "is not a plain display type" in readme and "or is hidden from any role" in readme
    assert "hiddenFields or visibleToRoles" in schema and "visibleToRoles" in readme


def test_invoicing_capability_comes_from_the_selected_version_only():
    """#396 round-3 review M1: another registry version can neither supply the capability nor cause a rejection."""
    from validator.report import ValidationContext
    bp = example()
    _billable(bp)                                        # selects ^0.1.0
    inv = "core.sales_invoice.entities"
    sel = {"id": "core.sales_invoice", "version": "0.1.0", "kind": "rigid", "provides": []}
    other = {"id": "core.sales_invoice", "version": "0.2.0", "kind": "rigid", "provides": [{"capability": inv}]}
    reg = {"core.sales_invoice": [sel, other]}
    assert "BP-MOD-003" in {e.code for e in validate(bp, ValidationContext(registry=reg)).errors}
    sel["provides"] = [{"capability": inv}]
    other.update(kind="flexible", provides=[])           # an out-of-range version with another kind is ignored
    assert "BP-MOD-003" not in {e.code for e in validate(bp, ValidationContext(registry=reg)).errors}


def _set_hidden(bp, role, entity_id, fields):
    perm = next(p for r in bp["roles"] if r["id"] == role for p in r["permissions"] if p["entity"] == entity_id)
    perm["hiddenFields"] = fields


@pytest.mark.parametrize("op,flt", [
    ("presence", {"field": "lead_name", "op": "is_set"}),
    ("value", {"field": "lead_name", "op": "eq", "value": "x1"}),
    ("link field", {"field": "campaign", "op": "is_not_set"}),
])
def test_bp_mod_006_refuses_a_filter_on_a_field_hidden_from_a_segment_role(op, flt):
    """Post-merge review of #398, finding 1: the member count is a membership oracle for a hidden field."""
    bp = example()
    _seg(bp, 1)["filters"] = [flt]
    _set_hidden(bp, "owner", "lead", [flt["field"]])
    assert "BP-MOD-006" in codes(bp)


def test_bp_mod_006_refuses_a_hidden_leaf_one_hop_away_and_a_hidden_link_field():
    bp = example()
    _set_hidden(bp, "owner", "campaign", ["campaign_name"])
    assert "BP-MOD-006" in codes(bp)            # segment 1 filters campaign.campaign_name
    bp = example()
    _seg(bp, 1)["filters"] = [{"field": "campaign.campaign_name", "op": "is_set"}]
    _set_hidden(bp, "owner", "lead", ["campaign"])
    assert "BP-MOD-006" in codes(bp)            # the link field is itself hidden


def test_bp_mod_006_a_field_hidden_from_a_role_outside_the_segment_passes():
    bp = example()
    _seg(bp, 1)["filters"] = [{"field": "lead_name", "op": "is_set"}]
    _set_hidden(bp, "sales_rep", "lead", ["lead_name"])
    assert "BP-MOD-006" not in codes(bp)


def test_bp_mod_006_presence_on_an_undeclared_engine_field_passes():
    """Presence on a field the Blueprint does not declare is not visibility-checked here (BPL-060 duty): it cannot
    be hidden, because hiddenFields may only name declared fields (BP-REF-001)."""
    bp = example()
    _seg(bp, 1)["filters"] = [{"field": "engine_only", "op": "is_set"}]
    assert "BP-MOD-006" not in codes(bp)         # presence on an undeclared engine field still passes
    _set_hidden(bp, "owner", "lead", ["engine_only"])
    assert "BP-REF-001" in validate(bp).codes()  # so the visibility check never sees a hidden undeclared field


@pytest.mark.parametrize("op", ["is_set", "eq"])
def test_bp_mod_006_refuses_a_computed_field(op):
    bp = example()
    flt = {"field": "lead_name", "op": op} if op == "is_set" else {"field": "lead_name", "op": op, "value": "x1"}
    _seg(bp, 1)["filters"] = [flt]
    field_def = next(f for f in entity(bp, "lead")["fields"] if f["id"] == "lead_name")
    field_def["computed"] = {"function": "crm.lead_score", "inputs": []}
    assert "BP-MOD-006" in codes(bp)


@pytest.mark.parametrize("vis,segment_roles,refused", [
    (["sales_rep"], ["owner"], True),                      # field not visible to the segment's role
    (["owner"], ["owner", "sales_rep"], True),             # lacks one of the segment's roles
    (["owner", "sales_rep"], ["owner", "sales_rep"], False),
    (["owner"], ["owner"], False),
])
def test_bp_mod_006_field_visible_to_roles_must_cover_the_segment_roles(vis, segment_roles, refused):
    bp = example()
    seg = _seg(bp, 1)
    seg["filters"] = [{"field": "lead_name", "op": "is_set"}]
    seg["visibleToRoles"] = segment_roles
    next(f for f in entity(bp, "lead")["fields"] if f["id"] == "lead_name")["visibleToRoles"] = vis
    assert ("BP-MOD-006" in codes(bp)) is refused


@pytest.mark.parametrize("where", ["fromName", "subject", "preheader"])  # the A/B subject is in the cases file
@pytest.mark.parametrize("bad", ["x\r\nBcc: a@b.co", "x\n", "x\ry", "a\u0000b", "a\tb", "a\u000bb", "a\u007fb",
                                 "a\u0085b", "a b", "a b"])
def test_email_header_bound_text_refuses_control_characters(where, bad):
    """Post-merge review of #398, finding 2 (line-by-line item 10): no control character in header-bound text:
    C0 (CR, LF, TAB, NUL), DEL, C1, U+2028 and U+2029, the connector-email params class."""
    errs = _email_schema_errors(where, bad)
    assert errs and any("marketing" in "/".join(map(str, e.absolute_path)) for e in errs)


@pytest.mark.parametrize("where", ["fromName", "subject", "preheader"])
@pytest.mark.parametrize("ok", ["عرض‌خاص", "‏عرض الصيف"])  # ZWNJ and RLM are legitimate in Arabic text
def test_email_header_bound_text_keeps_arabic_joiners_and_direction_marks(where, ok):
    assert not _email_schema_errors(where, ok)


def _email_schema_errors(where, text):
    from jsonschema import Draft202012Validator
    schema = json.loads((REPO / "contracts" / "blueprint.schema.json").read_text(encoding="utf-8"))
    bp = example()
    mkt = bp["modules"]["marketing"]
    if where == "fromName":
        mkt["channels"]["email"]["sender"]["fromName"]["en"] = text
    elif where in ("subject", "preheader"):
        mkt["emailTemplates"][0]["variants"][0][where] = text
    return list(Draft202012Validator(schema).iter_errors(bp))


def test_bp_mod_006_unresolved_audience_is_refused_for_a_presence_only_segment_too():
    bp = example()
    _seg(bp, 1)["filters"] = [{"field": "lead_name", "op": "is_set"}]
    bp["modules"]["crm"]["entities"].pop("lead")
    assert "BP-MOD-006" in codes(bp)


@pytest.mark.parametrize("op", ["is_set", "is_not_set"])
def test_bp_mod_006_refuses_a_presence_path_whose_hop_does_not_resolve(op):
    """Line-by-line items 15 and 20: a dotted path must hop through a declared relation or link field, for every op."""
    bp = example()
    _seg(bp, 1)["filters"] = [{"field": "nowhere.name", "op": op}]
    assert "BP-MOD-006" in codes(bp)
    _set_hidden(bp, "owner", "lead", ["nowhere"])           # hiding an undeclared field is itself refused
    assert "BP-REF-001" in validate(bp).codes()


def test_bp_mod_006_refuses_a_presence_path_through_an_undeclared_link_to_a_hidden_leaf():
    bp = example()
    _seg(bp, 1)["filters"] = [{"field": "customer.customer_name", "op": "is_set"}]
    _set_hidden(bp, "owner", "customer", ["customer_name"])
    assert "BP-MOD-006" in codes(bp)


@pytest.mark.parametrize("restrict", ["computed", "visibleToRoles"])
def test_bp_mod_006_refuses_a_dotted_path_whose_owner_is_not_a_link(restrict):
    bp = example()
    _seg(bp, 1)["filters"] = [{"field": "lead_name.x", "op": "is_set"}]
    fd = next(f for f in entity(bp, "lead")["fields"] if f["id"] == "lead_name")
    if restrict == "computed":
        fd["computed"] = {"function": "crm.lead_score", "inputs": []}
    else:
        fd["visibleToRoles"] = ["sales_rep"]
    assert "BP-MOD-006" in codes(bp)


def test_bp_mod_006_value_filter_with_an_unresolved_hop_gets_one_error():
    bp = example()
    _seg(bp, 1)["filters"] = [{"field": "nowhere.name", "op": "eq", "value": "x1"}]
    errs = [e for e in validate(bp).errors if e.code == "BP-MOD-006"]
    assert len(errs) == 1


def _drop_row(bp, role, entity_id):
    r = next(r for r in bp["roles"] if r["id"] == role)
    r["permissions"] = [p for p in r["permissions"] if p["entity"] != entity_id]


def test_bp_mod_006_refuses_a_segment_role_without_a_row_on_the_link_target():
    """sales_rep has no permission row on campaign, so it must not count leads by campaign name."""
    bp = example()
    _seg(bp, 1)["visibleToRoles"] = ["owner", "sales_rep"]
    assert "BP-MOD-006" in codes(bp)                 # segment 1 filters campaign.campaign_name
    _seg(bp, 1)["filters"] = [{"field": "lead_name", "op": "is_set"}]
    assert "BP-MOD-006" not in codes(bp)             # sales_rep reads lead


def test_bp_mod_006_refuses_a_segment_role_without_a_row_on_the_audience_entity():
    bp = example()
    _seg(bp, 1)["filters"] = [{"field": "lead_name", "op": "is_set"}]
    _seg(bp, 1)["visibleToRoles"] = ["owner", "sales_rep"]
    _drop_row(bp, "sales_rep", "lead")
    assert "BP-MOD-006" in codes(bp)


def test_bp_mod_006_refuses_an_unknown_role_in_the_segment():
    bp = example()
    _seg(bp, 1)["visibleToRoles"] = ["owner", "ghost_role"]
    assert "BP-MOD-006" in codes(bp)                 # holds no permission row on the audience entity


def test_bp_mod_006_reference_relation_target_needs_a_row_child_table_follows_the_parent():
    bp = example()
    _seg(bp, 1)["visibleToRoles"] = ["owner", "sales_rep"]
    _seg(bp, 1)["filters"] = [{"field": "camp_ref.campaign_name", "op": "is_set"}]
    entity(bp, "lead").setdefault("relations", []).append(
        {"id": "camp_ref", "target": "campaign", "cardinality": "one", "kind": "reference"})
    assert "BP-MOD-006" in codes(bp)                 # sales_rep has no row on campaign
    bp = example()
    _seg(bp, 1)["visibleToRoles"] = ["owner", "sales_rep"]
    _seg(bp, 1)["filters"] = [{"field": "lines.qty", "op": "is_set"}]
    bind_child(bp, "lead", "lead_line", [field("qty")])
    assert "BP-MOD-006" not in codes(bp)             # child rows follow the lead row (UNVERIFIED at runtime)


def test_bp_mod_006_child_table_relation_to_a_master_entity_needs_a_row():
    """Line-by-line item 15 recheck: a child_table relation whose target is not of kind child follows no parent row."""
    bp = example()
    _seg(bp, 1)["visibleToRoles"] = ["owner", "sales_rep"]
    _seg(bp, 1)["filters"] = [{"field": "camp_ct.campaign_name", "op": "is_set"}]
    entity(bp, "lead").setdefault("relations", []).append(
        {"id": "camp_ct", "target": "campaign", "cardinality": "many", "kind": "child_table"})
    assert "BP-MOD-006" in codes(bp)                 # sales_rep has no row on campaign


@pytest.mark.parametrize("as_relation", [False, True])
def test_bp_mod_006_link_or_reference_to_a_child_of_another_parent_needs_a_row(as_relation):
    """Line-by-line item 15 recheck: a child entity reached other than by a child_table relation of the audience
    entity follows no parent row; the parent here is campaign, not the audience entity."""
    bp = example()
    bind_child(bp, "campaign", "campaign_line", [field("qty")])
    _seg(bp, 1)["visibleToRoles"] = ["owner", "sales_rep"]
    _seg(bp, 1)["filters"] = [{"field": "camp_line.qty", "op": "is_set"}]
    lead = entity(bp, "lead")
    if as_relation:
        lead.setdefault("relations", []).append(
            {"id": "camp_line", "target": "campaign_line", "cardinality": "one", "kind": "reference"})
    else:
        lead["fields"].append({"id": "camp_line", "type": "link", "target": "campaign_line",
                               "labels": {"ar": "بند", "en": "Line"}})
    assert "BP-MOD-006" in codes(bp)                 # sales_rep has no row on campaign or campaign_line


@pytest.mark.parametrize("restrict", ["hidden", "visibleToRoles"])
def test_bp_mod_006_link_field_sharing_a_relation_id_is_still_judged(restrict):
    """Line-by-line item 15 recheck: a relation and a link field with the same id; the link field is still judged."""
    bp = example()
    _seg(bp, 1)["filters"] = [{"field": "campaign.campaign_name", "op": "is_set"}]
    entity(bp, "lead").setdefault("relations", []).append(
        {"id": "campaign", "target": "campaign", "cardinality": "one", "kind": "reference"})
    assert "BP-MOD-006" not in codes(bp)
    if restrict == "hidden":
        _set_hidden(bp, "owner", "lead", ["campaign"])
    else:
        next(f for f in entity(bp, "lead")["fields"] if f["id"] == "campaign")["visibleToRoles"] = ["sales_rep"]
    assert "BP-MOD-006" in codes(bp)


@pytest.mark.parametrize("flt", [{"field": "camp_ref", "op": "is_set"},
                                 {"field": "camp_ref", "op": "eq", "value": "camp_0001"}])
def test_bp_mod_006_bare_relation_id_needs_a_row_on_its_target(flt):
    """#616 review Low 4 (#643 line-by-line item 1): a filter on a bare relation id shows which members have a record
    in the relation's target, so every segment role needs a permission row there."""
    bp = example()
    _seg(bp, 1)["filters"] = [flt]
    entity(bp, "lead").setdefault("relations", []).append(
        {"id": "camp_ref", "target": "campaign", "cardinality": "one", "kind": "reference"})
    assert "BP-MOD-006" not in codes(bp)             # owner has a row on campaign
    _seg(bp, 1)["visibleToRoles"] = ["owner", "sales_rep"]
    assert "BP-MOD-006" in codes(bp)                 # sales_rep has no row on campaign


def test_bp_mod_006_bare_child_table_relation_follows_the_parent_row():
    bp = example()
    _seg(bp, 1)["visibleToRoles"] = ["owner", "sales_rep"]
    _seg(bp, 1)["filters"] = [{"field": "lines", "op": "is_set"}]
    bind_child(bp, "lead", "lead_line", [field("qty")])
    assert "BP-MOD-006" not in codes(bp)


def test_bp_mod_006_bare_relation_to_a_missing_entity_is_refused():
    bp = example()
    _seg(bp, 1)["filters"] = [{"field": "ghost", "op": "is_set"}]
    entity(bp, "lead").setdefault("relations", []).append(
        {"id": "ghost", "target": "no_such_entity", "cardinality": "one", "kind": "reference"})
    assert "BP-MOD-006" in codes(bp)


def test_bp_mod_006_shared_id_with_different_targets_checks_both_rows():
    """#616 review Low 5 remainder (#643 line-by-line item 2): a relation and a link field share an id but point at
    different entities; every segment role needs a row on both targets."""
    bp = example()
    _seg(bp, 1)["visibleToRoles"] = ["owner", "sales_rep"]
    _seg(bp, 1)["filters"] = [{"field": "campaign.customer_name", "op": "is_set"}]
    entity(bp, "lead").setdefault("relations", []).append(
        {"id": "campaign", "target": "customer", "cardinality": "one", "kind": "reference"})
    assert "BP-MOD-006" in codes(bp)                 # sales_rep reads customer, not the link's target campaign
    _seg(bp, 1)["visibleToRoles"] = ["owner"]
    assert "BP-MOD-006" not in codes(bp)             # owner has rows on both


def test_bp_mod_006_empty_segment_roles_skip_the_role_checks():
    """Line-by-line item 16: with visibleToRoles [] there is no reader at the segment; a restricted field still fails closed."""
    bp = example()
    _seg(bp, 1)["visibleToRoles"] = []
    _set_hidden(bp, "owner", "lead", ["lead_name"])
    _seg(bp, 1)["filters"] = [{"field": "lead_name", "op": "is_set"}]
    assert "BP-MOD-006" not in codes(bp)
