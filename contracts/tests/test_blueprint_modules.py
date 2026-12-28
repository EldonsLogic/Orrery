"""Contract tests for Blueprint modules (ADR-0079, contracts/blueprint-modules.md).

The valid example must pass the Blueprint schema; every case in examples/invalid/blueprint-modules-*-cases.json
edits that example by JSON pointer and must fail at the path it names, so each case fails for its own reason.
Run: python3 -m pytest contracts/tests -q (needs jsonschema).
"""
import copy
import json
import re
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

C = Path(__file__).resolve().parent.parent
SCHEMA = json.loads((C / "blueprint.schema.json").read_text(encoding="utf-8"))
DOC = (C / "blueprint-modules.md").read_text(encoding="utf-8")
V = Draft202012Validator(SCHEMA)
CASE_FILES = sorted((C / "examples" / "invalid").glob("blueprint-modules-*-cases.json"))


def load(name):
    """The example as a document of the current contract. The files on disk say 0.1.0; the migration to 0.17.0 changes
    the label only (ADR-0144), and test_blueprint_versions.py checks the files as they are."""
    doc = json.loads((C / "examples" / name).read_text(encoding="utf-8"))
    doc["meta"]["schemaVersion"] = SCHEMA["version"]
    return doc


def _walk(doc, pointer):
    parts = [p.replace("~1", "/").replace("~0", "~") for p in pointer.lstrip("/").split("/")]
    node = doc
    for p in parts[:-1]:
        node = node[int(p)] if isinstance(node, list) else node[p]
    return node, parts[-1]


def apply(base, case):
    doc = copy.deepcopy(base)
    for pointer, value in case.get("set", {}).items():
        node, key = _walk(doc, pointer)
        if isinstance(node, list):
            node[int(key)] = value
        else:
            node[key] = value
    for pointer in case.get("remove", []):
        node, key = _walk(doc, pointer)
        del node[int(key) if isinstance(node, list) else key]
    return doc


def cases():
    out = []
    for f in CASE_FILES:
        spec = json.loads(f.read_text(encoding="utf-8"))
        out += [pytest.param(spec["base"], c, id=f"{f.stem}:{c['name']}") for c in spec["cases"]]
    return out


def test_valid_example_passes():
    errors = [f"{'/'.join(map(str, e.absolute_path))}: {e.message[:120]}" for e in V.iter_errors(load("blueprint-modules-minimal.json"))]
    assert not errors, errors


def test_modules_are_optional():
    bp = load("blueprint-trading-minimal.json")
    assert "modules" not in bp and V.is_valid(bp)


def test_case_files_exist():
    assert CASE_FILES


@pytest.mark.parametrize("base,case", cases())
def test_invalid_case_fails_at_named_path(base, case):
    errors = list(V.iter_errors(apply(load(base), case)))
    assert errors, f"{case['name']} unexpectedly validates"
    paths = ["/".join(map(str, e.absolute_path)) for e in errors]
    if case.get("exact"):
        assert case["expect"] in paths, (case["name"], paths)
    else:
        assert any(p.startswith(case["expect"]) for p in paths), (case["name"], paths)


def test_versions_agree():
    version = SCHEMA["version"]
    assert SCHEMA["$id"].endswith(":" + version)
    assert re.search(rf"^Version: {re.escape(version)}$", DOC, re.M)
    readme = (C / "README.md").read_text(encoding="utf-8")
    assert re.search(rf"\| 1 \| Blueprint schema.*\| {re.escape(version)} \|", readme)
    assert re.search(rf"^- {re.escape(version)} ", DOC, re.M), "changelog entry missing"


def test_every_module_is_documented_with_metrics():
    for module in SCHEMA["$defs"]["modules"]["properties"]:
        assert re.search(rf"^## Module `{module}`", DOC, re.M), module
        assert re.search(rf"^Metrics: .*`{module}\.[a-z_]+`", DOC, re.M), module


def test_example_module_metrics_are_in_the_vocabulary():
    bp = load("blueprint-modules-minimal.json")
    modules = tuple(f"{m}." for m in SCHEMA["$defs"]["modules"]["properties"])
    vocab = set(re.findall(r"`([a-z]+\.[a-z_]+)`", "\n".join(l for l in DOC.splitlines() if l.startswith("Metrics: "))))
    refs = [m["ref"] for r in bp.get("reports", []) for m in r["metrics"] if m["ref"].startswith(modules)]
    assert refs and set(refs) <= vocab, set(refs) - vocab


# Module settings guard (AGENTS.md principle 3): a module settings key whose name holds one of these as a substring
# or as a camelCase or snake_case token would be a formula, posting, costing, tax, payroll or pricing knob. This lints
# the contract's own module setting keys only. Blueprint entity fields are checked against the engine's explicit
# rigid-zone field list instead (engine-rigid-fields.json, validator BP-MOD-001), never by name.
RIGID_SUBSTRINGS = ("formula", "expression", "posting", "valuation", "account", "ledger", "payroll", "backflush")
RIGID_TOKENS = ("cost", "tax", "rate", "price", "amount")


def _tokens(key):
    return [t.lower() for t in re.findall(r"[A-Z]?[a-z0-9]+|[A-Z]+(?![a-z])", key)]


def is_rigid_key(key):
    low = key.lower()
    return (any(t in low for t in RIGID_SUBSTRINGS)
            or any(tok.startswith(t) for tok in _tokens(key) for t in RIGID_TOKENS))


def _property_names(node, seen):
    """Every property name reachable from a schema node, following local $refs once each."""
    if isinstance(node, list):
        for n in node:
            yield from _property_names(n, seen)
        return
    if not isinstance(node, dict):
        return
    ref = node.get("$ref")
    if isinstance(ref, str) and ref.startswith("#/$defs/") and ref not in seen:
        seen.add(ref)
        yield from _property_names(SCHEMA["$defs"][ref.split("/")[-1]], seen)
    for key, value in node.items():
        if key == "properties" and isinstance(value, dict):
            yield from value
        if key not in ("description", "enum", "const", "examples"):
            yield from _property_names(value, seen)


@pytest.mark.parametrize("key", ["rmCostBasis", "taxTemplate", "valuationRate", "wipAccount", "billing_rate",
                                 "costing_rate", "priceList", "amount", "payrollPeriod", "ratePercent",
                                 "postingDate", "rate_formula", "ledgerHead", "operating_cost", "valuation_rate",
                                 "rm_cost_as_per", "backflushFrom"])
def test_rigid_matcher_catches(key):
    assert is_rigid_key(key)


@pytest.mark.parametrize("key", ["integration", "probabilityPercent", "separate", "accurate", "stages", "labels"])
def test_rigid_matcher_spares(key):
    assert not is_rigid_key(key)


def test_module_settings_carry_no_formula_or_posting_keys():
    """Rigid zone (AGENTS.md principle 3): no module definition offers a formula, posting, costing, tax,
    payroll, rate, price or amount knob, at any depth (shared module defs included)."""
    for module, ref in SCHEMA["$defs"]["modules"]["properties"].items():
        keys = set(_property_names(ref, set()))
        assert keys and not sorted(k for k in keys if is_rigid_key(k)), (module, sorted(k for k in keys if is_rigid_key(k)))


def test_module_roles_description_grants_nothing():
    """ADR-0079 item 2: role lists name who the module screens treat as manager, worker or viewer; they grant nothing."""
    text = SCHEMA["$defs"]["moduleRoles"]["description"]
    assert "grants nothing" in text
    assert not re.search(r"\b(sees|see|reassign\w*|can|may|edit\w*|read\w*)\b", text, re.I), text


def test_example_messaging_integration_uses_a_dsc022_connector():
    """#398 review: channels.messaging.integration names an integration on a DSC-022 connector id."""
    bp = load("blueprint-modules-minimal.json")
    allowed = set(SCHEMA["x-messaging-connectors"])
    ref = bp["modules"]["marketing"]["channels"]["messaging"]["integration"]
    assert next(i for i in bp["integrations"] if i["id"] == ref)["connector"] in allowed


def test_messaging_connectors_equal_the_dsc022_connector_ids():
    """#398 line-by-line items 3 and 9: the Blueprint list is the connector ids DSC-022 accepts, without Instagram:
    its sends are replies only (messaging contract 0.3.0, ADR-0149), so it can never carry a campaign."""
    connector = json.loads((C / "connector-messaging.schema.json").read_text(encoding="utf-8"))
    ids = connector["$defs"]["capability"]["properties"]["connectorId"]["enum"]
    assert "msg.meta_instagram" in ids and "msg.meta_instagram" not in SCHEMA["x-messaging-connectors"]
    assert sorted(SCHEMA["x-messaging-connectors"]) == sorted(set(ids) - {"msg.meta_instagram"})


def test_marketing_consent_text_is_stated():
    """#398 review: consent per contact, channel, country and purpose marketing; R3 human sends; no consent from imports.
    This checks our own text only (#398 line-by-line item 25); the next test reads the DSC-022 contract."""
    section = DOC[DOC.index("## Module `marketing`"):DOC.index("## Changelog")]
    for phrase in ("contact, channel, country and purpose `marketing`", "MSG-005", "R3", "`origin: human`", "`approvalId`",
                   "never agent-creatable", "without a `contactRef` are skipped", "never create consent",
                   "empty `visibleToRoles` means nobody", "`visibleToRoles` is required",
                   "`crm.campaign` must be rebound to the CRM component in the same change",
                   "fails closed when the audience, relation or field does not resolve",
                   "`msg.meta_instagram` is blocked for marketing: Instagram takes replies only"):
        assert phrase in section, phrase


def test_dsc022_contract_still_has_msg005_and_the_consent_key():
    """#398 line-by-line item 25: our consent text quotes DSC-022, so read the source: the MSG-005 error row and the
    section 6 consent key (tenant, contact, channel, country, purpose), whose fields every consent record must carry."""
    doc = (C / "connector-messaging.md").read_text(encoding="utf-8")
    assert "| `MSG-005` | No granted consent for this contact, channel, country and purpose |" in doc
    section6 = doc[doc.index("\n## 6. Consent records"):doc.index("\n## 7. ")]
    assert "Records are keyed by tenant, `contactRef`, `channel`, `country` and `purpose`" in section6
    assert "MSG-005" in section6
    record = json.loads((C / "connector-messaging.schema.json").read_text(encoding="utf-8"))["$defs"]["consentRecord"]
    assert {"tenantId", "contactRef", "channel", "country", "purpose"} <= set(record["required"])
    assert "marketing" in record["properties"]["purpose"]["enum"]


RIGID = json.loads((C / "engine-rigid-fields.json").read_text(encoding="utf-8"))
POLICY = (C.parent / "docs" / "architecture" / "engine-version-policy.md").read_text(encoding="utf-8")


def test_rigid_field_list_is_internal_unverified_and_pinned():
    """The list is data from the pinned engine source, internal (ADR-0016), UNVERIFIED until a bench run, then VERIFIED."""
    assert RIGID["status"] in ("UNVERIFIED", "VERIFIED") and RIGID["visibility"] == "internal"
    assert re.fullmatch(r"\d+\.\d+\.\d+", RIGID["version"]) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", RIGID["source"]["accessed"])
    for eng in RIGID["source"]["engines"]:
        assert f"`{eng['tag']}`" in POLICY and re.fullmatch(r"[0-9a-f]{40}", eng["commit"]), eng


def test_every_module_concept_has_an_engine_rigid_field_entry():
    """BP-MOD-001 fails closed on a concept with no entry, so every concept the schema offers must have one."""
    for module, ref in SCHEMA["$defs"]["modules"]["properties"].items():
        concepts = SCHEMA["$defs"][ref["$ref"].split("/")[-1]]["properties"]["entities"]["properties"]
        for concept in concepts:
            records = RIGID["concepts"].get(f"{module}.{concept}")
            assert isinstance(records, list), f"{module}.{concept}"
            assert all(r in RIGID["recordTypes"] for r in records), (module, concept, records)


def test_rigid_field_names_are_snake_case_in_known_categories():
    cats = set(RIGID["categories"])
    for name, rec in RIGID["recordTypes"].items():
        groups = [rec["fields"], *rec.get("rows", {}).values()]
        for g in groups:
            assert set(g) <= cats, (name, set(g) - cats)
            for fields in g.values():
                assert fields and all(re.fullmatch(r"[a-z][a-z0-9_]*", f) for f in fields), (name, fields)


# Shared concepts (#395 review M1): a concept another part also owns may be implemented by that part's component.
FIXTURE_REGISTRY = C.parent / "services" / "blueprint" / "fixtures" / "registry"


def _capabilities(component_id):
    """Fixture manifest capabilities only, an independent source (#398 line-by-line item 26)."""
    f = FIXTURE_REGISTRY / f"{component_id}.json"
    if not f.exists():
        return set()
    return {p["capability"] for p in json.loads(f.read_text(encoding="utf-8"))["provides"]}


def test_marketing_component_fixture_provides_its_concepts():
    """#398 line-by-line item 26: the marketing component's fixture manifest provides every marketing concept."""
    concepts = SCHEMA["$defs"]["marketingModule"]["properties"]["entities"]["properties"]
    assert {f"marketing.{c}" for c in concepts} <= _capabilities("marketing.core")


def test_shared_concepts_are_declared_and_documented():
    shared = SCHEMA["x-module-shared-concepts"]
    assert {"crm.customer", "crm.campaign"} <= set(shared)
    for concept, caps in shared.items():
        module, name = concept.split(".")
        assert module in SCHEMA["$defs"]["modules"]["properties"], concept
        assert name in SCHEMA["$defs"][f"{module}Module"]["properties"]["entities"]["properties"], concept
        assert caps and all("." in c and not c.startswith(module + ".") for c in caps), concept
        for c in caps:
            assert f"`{c}`" in DOC, (concept, c)


def test_example_concept_bindings_follow_the_shared_concept_rule():
    """Every concept entity implements the module component, or (shared concept) a component providing a listed
    capability, never both. The fixture manifest for core.customer provides core.customer.entities, not crm.customer."""
    bp = load("blueprint-modules-minimal.json")
    shared = SCHEMA["x-module-shared-concepts"]
    ents = {e["id"]: e for e in bp["entities"]}
    for key, mod in bp["modules"].items():
        for concept, eid in mod["entities"].items():
            impl = {b["component"] for b in ents[eid].get("components", []) if b["mode"] == "implements"}
            via_module = mod["component"] in impl
            via_shared = any(set(shared.get(f"{key}.{concept}", [])) & _capabilities(c) for c in impl)
            assert via_module or via_shared, (key, concept, eid, impl)
            assert not (via_module and via_shared), ("one implementer per concept", concept)
    customer = ents[bp["modules"]["crm"]["entities"]["customer"]]
    assert [b["component"] for b in customer["components"]] == ["core.customer"]


def test_one_concept_binds_one_entity():
    """Intended (#395 review Low): a concept names exactly one Blueprint entity; two concepts never name the same
    entity (that half is a validator cross-rule, BPL-060)."""
    for module in SCHEMA["$defs"]["modules"]["properties"]:
        for concept, ref in SCHEMA["$defs"][f"{module}Module"]["properties"]["entities"]["properties"].items():
            assert ref == {"$ref": "#/$defs/id"}, (module, concept)
    assert any("never name the same entity" in r for r in SCHEMA["x-validator-rules"])


def test_module_validator_rules_say_what_is_implemented():
    """#396 review M3: a module entry in x-validator-rules names its validator codes, so the schema never promises
    a check the validator lacks. BPL-060 built the cross-rules, so no entry or doc line still calls them contract
    text, and each entry names the codes that enforce it."""
    names = ("Modules (", "CRM (", "Projects (", "Manufacturing (", "Marketing (")
    entries = [r for r in SCHEMA["x-validator-rules"] if r.startswith(names)]
    assert entries
    for r in entries:
        assert "BP-MOD-" in r and "contract text until BPL-060" not in r, r[:60]
    assert "contract text until BPL-060" not in DOC[:DOC.index("## Changelog")]
    expected = {"Modules (": ("BP-MOD-011", "BP-MOD-012", "BP-MOD-013", "BP-MOD-014"),
                "CRM (": ("BP-MOD-015",),
                "Projects (": ("BP-MOD-002", "BP-MOD-003", "BP-MOD-016"),
                "Manufacturing (": ("BP-MOD-001", "BP-MOD-004", "BP-MOD-017", "BP-MOD-018"),
                "Marketing (": ("BP-MOD-005", "BP-MOD-006", "BP-MOD-012", "BP-MOD-019", "BP-MOD-020"),
                "Marketing email (": ("BP-MOD-007", "BP-MOD-008", "BP-MOD-020", "BP-MOD-021", "BP-MOD-022")}
    for prefix, codes in expected.items():
        rule = next(r for r in SCHEMA["x-validator-rules"] if r.startswith(prefix))
        for code in codes:
            assert code in rule, (prefix, code)
    marketing = next(r for r in entries if r.startswith("Marketing ("))
    assert "is not checked for resolution" not in marketing


def test_adr_states_the_default_break():
    """#396 review M5: 0.6.0 refuses expression-like string defaults; contracts/README lets a 0.x minor break only
    when the ADR says so."""
    adr = next((C.parent / "docs" / "decisions").glob("ADR-0079-*.md")).read_text(encoding="utf-8")
    assert re.search(r"0\.6\.0 is not purely additive.*`eval:`", adr, re.S)


def test_field_computation_keys_fail_on_property_names_alone():
    """#396 line-by-line review item 22: with `additionalProperties` removed from `field`, the `propertyNames` guard
    alone must still refuse the five computation keys, so the guard is really tested."""
    schema = copy.deepcopy(SCHEMA)
    del schema["$defs"]["field"]["additionalProperties"]
    v = Draft202012Validator(schema)
    spec = json.loads((C / "examples" / "invalid" / "blueprint-modules-field-computation-cases.json").read_text(encoding="utf-8"))
    key_cases = [c for c in spec["cases"] if c["name"] not in ("field-default-eval", "field-default-equals")]
    assert len(key_cases) == 5, [c["name"] for c in key_cases]
    base = load(spec["base"])
    assert not list(v.iter_errors(base))
    for c in key_cases:
        errors = list(v.iter_errors(apply(base, c)))
        assert any("/".join(map(str, e.absolute_path)).startswith(c["expect"]) for e in errors), c["name"]


def test_stock_entry_is_component_only():
    """#397 review H1: Stock Entry posts the stock (not the work order or job card); it is component-only, Tier 3,
    human floor on submit and cancel, and offered to no Blueprint concept."""
    rule = next(r for r in SCHEMA["x-validator-rules"] if r.startswith("Manufacturing ("))
    assert "Stock Entry" in rule and "component-only" in rule
    line = next(l for l in DOC.splitlines() if "Stock Entry" in l and "component-only" in l)
    assert "Tier 3" in line and "submit and cancel" in line
    concepts = SCHEMA["$defs"]["manufacturingModule"]["properties"]["entities"]["properties"]
    assert "stock_entry" not in concepts


@pytest.mark.parametrize("setting,value", [
    ("rm_cost_as_per", "Valuation Rate"), ("backflush_raw_materials_based_on", "BOM"),
    ("backflush_raw_materials_of_subcontract_based_on", "BOM"), ("material_consumption", "0"),
    ("get_rm_cost_from_consumption_entry", "0"), ("add_corrective_operation_cost_in_finished_good_valuation", "0"),
    ("set_op_cost_and_scrap_from_sub_assemblies", "0"), ("update_bom_costs_automatically", "0"),
])
def test_engine_manufacturing_settings_are_listed_with_value(setting, value):
    """#397 review M2: every valuation-shaping engine setting is named with its pinned default, locked by the
    component, Tier 3 with an accountant sign-off."""
    row = next((l for l in DOC.splitlines() if l.startswith(f"| `{setting}`")), None)
    assert row and f"`{value}`" in row, setting


def test_subcontracting_names_its_purchase_order_source():
    """#397 review M5: the engine's Subcontracting Order requires a purchase order."""
    assert re.search(r"Subcontracting Order requires a `purchase_order`.*`purchasing\.purchase_order`", DOC)


def _marketing_doc():
    return DOC[DOC.index("## Module `marketing`"):DOC.index("## Changelog")]


EMAIL_CONNECTORS = {"email.ses", "email.postmark", "email.sendgrid", "email.mailgun"}


def test_tracking_text_follows_dsc025_review():
    """BPL-066 review M2 and M3: tracking cites Q-764 not LEG-012, covers the click rewrite, keeps open tracking off
    until DSC-026's consent gate, and the A/B winner metric has no `opens` until Q-732 is answered."""
    text = _marketing_doc()
    tracking = text[text.index("- **Tracking.**"):text.index("- **Send-time scheduling.**")]
    assert "LEG-012" not in tracking and "Q-764" in tracking
    schema_text = json.dumps(SCHEMA["$defs"]["marketingModule"]["properties"]["channels"]["properties"]["email"])
    assert "LEG-012" not in schema_text and "Q-764" in schema_text
    assert SCHEMA["$defs"]["emailAbTest"]["properties"]["winnerRule"]["properties"]["metric"]["enum"] == ["clicks", "conversions"]


def test_open_tracking_and_cross_channel_stop_wait_for_their_rows():
    """#412 line-by-line items 6 to 8: open tracking cannot be switched on until DSC-026 builds the consent gate, and
    the cross-channel STOP is stated as proposed (Q-725), never as an enforced rule."""
    m = SCHEMA["$defs"]["marketingModule"]["properties"]
    assert m["channels"]["properties"]["email"]["properties"]["tracking"]["properties"]["opens"]["const"] is False
    consent = m["consent"]["description"]
    assert "Proposed, not enforced yet" in consent and "Q-725" in consent
    rule = next(r for r in SCHEMA["x-validator-rules"] if r.startswith("Marketing email"))
    assert "winner metric opens" not in rule and "proposed, not enforced yet (Q-725)" in rule


def test_marketing_email_follows_dsc025():
    """BPL-066: email is back in 0.9.0 on a DSC-025 connector; the engine's Email Campaign scheduler never sends."""
    props = SCHEMA["$defs"]["marketingModule"]["properties"]
    assert "email" in props["channels"]["properties"] and "email_campaign" in props["entities"]["properties"]
    assert set(SCHEMA["x-email-connectors"]) == EMAIL_CONNECTORS
    connector = json.loads((C / "connector-email.schema.json").read_text(encoding="utf-8"))
    assert EMAIL_CONNECTORS <= set(re.findall(r"email\.[a-z_]+", json.dumps(connector)))
    bp = load("blueprint-modules-minimal.json")
    ref = bp["modules"]["marketing"]["channels"]["email"]["integration"]
    assert next(i for i in bp["integrations"] if i["id"] == ref)["connector"] in EMAIL_CONNECTORS
    text = _marketing_doc()
    for phrase in ("channel `email`", "cross-channel", "EML-004", "EML-006", "RFC 8058", "never sends a marketing email",
                   "Q-764", "click rewrite", "DSC-026", "UNVERIFIED", "No model picks the winner", "quiet hours", "no AI timing"):
        assert phrase in text, phrase


def _email_defs():
    names = ("emailBlock", "emailTemplate", "emailTemplateVariant", "emailAbTest")
    return [SCHEMA["$defs"][n] for n in names]


def test_email_templates_use_brand_tokens_only():
    """BPL-066: no colour, font or CSS value in a template, only token roles from docs/brand/tokens."""
    keys = {k.lower() for d in _email_defs() for k in _property_names(d, set())}
    assert not {k for k in keys if any(t in k for t in ("color", "colour", "font", "css", "style_", "hex", "html"))}
    tokens = json.loads((C.parent / "docs" / "brand" / "tokens" / "tokens.json").read_text(encoding="utf-8"))
    css = (C.parent / "docs" / "brand" / "tokens" / "tokens.css").read_text(encoding="utf-8")
    assert set(SCHEMA["$defs"]["emailTone"]["enum"]) <= set(tokens["color"]["light"])
    for style in SCHEMA["$defs"]["emailTextStyle"]["enum"]:
        assert f"--text-{style}-size" in css, style


def test_email_block_types():
    """Saved reusable blocks: text, image, button, product, divider; a template may also reference a saved block."""
    types = {b["properties"]["type"]["const"] for b in SCHEMA["$defs"]["emailBlock"]["oneOf"]}
    assert types == {"text", "image", "button", "product", "divider", "saved"}


def test_email_tracking_is_off_by_default():
    tracking = SCHEMA["$defs"]["marketingModule"]["properties"]["channels"]["properties"]["email"]["properties"]["tracking"]
    assert all(v["default"] is False for v in tracking["properties"].values())
    assert set(tracking["properties"]) == {"opens", "clicks"}


def test_marketing_send_rules_are_stated():
    """#398 review M3, M4, H2 and Low 10: draft-only records and a human release bound to audience, content and
    schedule; a contact's STOP stays binding; segment membership is computed by code and untrusted for models."""
    text = _marketing_doc()
    for phrase in ("draft-only", "frozen recipient list", "content hash", "voids the approval",
                   "stays binding", "computed by code", "data_class", "never agent-creatable"):
        assert phrase in text, phrase
    rule = next(r for r in SCHEMA["x-validator-rules"] if r.startswith("Marketing ("))
    assert "BP-MOD-005" in rule and "BP-MOD-020" in rule


def test_subcontracting_receipt_role_grant_is_the_human_floor():
    """#397 line-by-line review item 6, rule (a): Blueprint roles may hold submit and cancel on the Subcontracting
    Receipt; that grant is the human floor and the component posts. Doc, schema rule, example and BPL-060 agree."""
    rule = next(r for r in SCHEMA["x-validator-rules"] if r.startswith("Manufacturing ("))
    assert "Blueprint roles may hold submit and cancel" in rule and "human floor" in rule
    assert "the subcontracting receipt is the same" not in rule
    line = next(l for l in DOC.splitlines() if l.startswith("- **Subcontracting Receipt"))
    assert "`submit` and `cancel`" in line and "human floor" in line and "BPL-060" in line
    ex = json.loads((C / "examples" / "blueprint-modules-minimal.json").read_text(encoding="utf-8"))
    owner = next(r for r in ex["roles"] if r["function"] == "owner")
    grant = next(p for p in owner["permissions"] if p["entity"] == "subcontracting_receipt")
    assert {"submit", "cancel"} <= set(grant["actions"])
    plan = (C.parent / "docs" / "PLAN.md").read_text(encoding="utf-8")
    row = next(l for l in plan.splitlines() if l.startswith("| BPL-060 |"))
    assert "CRM, projects, manufacturing and marketing modules" in row and "`subcontracting_receipt`" in row


def test_subcontracting_receipt_role_grant_is_not_the_whole_posting_policy():
    """#397 partner review 2026-12-05 Medium: the role grant only authorizes initiation. Submit is R2 (approval
    above a tenant limit) and cancelling a posted receipt is R4 (second eligible human, step-up) in the
    action-policy table; doc, schema rule and BPL-058 must say so."""
    rule = next(r for r in SCHEMA["x-validator-rules"] if r.startswith("Manufacturing ("))
    line = next(l for l in DOC.splitlines() if l.startswith("- **Subcontracting Receipt"))
    plan = (C.parent / "docs" / "PLAN.md").read_text(encoding="utf-8")
    bpl058 = next(l for l in plan.splitlines() if l.startswith("| BPL-058 |"))
    for text in (rule, line, bpl058):
        assert "R2" in text and "R4" in text and "action-policy table" in text
        assert "second" in text and "step-up" in text


def test_rigid_fields_description_says_manufacturing_types_are_in_the_file():
    """#397 re-check: the manufacturing record types are in engine-rigid-fields.json on this PR."""
    rigid = json.loads((C / "engine-rigid-fields.json").read_text(encoding="utf-8"))
    assert "live in the manufacturing Blueprint PR" not in rigid["description"]
    assert "manufacturing BPL-058" in rigid["description"]


def _anchored_patterns(node, path=(), skip=False):
    """Every string schema with a `$`-anchored `pattern` that is a positive check (not under `not` or `if`)."""
    if isinstance(node, dict):
        pat = node.get("pattern")
        if not skip and isinstance(pat, str) and pat.endswith("$"):
            yield path, node
        for k, v in node.items():
            yield from _anchored_patterns(v, path + (k,), skip or k in ("not", "if"))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _anchored_patterns(v, path + (i,), skip)


def test_every_anchored_pattern_refuses_control_characters():
    """#616 review Medium 1 (BPL-066): the validator runs `pattern` through Python re.search, where `$` also
    matches before a final newline, so every anchored pattern carries `noControlChars` beside it."""
    found = list(_anchored_patterns(SCHEMA))
    assert len(found) > 20
    missing = ["/".join(map(str, p)) for p, n in found if n.get("$ref") != "#/$defs/noControlChars"]
    assert not missing, missing


def test_anchored_patterns_use_no_unicode_aware_shorthand():
    """#643 line-by-line item 4: in Python re, `\\d`, `\\w` and `\\s` match non-ASCII digits, letters and spaces too;
    a positive pattern spells its ASCII class out (a negated class may still use `\\s`)."""
    bad = []
    for p, n in _anchored_patterns(SCHEMA):
        outside = re.sub(r"\[\^(?:\\.|[^\]])*\]", "", n["pattern"])
        if re.search(r"\\[dwDWsS]", outside):
            bad.append("/".join(map(str, p)))
    assert not bad, bad


@pytest.mark.parametrize("name,value", [("timeOfDay", "1٠:00"), ("timeOfDay", "10:0٥"), ("semver", "1.٢.0"),
                                        ("semver", "0.1.0-rc٣")])
def test_ascii_digits_only(name, value):
    v = Draft202012Validator({"$ref": f"#/$defs/{name}", "$defs": SCHEMA["$defs"]})
    assert v.is_valid({"timeOfDay": "10:00", "semver": "1.2.0-rc3"}[name])
    assert not v.is_valid(value), value


def test_schema_has_no_duplicate_keys():
    """Adding `$ref` beside `pattern` must not shadow an existing `$ref` (json.loads keeps the last duplicate)."""
    def hook(pairs):
        keys = [k for k, _ in pairs]
        assert len(keys) == len(set(keys)), keys
        return dict(pairs)
    json.loads((C / "blueprint.schema.json").read_text(encoding="utf-8"), object_pairs_hook=hook)


HEADER_PATHS = ("/modules/marketing/channels/email/sender/fromName/en",
                "/modules/marketing/emailTemplates/0/variants/0/subject",
                "/modules/marketing/emailTemplates/0/variants/0/preheader",
                "/modules/marketing/abTests/0/variants/0/subject/en")


@pytest.mark.parametrize("pointer", HEADER_PATHS)
@pytest.mark.parametrize("cp", [0x202A, 0x202B, 0x202C, 0x202D, 0x202E, 0x2066, 0x2067, 0x2068, 0x2069])
def test_header_text_refuses_direction_overrides(pointer, cp):
    """#616 review Low 8 (BPL-066): embedding, override and isolate controls spoof a display name; refused in
    header-bound text."""
    doc = apply(load("blueprint-modules-minimal.json"), {"set": {pointer: "Offer" + chr(cp) + "x"}})
    assert not V.is_valid(doc)


@pytest.mark.parametrize("pointer", HEADER_PATHS)
@pytest.mark.parametrize("cp", [0x200B, 0x2060, 0x2064, 0xFEFF, 0x00AD, 0x206A, 0x206F])
def test_header_text_refuses_other_invisible_format_characters(pointer, cp):
    """#643 line-by-line item 6: zero-width space, word joiner and invisible operators, BOM, soft hyphen and the
    deprecated U+206A to U+206F are refused in header-bound text."""
    doc = apply(load("blueprint-modules-minimal.json"), {"set": {pointer: "Offer" + chr(cp) + "x"}})
    assert not V.is_valid(doc)


@pytest.mark.parametrize("pointer", HEADER_PATHS)
@pytest.mark.parametrize("text", [chr(0x200C), chr(0x200F) + chr(0x200E), " ", chr(0x200D) + " "])
def test_header_text_needs_a_visible_character(pointer, text):
    """#643 line-by-line item 6: a From name or subject made only of marks or spaces passes minLength but shows nothing."""
    doc = apply(load("blueprint-modules-minimal.json"), {"set": {pointer: text}})
    assert not V.is_valid(doc)


@pytest.mark.parametrize("pointer", HEADER_PATHS)
@pytest.mark.parametrize("cp", [0x200C, 0x200D, 0x200E, 0x200F, 0x061C])
def test_header_text_keeps_arabic_marks(pointer, cp):
    """ZWNJ, ZWJ, LRM, RLM and ALM are needed in Arabic text and stay allowed."""
    doc = apply(load("blueprint-modules-minimal.json"), {"set": {pointer: "عرض" + chr(cp) + "خاص"}})
    errors = [e.message for e in V.iter_errors(doc)]
    assert not errors, errors


def test_https_link_refuses_markup_characters():
    """#616 review Medium 3 (BPL-066): an href never carries a quote, angle bracket or backslash."""
    link = SCHEMA["$defs"]["httpsLink"]
    v = Draft202012Validator({**link, "$defs": SCHEMA["$defs"]})
    for ok in ("https://example.com/offer?utm_source=news", "https://shop.example:8443/a/b?q=1&r=%20#top",
               "https://example.com", "https://xn--mgbh0fb.example/offer", "https://example.com/it's"):
        assert v.is_valid(ok), ok
    for bad in ('https://a.example/"x', "https://a.example/<x", "https://a.example/>x", "https://a.example\\@b",
                "https://a.example/`x", "https://a.example/x\n"):
        assert not v.is_valid(bad), bad


@pytest.mark.parametrize("bad", ["https://user@evil.example/", "https://bank.example:pw@evil.example/",
                                 "https:///path", "https://", "https://.example/", "https://-a.example/",
                                 "https://a.example/x" + chr(0x200B), "https://a.example/" + chr(0x202E) + "fdp.exe",
                                 "https://a" + chr(0x0430) + ".example/", "https://a.example/x y"])
def test_https_link_needs_a_visible_ascii_host_and_no_user_info(bad):
    """#643 line-by-line item 5: no user-info part, a host is required, and only visible ASCII URL characters."""
    v = Draft202012Validator({**SCHEMA["$defs"]["httpsLink"], "$defs": SCHEMA["$defs"]})
    assert not v.is_valid(bad), bad


def test_render_escaping_rule_is_stated():
    """#616 review Medium 3 (BPL-066): the contract states how tenant text is rendered and names its owning rows."""
    line = next(l for l in DOC.splitlines() if l.startswith("- **Rendering tenant text"))
    for phrase in ("HTML-escapes", "`text`", "`label`", "`alt`", "subject", "preheader", "product field values",
                   "never evaluated as a template", "unknown placeholder", "refused", "BPL-059", "BPL-060",
                   "DSC-026", "UNVERIFIED"):
        assert phrase in line, phrase
    assert "BPL-059 (the partner's)" in line and "BPL-060 (Eldon's)" in line and "DSC-026 (Eldon's)" in line
    assert "partner's agreement" in line


def test_bare_relation_filter_rule_holds():
    """#616 review Low 4 (#643 line-by-line item 1): the validator row-checks a bare relation id against its target;
    the contract states it as a rule, not a later duty."""
    seg = next(l for l in DOC.splitlines() if l.startswith("- `segments[]`"))
    assert "A filter on a bare relation id" in seg and "needs a permission row on the relation's target" in seg
    assert "point at different entities, every role of the segment needs a permission row on both" in seg
    rule = next(r for r in SCHEMA["x-validator-rules"] if r.startswith("Marketing ("))
    assert "bare relation id" in rule
