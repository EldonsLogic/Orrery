"""contracts/engine-rigid-fields.json 0.5.0 as the compiler uses it (BPL-047): every name of `engineConfigRecords` is
refused, the `switchFields` are no target, and a list that is empty, of another shape or too old stops the compile.
The names are written out here a second time, so a name that leaves the list turns a test red."""
import copy
import json

import pytest

import cmp_helpers as H
import module_samples as M
from compiler import compile_blueprint, rigid, rigid_list
from compiler.components import resolve_components
from compiler.mapping import check_mapping

ENVIRONMENTS = ("sandbox", "production")
LIST = json.loads((H.REPO / "contracts" / "engine-rigid-fields.json").read_text(encoding="utf-8"))


def _split(text):
    return [" ".join(name.split()) for name in text.split(";")]


# One group to a line of the list, as its note says.
FRAMEWORK = _split("""
About Us Settings; About Us Team Member; Access Log; Activity Log; Address Template; Amended Document Naming
Settings; Assignment Rule; Assignment Rule Day; Assignment Rule User; Audit Trail; Auto Repeat Day; Block
Module; Blog Category; Blog Post; Blog Settings; Blogger; Calendar View; Changelog Feed; Comment; Company
History; Console Log; Contact Us Settings; Custom HTML Block; Customize Form Field; Dashboard; Dashboard
Chart; Dashboard Chart Field; Dashboard Chart Link; Dashboard Chart Source; Dashboard Settings; Data Export;
Data Import Log; DefaultValue; Deleted Document; Desktop Icon; Discussion Reply; Discussion Topic; DocType
Action; DocType Layout; DocType Layout Field; DocType Link; DocType State; Doctype To Sync; Document Naming
Rule; Document Naming Rule Condition; Document Naming Settings; Domain; Domain Settings; DuckDB Sync; DuckDB
Sync Item; Email Flag Queue; Email Rule; Email Template; Energy Point Rule; Energy Point Settings; Error
Log; File; Form Tour; Form Tour Step; Global Search DocType; Global Search Settings; Has Domain; Help
Article; Help Category; IMAP Folder; Installed Application; Installed Applications; Integration Request;
Kanban Board; Kanban Board Column; LDAP Group Mapping; Letter Head; List Filter; List View Settings; Log
Setting User; Log Settings; Logs To Clear; Milestone; Milestone Tracker; Module Def; Module Onboarding;
Module Profile; Navbar Item; Navbar Settings; Network Printer Settings; Newsletter Attachment; Notification
Recipient; Notification Settings; Notification Subscribed Document; Notification Type; Notification Type
Preference; Number Card; Number Card Link; OAuth Authorization Code; OAuth Client Role; OAuth Provider
Settings; OAuth Scope; Onboarding Permission; Onboarding Step; Onboarding Step Map; Package; Package Import;
Package Release; Page; Patch Log; Permission Inspector; Personal Data Deletion Step; Portal Menu Item;
Portal Settings; Prepared Report; Print Format; Print Format Field Template; Print Settings; Print Style;
Query Parameters; RQ Job; RQ Worker; Recorder; Recorder Query; Recorder Suggested Index; Reminder; Report
Column; Report Filter; Review Level; Role Permission for Page and Report; Route History; SMS Parameter;
Scheduled Job Log; Scheduler Event; Security Settings; Security Settings Contact; Security Settings
Language; Session Default; Session Default Settings; Social Link Settings; Submission Queue; Success Action;
System Console; System Health Report; System Health Report Errors; System Health Report Failing Jobs; System
Health Report Queue; System Health Report Tables; System Health Report Workers; System Settings; Top Bar
Item; Transaction Log; Translation; Unhandled Email; User Document Type; User Email; User Group; User Group
Member; User Role; User Select Document Type; User Social Login; User Type Module; Version; View Log; Web
Form; Web Form Field; Web Form List Column; Web Form Request; Web Page; Web Page Block; Web Page View; Web
Template; Web Template Field; Webhook Data; Webhook Header; Webhook Request Log; Website Meta Tag; Website
Route Meta; Website Route Redirect; Website Script; Website Settings; Website Sidebar; Website Sidebar Item;
Website Slideshow; Website Slideshow Item; Website Theme; Website Theme Ignore App; Workflow Action Master;
Workflow Action Permitted Role; Workflow State; Workspace; Workspace Chart; Workspace Custom Block;
Workspace Link; Workspace Number Card; Workspace Quick List; Workspace Shortcut
""")
SENDERS = _split("""
Project Update; Project User; Delivery Trip; Delivery Settings; Asset Maintenance; Stock Settings; Stock
Reposting Settings; Appointment Booking Settings; Support Settings; Video Settings; Plaid Settings; Currency
Exchange Settings; Supplier Scorecard Standing; Supplier Scorecard Criteria; Supplier Scorecard Variable;
Supplier Scorecard Period; PWA Notification; HR Settings; Payroll Settings; Leave Application; Expense
Claim; Shift Request; Salary Slip; Payroll Entry; Interview; Exit Interview; Employee Onboarding; Employee
Separation; Material Request; Training Event; Training Result; Retention Bonus; Video; Asset Maintenance Log
""")
SCHEDULED = _split("""
Subscription; Subscription Settings; Asset; Asset Depreciation Schedule; Fiscal Year; Quality Goal; Shift
Type; Shift Schedule Assignment; Leave Policy Assignment; Leave Policy; Leave Type; Leave Allocation; Shift
Schedule; Shift Assignment; Employee Checkin; Ledger Health Monitor
""")
CONFIGURES = _split("""
Company; Global Defaults; Accounts Settings; Selling Settings; Buying Settings; CRM Settings; Inventory
Dimension; Service Level Agreement; Repost Accounting Ledger Settings; Employee; Portal User; Authorization
Rule; Authorization Control; Employee Promotion; Employee Transfer; POS Profile
""")
BULK = _split("""
Rename Tool; BOM Update Tool; BOM Update Log; Opening Invoice Creation Tool; Chart of Accounts Importer;
Import Supplier Invoice; Bulk Transaction Log; Bulk Transaction Log Detail; Payment Reconciliation; Bank
Reconciliation Tool; Bank Clearance; Employee Attendance Tool; Leave Control Panel; Shift Assignment Tool;
Upload Attendance; Bulk Salary Structure Assignment
""")
EVALUATED = _split("""
Appraisal; Appraisal Cycle; Contract Template; Dunning Type; Pricing Rule; Quality Inspection; Quality
Inspection Template; Salary Component; Salary Structure; Terms and Conditions
""")
# Records whose save, submit or cancel reaches a call that the search of the source cannot follow.
UNFOLLOWED = _split("""
Employee Tax Exemption Declaration; Employee Tax Exemption Proof Submission; Full and Final Statement;
Landed Cost Voucher; POS Closing Entry; Payment Order; Period Closing Voucher
""")
ROWS = _split("""
Accounting Dimension Detail; Appointment Booking Slots; Asset Maintenance Task; BOM Update Batch; Bank
Clearance Detail; Currency Exchange Settings Details; Currency Exchange Settings Result; Daily Work Summary
Group User; Delivery Stop; Email Digest Recipient; Employee Education; Employee External Work History;
Employee Internal Work History; Expense Claim Advance; Expense Claim Detail; Expense Taxes and Charges;
Fiscal Year Company; Frappe CRM Allowed User; Interview Detail; Ledger Merge Accounts; Opening Invoice
Creation Tool Item; PSOA Cost Center; PSOA Project; Pause SLA On Status; Payment Reconciliation Allocation;
Payment Reconciliation Invoice; Payment Reconciliation Payment; Payroll Employee Detail; Process Period
Closing Voucher Detail; Process Statement Of Accounts CC; Process Statement Of Accounts Customer; Quality
Goal Objective; Repost Accounting Ledger Items; Repost Allowed Types; Repost Payment Ledger Items; Request
for Quotation Item; Request for Quotation Supplier; SLA Fulfilled On Status; Salary Slip Leave; Salary Slip
Timesheet; Service Day; Service Level Priority; Subscription Plan Detail; Supplier Scorecard Scoring
Criteria; Supplier Scorecard Scoring Standing; Supplier Scorecard Scoring Variable; Support Search Source;
Transaction Deletion Record Details; Transaction Deletion Record Item; Unreconcile Payment Entries;
Appraisal Goal; Appraisal KRA; Appraisee; Contract Template Fulfilment Terms; Dunning Letter Text; Item
Quality Inspection Parameter; Leave Policy Detail; Ledger Health Monitor Company; Material Request Item;
Quality Inspection Reading; Salary Component Account; Salary Detail; Training Event Employee; Training
Result Employee; Employee Property History; Employee Tax Exemption Declaration Category; Employee Tax
Exemption Proof Submission Detail; Full and Final Asset; Full and Final Outstanding Statement; Landed Cost
Item; Landed Cost Purchase Receipt; POS Closing Entry Detail; POS Closing Entry Taxes; POS Customer Group;
POS Invoice Reference; POS Item Group; POS Payment Method; POS Profile User; Payment Order Reference
""")

# Records whose save writes a listed one, the whole record or one field, and the rows that only these hold.
WRITERS = _split("""
Additional Salary; Asset Capitalization; Asset Capitalization Asset Item; Asset Capitalization Service Item;
Asset Capitalization Stock Item; Asset Movement; Asset Movement Item; Asset Repair; Asset Repair Consumed
Item; Asset Shift Allocation; Asset Value Adjustment; Campaign Item; Compensatory Leave Request; Customer
Group Item; Customer Item; Employee Incentive; Employee Performance Feedback; Goal; Gratuity; Installation
Note; Installation Note Item; Interview Feedback; Leave Encashment; Maintenance Schedule; Maintenance Schedule
Detail; Maintenance Schedule Item; Maintenance Visit; Maintenance Visit Purpose; Pick List; Pick List Item;
Pricing Rule Brand; Pricing Rule Item Code; Pricing Rule Item Group; Promotional Scheme; Promotional Scheme
Price Discount; Promotional Scheme Product Discount; Sales Partner Item; Skill Assessment; Stock Reservation
Entry; Supplier Group Item; Supplier Item; Territory Item; Training Feedback
""")
# Records that hold a text the engine evaluates or may evaluate, Journal Entry, and what follows from both.
HOLDERS = _split("""
Code List; Common Code; Dunning; Homepage Section; Homepage Section Card; Income Tax Slab; Income Tax Slab
Other Charges; Journal Entry; Journal Entry Account; Overdue Payment; SMS Log; Share Balance; Share Transfer;
Shareholder; Taxable Salary Slab; Salary Withholding; Salary Withholding Cycle
""")
NEW = [*FRAMEWORK, *SENDERS, *SCHEDULED, *CONFIGURES, *BULK, *EVALUATED, *UNFOLLOWED, *ROWS, *WRITERS, *HOLDERS]
SWITCHES = {
    "BOM": ["route", "show_in_website", "show_items", "show_operations"],
    "Bank": ["plaid_access_token"],
    "Bank Account": ["integration_id"],
    "Contact": ["google_contacts", "sync_with_google_contacts"],
    "Customer": ["portal_users"],
    "Delivery Note": ["is_return", "issue_credit_note"],
    "Delivery Note Item": ["allow_zero_valuation_rate", "target_warehouse"],
    "Event": ["event_type", "google_calendar", "send_reminder", "sync_with_google_calendar"],
    "Manufacturing Settings": ["add_corrective_operation_cost_in_finished_good_valuation", "update_bom_costs_automatically"],
    "Project": ["collect_progress", "users"],
    "Purchase Invoice": ["allocate_advances_automatically",
        "cash_bank_account",
        "is_paid",
        "is_return", "paid_amount", "update_stock", "write_off_amount"],
    "Purchase Invoice Item": ["allow_zero_valuation_rate", "enable_deferred_expense", "from_warehouse"],
    "Purchase Order Item": ["from_warehouse"],
    "Purchase Receipt": ["is_return"],
    "Purchase Receipt Item": ["allow_zero_valuation_rate", "from_warehouse"],
    "Sales Invoice": ["allocate_advances_automatically",
        "is_pos",
        "is_return",
        "redeem_loyalty_points", "update_stock", "write_off_amount", "write_off_outstanding_amount_automatically"],
    "Sales Invoice Item": ["allow_zero_valuation_rate", "enable_deferred_revenue", "target_warehouse"],
    "Sales Order": ["reserve_stock"],
    "Sales Order Item": ["reserve_stock", "target_warehouse"],
    "Subcontracting Receipt": ["is_return"],
    "Supplier": ["allow_purchase_invoice_creation_without_purchase_order",
        "allow_purchase_invoice_creation_without_purchase_receipt",
        "portal_users"],
}
PAIRS = [(record, field) for record, fields in SWITCHES.items() for field in fields]


def _field(name, engine_field, **extra):
    return {"blueprintField": name, "blueprintType": "text", "engineField": engine_field, "engineType": "Data", **extra}


def _found(change, environment, modules=False):
    """The gate's issues for the sale mapping, or for the modules mapping, with one change."""
    if modules:
        bp, mp = M._example(), M.mapping()
        mans = [H.certify(m) if environment == "production" else m for m in M.manifests()]
        reg = H.registry(mans)
    else:
        bp, reg, mp = H.production_inputs()
        if environment == "sandbox":
            reg, mp = H.registry(), H.mapping()
    if environment == "production":
        mp["status"], mp["engine"]["versionSet"] = "verified", bp["meta"]["engineTarget"]["versionSet"]
    change(mp)
    return [(i.code, i.path, i.message) for i in check_mapping(mp, bp, resolve_components(bp, reg, environment)[0], environment)]


def _entry(mp, name):
    return next(e for e in mp["entities"] if e["blueprintEntity"] == name)


# --- the names ------------------------------------------------------------------------------------------------------

def test_the_list_holds_every_name_once():
    names = LIST["engineConfigRecords"]
    assert names[-len(NEW):] == NEW
    assert len({rigid._key(n) for n in names}) == len(names)


def test_no_shipped_mapping_uses_a_name_of_the_list():
    files = [*sorted((H.REPO / "contracts" / "examples").glob("engine-mapping-*.json")),
             H.REPO / "evals" / "tests" / "fixtures" / "engine-mapping-interview-template.json",
             H.REPO / "services" / "studio" / "practice" / "mapping.json"]
    assert len(files) >= 5
    for path in files:
        mp = H.load(path)
        used = {r for em in mp["entities"] for r in rigid._entry_records(em)}
        used |= {t["engineDocType"] for s in mp.get("moduleSettings", []) for t in s["engineTargets"]}
        assert used and [r for r in used if rigid.refused_record(r)] == [], path.name


@pytest.mark.parametrize("environment", ENVIRONMENTS)
def test_every_new_name_is_refused_on_every_route(environment):
    """One mapping with every name, so that one run covers them all: an entry, a via, a row and a setting for each."""
    def sale(mp):
        for i, record in enumerate(NEW):
            mp["entities"] += [
                {"blueprintEntity": f"rec_{i}", "engineDocType": record, "kind": "master", "submittable": False,
                 "ledgerEffect": "none", "fields": [_field("value", "description")]},
                {"blueprintEntity": f"via_{i}", "engineDocType": "Sales Order", "kind": "master", "submittable": False,
                 "ledgerEffect": "none", "fields": [_field("value", None, via={
                     "engineDocType": record, "engineField": "description", "key": {}})]},
                {"blueprintEntity": f"row_{i}", "engineDocType": "Sales Order", "kind": "master", "submittable": False,
                 "ledgerEffect": "none", "engineRows": [{"engineDocType": record, "engineField": "rows"}],
                 "fields": [_field("value", "description", engineRow=record)]}]
    base = len(H.mapping()["entities"])
    found = {(c, p) for c, p, _ in _found(sale, environment)}
    for i, record in enumerate(NEW):
        for k in range(3):
            assert ("CMP-MAP-009", f"/entities/{base + 3 * i + k}/fields/0") in found, record

    def settings(mp):
        mp["moduleSettings"] += [{"setting": "manufacturing.bom.multiLevel", "setBy": "certified_component",
                                  "engineTargets": [{"engineDocType": r, "engineField": "description"}], "notes": "Test."}
                                 for r in NEW]
    first = len(M.mapping()["moduleSettings"])
    assert {(c, p) for c, p, _ in _found(settings, environment, modules=True) if c != "CMP-MAP-014"} == {
        ("CMP-MAP-011", f"/moduleSettings/{first + i}/engineTargets/0") for i in range(len(NEW))}


# --- the switch fields ----------------------------------------------------------------------------------------------

def test_the_switch_fields_are_in_the_list():
    """These are the fields of the first reading; the others stand in test_cmp_closed_fields.py, which compares the whole list."""
    assert [(r, f) for r, f in PAIRS if f not in LIST["switchFields"].get(r, [])] == []


@pytest.mark.parametrize("environment", ENVIRONMENTS)
@pytest.mark.parametrize("record, field", PAIRS)
def test_a_switch_field_is_no_target(environment, record, field):
    def route(change):
        hits = [m for c, p, m in _found(change, environment) if c == "CMP-MAP-009" and rigid.SWITCH in m]
        assert len(hits) == 1 and hits[0].endswith(rigid.HINT_SWITCH), (record, field, hits)
    new = {"blueprintEntity": "odd", "engineDocType": record, "kind": "master", "submittable": False,
           "ledgerEffect": "none", "fields": [_field("value", field)]}
    route(lambda mp: mp["entities"].append(new))
    route(lambda mp: _entry(mp, "sales_order")["fields"][0].update(
        engineField=None, via={"engineDocType": record, "engineField": field, "key": {}}))
    route(lambda mp: _entry(mp, "sales_order")["fields"][0].update(
        engineField=None, via={"engineDocType": record, "engineField": "description", "key": {field: "name"}}))
    route(lambda mp: mp["entities"].append({**new, "fields": [_field("value", "description")], "engineRows": [
        {"engineDocType": "Sales Order Item", "engineField": field}]}))

    def setting(set_by, path):
        def change(mp):
            mp["moduleSettings"].append({"setting": path, "setBy": set_by, "notes": "Test.",
                                         "engineTargets": [{"engineDocType": record, "engineField": field}]})
        n = len(M.mapping()["moduleSettings"])
        assert ("CMP-MAP-011", f"/moduleSettings/{n}/engineTargets/0") in {
            (c, p) for c, p, _ in _found(change, environment, modules=True)}
    setting("adapter", "projects.taskStatuses")
    setting("certified_component", "manufacturing.bom.multiLevel")


@pytest.mark.parametrize("environment", ENVIRONMENTS)
@pytest.mark.parametrize("where", ["fieldTargets", "fixedValues"])
def test_a_switch_field_is_no_target_of_an_activity_record(environment, where):
    def change(mp):
        record = next(r for r in _entry(mp, "crm_activity")["engineRecords"] if r["engineDocType"] == "Event")
        if where == "fixedValues":
            record.setdefault("fixedValues", {})["send_reminder"] = "1"
        else:
            record["fieldTargets"][next(iter(record["fieldTargets"]))] = "send_reminder"
    found = _found(change, environment, modules=True)
    assert found and all(c == "CMP-MAP-009" and rigid.SWITCH in m for c, _, m in found)


@pytest.mark.parametrize("environment", ENVIRONMENTS)
def test_a_switch_field_is_no_target_of_a_child_entry(environment):
    child = {"blueprintEntity": "odd", "engineDocType": "Event", "kind": "child", "submittable": False, "ledgerEffect": "none",
             "parent": {"blueprintEntity": "sales_order", "relation": "lines", "engineField": "rows"},
             "fields": [_field("value", "send_reminder")]}
    found = _found(lambda mp: mp["entities"].append(child), environment)
    assert any(c == "CMP-MAP-009" and rigid.SWITCH in m for c, _, m in found)


@pytest.mark.parametrize("environment", ENVIRONMENTS)
@pytest.mark.parametrize("example", ["golden-path", "purchasing", "modules"])
def test_a_switch_field_is_no_target_of_a_shipped_entry(environment, example):
    """Each closed field of a record or row that a shipped mapping writes, in the place of a field that it maps."""
    mapping = json.loads((rigid.CONTRACTS / f"examples/engine-mapping-{example}.json").read_text(encoding="utf-8"))

    def refused():
        return [i for i in rigid.check_rigid_targets(mapping, {}, environment) if rigid.SWITCH in i.message]
    assert refused() == []
    tried = 0
    for i, entry in enumerate(mapping["entities"]):
        for j, field in enumerate(entry["fields"]):
            for closed in SWITCHES.get(field.get("engineRow") or entry.get("engineDocType"), []) if field.get("engineField") else []:
                before, field["engineField"] = field["engineField"], closed
                assert [x.path for x in refused()] == [f"/entities/{i}/fields/{j}"], (entry["blueprintEntity"], closed)
                field["engineField"], tried = before, tried + 1
    assert tried


def test_another_spelling_of_the_record_hides_no_switch_field():
    assert rigid_list.is_switch("supplier", "portal_users") and rigid_list.is_switch("Sup plier", "portal_users")
    assert not rigid_list.is_switch("Supplier", "supplier_name") and not rigid_list.is_switch(None, "portal_users")


# --- a list that cannot be trusted stops the compile ----------------------------------------------------------------

def _without(key):
    return lambda d: d.pop(key)


def _put(key, value):
    return lambda d: d.update({key: value})


KEYS = [*rigid_list.REFUSED_KEYS, "switchFields", "recordTypes", "concepts"]
BROKEN = {
    **{f"{k}_missing": _without(k) for k in [*KEYS, "version"]},
    **{f"{k}_empty": _put(k, type(LIST[k])()) for k in KEYS},
    **{f"{k}_text": _put(k, "Newsletter") for k in KEYS},
    **{f"{k}_null": _put(k, None) for k in KEYS},
    **{f"{k}_other_shape": _put(k, {"Newsletter": 1} if isinstance(LIST[k], list) else ["Newsletter"]) for k in KEYS},
    **{f"{k}_not_a_name": _put(k, ["Newsletter", bad]) for k, bad in zip(rigid_list.REFUSED_KEYS, (1, "", " User"))},
    "switch_text": lambda d: d["switchFields"].update(Event="send_reminder"),
    "switch_empty": lambda d: d["switchFields"].update(Event=[]),
    "fields_missing": lambda d: d["recordTypes"]["Item"].pop("fields"),
    "fields_text": lambda d: d["recordTypes"]["Item"]["fields"].update(valuation="valuation_rate"),
    "fields_empty": lambda d: d["recordTypes"]["Item"]["fields"].update(valuation=[]),
    "rows_text": lambda d: d["recordTypes"]["Item"].update(rows="Item Tax"),
    "row_text": lambda d: d["recordTypes"]["Item"]["rows"].update({"Item Tax": "taxes"}),
    "concept_text": lambda d: d["concepts"].update({"crm.lead": "Lead"}),
    "concept_unknown": lambda d: d["concepts"].update({"crm.lead": ["Leads"]}),
    "older": _put("version", "0.4.0"), "oldest": _put("version", "0.3.0"), "another_major": _put("version", "1.0.0"),
    "version_text": _put("version", "latest"), "version_number": _put("version", 5),
}


@pytest.mark.parametrize("change", BROKEN.values(), ids=BROKEN)
def test_a_broken_list_is_refused(change):
    data = copy.deepcopy(LIST)
    assert rigid_list.checked(data) is data
    change(data)
    with pytest.raises(ValueError):
        rigid_list.checked(data)


@pytest.mark.parametrize("data", [None, [], {}, "x"])
def test_a_file_that_is_no_list_is_refused(data):
    with pytest.raises(ValueError):
        rigid_list.checked(data)


def test_a_newer_list_is_read():
    for version in (rigid_list.MIN_VERSION, "0.5.1", "0.6.0"):
        assert rigid_list.checked({**LIST, "version": version})


CACHES = (rigid_list.rigid_list, rigid_list._switches, rigid._row_parents, rigid._concept_records, rigid._refused_keys,
          rigid._listed_names)


@pytest.mark.parametrize("environment", ENVIRONMENTS)
@pytest.mark.parametrize("change", ["engineConfigRecords_empty", "ledgerRecords_text", "older"])
def test_the_compile_stops_on_a_broken_list(monkeypatch, tmp_path, environment, change):
    data = copy.deepcopy(LIST)
    BROKEN[change](data)
    (tmp_path / "engine-rigid-fields.json").write_text(json.dumps(data), encoding="utf-8")
    bp, reg, mp = H.production_inputs()
    assert compile_blueprint(bp, reg, mp, environment=environment).ok
    try:
        with monkeypatch.context() as m:
            m.setattr(rigid_list, "CONTRACTS", tmp_path)
            for cache in CACHES:
                cache.cache_clear()
            made = compile_blueprint(bp, reg, mp, environment=environment)
            assert made.artifact is None and [i.code for i in made.errors] == ["CMP-INTERNAL-001"]
    finally:
        for cache in CACHES:
            cache.cache_clear()
    assert compile_blueprint(bp, reg, mp, environment=environment).ok
