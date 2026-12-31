"""BPL-073: the six report components of the SME (trading and distribution) template are library manifests that pass
admission, cover exactly the template's reports, compute nothing and declare the entity components they read."""
import json
from pathlib import Path

import pytest

from registry import Registry
from registry_helpers import REGISTRY_DIR, codes

REPO = Path(__file__).resolve().parents[4]
LIBRARY = REPO / "services" / "blueprint" / "library" / "reports"
TEMPLATE = REPO / "services" / "discovery" / "templates" / "trading-distribution" / "blueprint.template.json"
REPORT_IDS = ("sales_overview", "receivables_aging", "payables_aging", "stock_on_hand", "vat_summary", "my_orders")
# PR #631 partner review L2: the entity capability each report reads comes from the template's `entity` where one is set.
# Template entity -> component that owns it. Stock on hand names no entity and reads the stock ledger; the VAT summary
# also reads purchase invoices (input VAT), which the template's single `entity` cannot name.
ENTITY_COMPONENT = {"sales_order": "core.sales_order", "sales_invoice": "core.sales_invoice",
                    "purchase_invoice": "purchasing.purchase_invoice"}
EXTRA_READS = {"stock_on_hand": {"stock.ledger.entities"}, "vat_summary": {"purchasing.purchase_invoice.entities"}}


def template_reports():
    return {r["id"]: r for r in json.loads(TEMPLATE.read_text(encoding="utf-8"))["reports"]}


def expected_reads(rid):
    entity = template_reports()[rid].get("entity")
    return ({f"{ENTITY_COMPONENT[entity]}.entities"} if entity else set()) | EXTRA_READS.get(rid, set())


def library():
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(LIBRARY.glob("*.json"))}


def test_the_library_folder_passes_admission_on_its_own():
    reg = Registry.load(LIBRARY)
    assert reg.ok and codes(reg.issues, "error") == []
    assert reg.list_components() == sorted(f"reports.{r}" for r in REPORT_IDS)


def test_with_the_entity_components_every_requirement_resolves_in_strict_mode():
    reg = Registry.load(REGISTRY_DIR)
    merged = Registry.from_manifests([reg.get(c, v) for c in reg.list_components() for v in reg.versions(c)]
                                     + list(library().values()), strict=True)
    assert merged.ok and merged.issues == []


def test_one_component_per_template_report_and_nothing_else():
    assert set(template_reports()) == set(REPORT_IDS)
    provided = {}
    for cid, m in library().items():
        refs = [a["ref"] for p in m["provides"] for a in p["artifacts"]]
        assert [a["type"] for p in m["provides"] for a in p["artifacts"]] == ["report"], cid   # no function, metric or tool
        assert cid == f"reports.{refs[0]}" and len(refs) == 1
        provided[refs[0]] = cid
    assert set(provided) == set(REPORT_IDS)


@pytest.mark.parametrize("rid", REPORT_IDS)
def test_names_match_the_template_and_requirements_match_what_the_report_reads(rid):
    m, r = library()[f"reports.{rid}"], template_reports()[rid]
    assert m["name"] == r["labels"]
    assert {q["capability"] for q in m["requires"]} == expected_reads(rid)
    assert m["kind"] == "configurable" and m["parameters"] == []
    # PR #631 review items 3 and 4: the description says only what the file does
    assert f"Declares the report artifact `{rid}`" in m["description"] and "Computes no figure." in m["description"]
    assert "semantic layer" not in m["description"] and "ships the report definition" not in m["description"]
    # partner review L2: the old VAT claim that the engine and tax components compute the figures stays out
    assert "tax components compute" not in m["description"] and "figures the engine" not in m["description"]
    assert m["i18n"]["locales"] == ["ar", "en"]
    assert m["dataHandling"]["sendsDataToModels"] is False
    assert any(t["path"] == "services/blueprint/tests/registry/test_report_library.py" and t["blocking"] for t in m["tests"])


def test_the_template_references_every_report_component():
    uses = {c["id"]: c for c in json.loads(TEMPLATE.read_text(encoding="utf-8"))["components"]}
    for cid, m in library().items():
        assert cid in uses, cid
        assert uses[cid]["versionRange"] == "^0.1.0" and uses[cid]["provenance"]["source"] == "template"
        assert m["version"] == "0.1.0"


def fixture_components():
    reg = Registry.load(REGISTRY_DIR)
    return [reg.get(c, v) for c in reg.list_components() for v in reg.versions(c)]


def test_a_report_reading_a_rigid_component_is_flagged_as_touching_ledger_or_tax():
    """PR #631 partner review M1, Q-59 (fail closed): a report on an entity owned by a rigid component sets
    `touchesLedgerOrTax`. Today that is receivables aging, payables aging, stock on hand and the VAT summary."""
    rigid_caps = {p["capability"] for m in fixture_components() if m["kind"] == "rigid" for p in m["provides"]}
    for cid, m in library().items():
        reads_rigid = any(q["capability"] in rigid_caps for q in m["requires"])
        assert m["certification"]["touchesLedgerOrTax"] is reads_rigid, cid
    flagged = {cid for cid, m in library().items() if m["certification"]["touchesLedgerOrTax"]}
    assert flagged == {"reports.receivables_aging", "reports.payables_aging", "reports.stock_on_hand", "reports.vat_summary"}
    # vetted, not self-certified: the library ships them tested; certified copies exist only inside tests
    assert {m["certification"]["level"] for m in library().values()} == {"tested"}


VAT_FIGURES = ("vat.output_vat", "vat.input_vat", "vat.net_payable")


def test_the_vat_summary_stays_tested_until_it_requires_its_calculation_authority():
    """PR #631 partner review M2, Q-848: gap analysis matches a report by artifact name only, so a certified VAT summary
    would pass go-live with no provider of its figures. It may not go above `tested` until it requires the calculation
    authority's capability for output VAT, input VAT and net payable."""
    m = library()["reports.vat_summary"]
    required = {q["capability"] for q in m["requires"]}
    if m["certification"]["level"] != "tested":
        assert set(VAT_FIGURES) <= required, "reports.vat_summary is above tested without its VAT calculation authority"
    assert m["certification"]["level"] == "tested"   # today no authority exists (Q-848), so it stays tested


@pytest.mark.parametrize("path", [TEMPLATE, REPO / "services/blueprint/fixtures/trading-distribution.blueprint.json", REPO / "contracts/examples/blueprint-trading-minimal.json"],
                         ids=lambda p: p.name)
def test_no_report_of_ours_carries_a_filter(path):
    """Nothing applies one: the engine gets it written empty and the report builder refuses it (Q-961). The one filter that is applied, a
    branch, is asked for in the chat and saved there (ADR-0168)."""
    reports = json.loads(path.read_text(encoding="utf-8"))["reports"]
    assert reports and [r["id"] for r in reports if "filters" in r] == []
