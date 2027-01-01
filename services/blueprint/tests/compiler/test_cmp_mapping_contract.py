"""The compiler checks rules 9 and 10 of the mapping contract, and its consent section, for every module
(contracts/engine-mapping.md; BPL-047): the consent flag, the records that send data out, and the writer of a setting.
Every case runs for sandbox and for production, with a control that the same mapping passes without the change."""
import copy
import json

import pytest

import cmp_helpers as H
import module_samples as M
from compiler import compile_blueprint
from compiler.components import resolve_components
from compiler.mapping import check_mapping
from compiler.writers import BILLING_SETTINGS

ENVIRONMENTS = ("sandbox", "production")
RIGID_LIST = json.loads((H.REPO / "contracts" / "engine-rigid-fields.json").read_text(encoding="utf-8"))
SENDS = ["Email Account", "Email Domain", "Email Queue", "Email Queue Recipient", "Email Group", "Email Group Member",
         "Email Unsubscribe", "Newsletter", "Newsletter Email Group", "Email Campaign", "Email Digest",
         "Document Follow", "Notification Log", "Slack Webhook URL", "SMS Settings", "SMS Center",
         "Push Notification Settings", "Google Settings", "Google Calendar", "Google Contacts", "Google Drive",
         "Dropbox Settings", "S3 Backup Settings", "Connected App", "Token Cache", "User Invitation",
         "Workflow Action", "Energy Point Log", "Personal Data Download Request", "Personal Data Deletion Request",
         "Process Statement Of Accounts", "Payment Request", "Request for Quotation", "Appointment",
         "Supplier Scorecard", "Daily Work Summary", "Daily Work Summary Group"]


def _registry(environment, change=None):
    mans = [H.certify(m) if environment == "production" else m for m in M.manifests()]
    if change:
        change({m["id"]: m for m in mans})
    return H.registry(mans)


def _modules(environment, change=None):
    """The modules example, its mapping (verified for production) and one change of either."""
    bp, mp = M._example(), M.mapping()
    if environment == "production":
        mp["status"], mp["engine"]["versionSet"] = "verified", bp["meta"]["engineTarget"]["versionSet"]
    if change:
        change(bp, mp)
    return bp, mp


def _sale(environment, change=None):
    bp, reg, mp = H.production_inputs()
    if environment == "sandbox":
        reg, mp = H.registry(), H.mapping()
    if change:
        change(bp, mp)
    return bp, reg, mp


def _issues(bp, reg, mp, environment):
    """Of the gate, and of the whole compile, which has to refuse for the same reasons."""
    found = check_mapping(copy.deepcopy(mp), bp, resolve_components(bp, reg, environment)[0], environment)
    made = compile_blueprint(bp, reg, mp, environment=environment, artifact_schemas=["0.3.0", "0.4.0", "0.5.0"],
                             adapter_features={"splitLinkCycles": True})
    assert made.ok == (not found), [str(i) for i in made.errors]
    assert {(i.code, i.path) for i in found} <= {(i.code, i.path) for i in made.errors}
    return _second_check(found)


def _second_check(found):
    """Without the first check, the list of allowed names, which test_cmp_allowed_names.py tests."""
    return [(i.code, i.path) for i in found if i.code != "CMP-MAP-014"]


def _entry(mp, name):
    return next(e for e in mp["entities"] if e["blueprintEntity"] == name)


def _index(mp, name):
    return [e["blueprintEntity"] for e in mp["entities"]].index(name)


def _setting(path, set_by, *targets):
    return {"setting": path, "setBy": set_by, "notes": "A setting of the test.",
            "engineTargets": [{"engineDocType": r, "engineField": f} for r, f in targets]}


@pytest.mark.parametrize("environment", ENVIRONMENTS)
def test_the_examples_pass_unchanged(environment):
    bp, mp = _modules(environment)
    assert _issues(bp, _registry(environment), mp, environment) == []
    assert _issues(*_sale(environment), environment) == []


# --- consent (engine-mapping.md, Marketing audience and consent) ----------------------------------------------------

@pytest.mark.parametrize("environment", ENVIRONMENTS)
@pytest.mark.parametrize("entity", ["lead", "contact", "customer", "opportunity", "project", "item"])
def test_the_consent_flag_is_no_target_of_a_field(environment, entity):
    bp, mp = _modules(environment, lambda bp, mp: _entry(mp, entity)["fields"][0].update(engineField="unsubscribed"))
    assert _issues(bp, _registry(environment), mp, environment) == [
        ("CMP-MAP-009", f"/entities/{_index(mp, entity)}/fields/0")]


@pytest.mark.parametrize("environment", ENVIRONMENTS)
@pytest.mark.parametrize("via", [{"engineField": "unsubscribed", "key": {}},
                                 {"engineField": "description", "key": {"unsubscribed": "name"}}], ids=["field", "key"])
@pytest.mark.parametrize("record", ["Lead", "Contact", "Employee"])
def test_the_consent_flag_is_no_target_of_a_via(environment, record, via):
    def change(bp, mp):
        _entry(mp, "sales_order")["fields"][0].update(engineField=None, via={"engineDocType": record, **via})
    bp, reg, mp = _sale(environment, change)
    assert _issues(bp, reg, mp, environment) == [("CMP-MAP-009", f"/entities/{_index(mp, 'sales_order')}/fields/0")]


@pytest.mark.parametrize("environment", ENVIRONMENTS)
@pytest.mark.parametrize("where", ["fieldTargets", "fixedValues"])
def test_the_consent_flag_is_no_target_of_an_activity_record(environment, where):
    def change(bp, mp):
        record = _entry(mp, "crm_activity")["engineRecords"][0]
        if where == "fixedValues":
            record["fixedValues"] = {"unsubscribed": "0"}
        else:
            record["fieldTargets"][next(iter(record["fieldTargets"]))] = "unsubscribed"
    bp, mp = _modules(environment, change)
    assert set(_issues(bp, _registry(environment), mp, environment)) == {
        ("CMP-MAP-009", f"/entities/{_index(mp, 'crm_activity')}/engineRecords/0")}


@pytest.mark.parametrize("environment", ENVIRONMENTS)
@pytest.mark.parametrize("set_by, path", [("adapter", "projects.taskStatuses"), ("certified_component", "crm.lostReasons"),
                                          ("certified_component", "manufacturing.bom.multiLevel")])
@pytest.mark.parametrize("record", ["Lead", "Contact"])
def test_the_consent_flag_is_no_target_of_a_setting(environment, set_by, path, record):
    bp, mp = _modules(environment, lambda bp, mp: mp["moduleSettings"].append(
        _setting(path, set_by, (record, "unsubscribed"))))
    n = len(mp["moduleSettings"]) - 1
    assert _issues(bp, _registry(environment), mp, environment) == [("CMP-MAP-011", f"/moduleSettings/{n}/engineTargets/0")]


def test_the_consent_refusal_says_what_to_do():
    bp, mp = _modules("sandbox", lambda bp, mp: _entry(mp, "lead")["fields"][0].update(engineField="unsubscribed"))
    message, = [i.message for i in check_mapping(mp, bp, resolve_components(bp, _registry("sandbox"), "sandbox")[0], "sandbox")]
    assert "consent flag" in message and message.endswith(
        "list the field under unmapped; the adapter writes this flag from the platform's consent records")


# --- rule 10: the records that send data out ------------------------------------------------------------------------

def test_the_records_that_send_data_out_are_in_the_list():
    assert RIGID_LIST["engineConfigRecords"][35:35 + len(SENDS)] == SENDS
    assert len(set(RIGID_LIST["engineConfigRecords"])) == len(RIGID_LIST["engineConfigRecords"])


@pytest.mark.parametrize("environment", ENVIRONMENTS)
@pytest.mark.parametrize("record", SENDS)
def test_a_record_that_sends_data_out_is_no_record_of_an_entry(environment, record):
    def change(bp, mp):
        _entry(mp, "customer").update(engineDocType=record)
    bp, reg, mp = _sale(environment, change)
    found = _issues(bp, reg, mp, environment)
    at = f"/entities/{_index(mp, 'customer')}"
    assert ("CMP-MAP-009", at) in found and ("CMP-MAP-009", at + "/fields/0") in found


@pytest.mark.parametrize("environment", ENVIRONMENTS)
@pytest.mark.parametrize("record", SENDS)
def test_a_record_that_sends_data_out_is_no_target_of_a_via_a_setting_or_an_operation(environment, record):
    def change(bp, mp):
        _entry(mp, "sales_order")["fields"][0].update(
            engineField=None, via={"engineDocType": record, "engineField": "description", "key": {}})
        mp["operations"][0]["engineMethod"] = f"insert a draft {record} through the document API"
    bp, reg, mp = _sale(environment, change)
    found = _issues(bp, reg, mp, environment)
    assert ("CMP-MAP-009", f"/entities/{_index(mp, 'sales_order')}/fields/0") in found
    assert ("CMP-MAP-009", "/operations/0/engineMethod") in found
    bp, mp = _modules(environment, lambda bp, mp: mp["moduleSettings"].append(
        _setting("manufacturing.bom.multiLevel", "certified_component", (record, "description"))))
    n = len(mp["moduleSettings"]) - 1
    assert _issues(bp, _registry(environment), mp, environment) == [("CMP-MAP-011", f"/moduleSettings/{n}/engineTargets/0")]


# --- rule 9: the writer that a setting names ------------------------------------------------------------------------

def _writer(environment, setting, change_bp=None, change_reg=None):
    def change(bp, mp):
        mp["moduleSettings"].append(setting)
        if change_bp:
            change_bp(bp)
    bp, mp = _modules(environment, change)
    n = len(mp["moduleSettings"]) - 1
    return [(c, p.replace(f"/moduleSettings/{n}", "")) for c, p in
            _issues(bp, _registry(environment, change_reg), mp, environment)]


def _hot(cid):
    return lambda by_id: by_id[cid]["certification"].update(touchesLedgerOrTax=True)


@pytest.mark.parametrize("environment", ENVIRONMENTS)
@pytest.mark.parametrize("path, target, component", [
    ("crm.lostReasons", ("Opportunity", "currency"), "crm.core"),
    ("projects.taskStatuses", ("Project", "cost_center"), "projects.core"),
    ("marketing.channels", ("Customer", "payment_terms"), "marketing.core"),
    ("projects.taskStatuses", ("Projects Settings", "ignore_user_time_overlap"), "projects.core"),
], ids=["crm", "projects", "marketing", "record_not_in_the_list"])
def test_a_rigid_field_needs_a_writer_certified_for_ledger_or_tax(environment, path, target, component):
    setting = _setting(path, "certified_component", target)
    assert _writer(environment, setting) == [("CMP-MAP-011", "/setBy")]
    assert _writer(environment, setting, change_reg=_hot(component)) == []


@pytest.mark.parametrize("environment", ENVIRONMENTS)
def test_a_manufacturing_setting_needs_the_component_that_the_contract_names(environment):
    """Its certificate is not asked for ledger or tax: every manufacturing step asks for the team review anyway (9.5)."""
    bp, mp = _modules(environment)
    reg = _registry(environment, lambda by_id: by_id["manufacturing.core"]["certification"].update(touchesLedgerOrTax=False))
    resolved = dict(resolve_components(bp, reg, environment)[0])
    codes = lambda: {i.code for i in check_mapping(mp, bp, resolved, environment)}  # noqa: E731
    assert "CMP-MAP-011" not in codes()
    del resolved["manufacturing.core"]
    assert "CMP-MAP-011" in codes()


@pytest.mark.parametrize("environment", ENVIRONMENTS)
def test_a_setting_on_a_field_that_is_not_rigid_needs_the_named_component_only(environment):
    setting = _setting("crm.lostReasons", "certified_component", ("Opportunity", "order_lost_reason"))
    assert _writer(environment, setting) == []


@pytest.mark.parametrize("change", ["not_listed", "not_in_the_registry"])
def test_the_writer_is_in_the_component_list_and_the_registry(change):
    bp, mp = _modules("sandbox", lambda bp, mp: mp["moduleSettings"].append(
        _setting("crm.lostReasons", "certified_component", ("Opportunity", "order_lost_reason"))))
    resolved = dict(resolve_components(bp, _registry("sandbox"), "sandbox")[0])
    if change == "not_listed":
        bp["components"] = [c for c in bp["components"] if c["id"] != "crm.core"]
    else:
        del resolved["crm.core"]
    n = len(mp["moduleSettings"]) - 1
    assert ("CMP-MAP-011", f"/moduleSettings/{n}/setBy") in [(i.code, i.path) for i in
                                                            check_mapping(mp, bp, resolved, "sandbox")]


def _bills(bp):
    listed = {c["id"] for c in bp["components"]}
    bp["components"] += [{"id": c, "versionRange": "*"} for c in ("core.sales_invoice", "stock.ledger") if c not in listed]
    bp["modules"]["projects"]["timesheets"].update(enabled=True, billable=True, invoicingComponent="core.sales_invoice")


SELECTORS = (("Timesheet Detail", "is_billable"), ("Timesheet Detail", "billing_hours"))


@pytest.mark.parametrize("environment", ENVIRONMENTS)
def test_billing_hours_is_written_by_the_invoicing_component(environment):
    setting = _setting("projects.timesheets.billable", "certified_component", *SELECTORS)
    assert _writer(environment, setting, _bills) == []
    assert ("CMP-MAP-011", "/setBy") in _writer(environment, {**setting, "setBy": "adapter"}, _bills)
    assert _writer(environment, _setting("projects.timesheets.billable", "adapter"), _bills) == [("CMP-MAP-011", "/setBy")]


@pytest.mark.parametrize("environment", ENVIRONMENTS)
def test_a_plan_that_bills_no_hours_names_no_invoicing_component(environment):
    def bills_none(bp):
        bp["modules"]["projects"]["timesheets"] = {"enabled": True}
    assert _writer(environment, _setting("projects.timesheets.billable", "certified_component", *SELECTORS), bills_none) == []


# With no invoicing component a billing setting has no writer, so it reaches the two selectors or nothing.
BILLS_NOTHING = {"no_block": None, "enabled": {"enabled": True}, "off": {"enabled": False},
                 "billable_off": {"enabled": True, "billable": False}}
NO_WRITER = {"selector_and_rigid": [SELECTORS[0], ("Timesheet Detail", "billing_rate")],
             "rigid": [("Item", "valuation_method")], "rigid_row": [("Timesheet Detail", "costing_rate")],
             "own_rigid": [("Timesheet", "company")], "record_not_in_the_list": [("Projects Settings", "ignore_user_time_overlap")],
             "plain": [("Timesheet", "note")], "selector_and_plain": [SELECTORS[1], ("Task", "priority")]}


def _bills_nothing(state):
    def change(bp):
        bp["modules"]["projects"].pop("timesheets", None)
        if BILLS_NOTHING[state] is not None:
            bp["modules"]["projects"]["timesheets"] = dict(BILLS_NOTHING[state])
    return change


@pytest.mark.parametrize("environment", ENVIRONMENTS)
@pytest.mark.parametrize("state", BILLS_NOTHING)
@pytest.mark.parametrize("path", sorted(BILLING_SETTINGS))
def test_a_billing_setting_without_an_invoicing_component_reaches_the_selectors_only(environment, state, path):
    bp, mp = _modules(environment, lambda bp, mp: _bills_nothing(state)(bp))
    resolved = resolve_components(bp, _registry(environment, _hot("projects.core")), environment)[0]
    n = len(mp["moduleSettings"])

    def found(*targets):
        mapping = {**mp, "moduleSettings": [*mp["moduleSettings"], _setting(path, "certified_component", *targets)]}
        return _second_check(check_mapping(mapping, bp, resolved, environment))
    assert found() == found(*SELECTORS) == found(SELECTORS[0]) == []
    for name, targets in NO_WRITER.items():
        assert found(*targets) == [("CMP-MAP-011", f"/moduleSettings/{n}/setBy")], name
    for target in [("GL Entry", "remarks"), ("Newsletter", "subject"), ("Lead", "unsubscribed"), ("Task", "owner"),
                   ("Timesheet  Detail", "is_billable"), ("Event", "send_reminder")]:
        assert ("CMP-MAP-011", f"/moduleSettings/{n}/engineTargets/0") in found(target), target


@pytest.mark.parametrize("environment", ENVIRONMENTS)
@pytest.mark.parametrize("path", sorted(BILLING_SETTINGS))
def test_a_compile_that_bills_nothing_refuses_a_rigid_target(environment, path):
    bills_none = _bills_nothing("enabled")
    assert _writer(environment, _setting(path, "certified_component", *SELECTORS), bills_none) == []
    assert _writer(environment, _setting(path, "certified_component", ("Item", "valuation_method")), bills_none) == [
        ("CMP-MAP-011", "/setBy")]


@pytest.mark.parametrize("environment", ENVIRONMENTS)
@pytest.mark.parametrize("path", sorted(BILLING_SETTINGS))
def test_a_named_invoicing_component_is_checked_when_nothing_is_billed(environment, path):
    def named(component):
        def change(bp):
            _bills(bp)
            bp["modules"]["projects"]["timesheets"].update(billable=False, invoicingComponent=component)
        return change
    bp, mp = _modules(environment, lambda bp, mp: named("core.sales_invoice")(bp))
    mp["moduleSettings"].append(_setting(path, "certified_component", *SELECTORS))
    at = ("CMP-MAP-011", f"/moduleSettings/{len(mp['moduleSettings']) - 1}/setBy")
    resolved = dict(resolve_components(bp, _registry(environment), environment)[0])
    found = lambda bp, resolved: [(i.code, i.path) for i in check_mapping(mp, bp, resolved, environment)]  # noqa: E731
    assert found(bp, resolved) == []
    assert at in found(bp, {k: v for k, v in resolved.items() if k != "core.sales_invoice"})
    assert at in found({**bp, "components": [c for c in bp["components"] if c["id"] != "core.sales_invoice"]}, resolved)
    named("manufacturing.core")(bp)
    assert at in found(bp, resolved)


def test_the_invoicing_component_is_one_that_invoices():
    def change(bp, mp):
        _bills(bp)
        bp["modules"]["projects"]["timesheets"]["invoicingComponent"] = "manufacturing.core"
        mp["moduleSettings"].append(_setting("projects.timesheets.billable", "certified_component", *SELECTORS))
    bp, mp = _modules("sandbox", change)
    resolved = resolve_components(bp, _registry("sandbox"), "sandbox")[0]
    n = len(mp["moduleSettings"]) - 1
    assert [(i.code, i.path) for i in check_mapping(mp, bp, resolved, "sandbox")] == [
        ("CMP-MAP-011", f"/moduleSettings/{n}/setBy")]


@pytest.mark.parametrize("environment", ENVIRONMENTS)
@pytest.mark.parametrize("target", SELECTORS)
def test_only_a_billing_setting_reaches_a_billing_selector(environment, target):
    setting = _setting("projects.taskStatuses", "certified_component", target)
    assert _writer(environment, setting, _bills, _hot("projects.core")) == [("CMP-MAP-011", "/engineTargets/0")]


@pytest.mark.parametrize("environment", ENVIRONMENTS)
def test_the_settings_of_a_module_that_is_off_name_no_writer(environment):
    """Rule 11: a mapping may keep them. The revision that switches the module on is checked with its own mapping."""
    bp = M._with(("projects",), 1)
    mp = M.mapping_for(bp)
    mp["moduleSettings"] = M.mapping()["moduleSettings"]
    if environment == "production":
        mp["status"], mp["engine"]["versionSet"] = "verified", bp["meta"]["engineTarget"]["versionSet"]
    assert _issues(bp, _registry(environment), mp, environment) == []
