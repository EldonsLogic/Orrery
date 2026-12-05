"""Module validator rules (ADR-0079, contracts/blueprint-modules.md): each case mutates the valid modules example."""
import copy
import json

import pytest

from fixture_registry import REPO
from validator import validate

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
    reg = {"core.customer": [{"id": "core.customer", "kind": "rigid", "provides": [{"capability": "core.customer.entities"}]}]}
    errs = [e for e in validate(bp, ValidationContext(registry=reg)).errors if e.code == "BP-MOD-003"]
    assert errs and "invoicing capability" in errs[0].message
    reg["core.customer"][0]["provides"].append({"capability": "core.sales_invoice.entities"})
    assert not [e for e in validate(bp, ValidationContext(registry=reg)).errors if e.code == "BP-MOD-003"]


def test_invoicing_component_with_no_provides_is_refused():
    from validator.report import ValidationContext
    bp = example()
    _billable(bp)
    reg = {"core.sales_invoice": [{"id": "core.sales_invoice", "kind": "rigid"}]}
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


def test_email_integration_must_resolve():
    bp = example()
    _email(bp)["integration"] = "no_such_integration"
    assert codes(bp) == {"BP-MOD-007"}


def test_ab_variants_must_sum_to_100():
    bp = example()
    _ab(bp)["variants"][0]["sharePercent"] = 60
    assert codes(bp) == {"BP-MOD-009"}


@pytest.mark.parametrize("metric,tracking", [("opens", {"opens": False, "clicks": True}),
                                             ("opens", {}), ("clicks", {"opens": True, "clicks": False})])
def test_ab_winner_metric_needs_its_tracking(metric, tracking):
    """Opens only when open tracking is on; clicks only when click tracking is on; conversions always."""
    bp = example()
    _email(bp)["tracking"] = tracking
    _ab(bp)["winnerRule"]["metric"] = metric
    assert codes(bp) == {"BP-MOD-009"}


@pytest.mark.parametrize("metric,tracking", [("opens", {"opens": True}), ("conversions", {})])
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
