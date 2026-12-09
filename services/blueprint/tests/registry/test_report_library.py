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
READS = {   # the entity component each report reads (template `entity`; stock on hand has none and reads the stock ledger)
    "sales_overview": {"core.sales_order.entities"},
    "receivables_aging": {"core.sales_invoice.entities"},
    "payables_aging": {"purchasing.purchase_invoice.entities"},
    "stock_on_hand": {"stock.ledger.entities"},
    "vat_summary": {"core.sales_invoice.entities", "purchasing.purchase_invoice.entities"},
    "my_orders": {"core.sales_order.entities"},
}


def template_reports():
    return {r["id"]: r for r in json.loads(TEMPLATE.read_text(encoding="utf-8"))["reports"]}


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
    assert {q["capability"] for q in m["requires"]} == READS[rid]
    assert m["kind"] == "configurable" and m["parameters"] == []
    # PR #631 review items 3 and 4: the description says only what the file does
    assert f"Declares the report artifact `{rid}`" in m["description"] and "Computes no figure." in m["description"]
    assert "semantic layer" not in m["description"] and "ships the report definition" not in m["description"]
    assert m["i18n"]["locales"] == ["ar", "en"]
    assert m["dataHandling"]["sendsDataToModels"] is False
    assert any(t["path"] == "services/blueprint/tests/registry/test_report_library.py" and t["blocking"] for t in m["tests"])


def test_the_template_references_every_report_component():
    uses = {c["id"]: c for c in json.loads(TEMPLATE.read_text(encoding="utf-8"))["components"]}
    for cid, m in library().items():
        assert cid in uses, cid
        assert uses[cid]["versionRange"] == "^0.1.0" and uses[cid]["provenance"]["source"] == "template"
        assert m["version"] == "0.1.0"


def test_only_the_vat_summary_is_flagged_as_touching_tax():
    flagged = {cid for cid, m in library().items() if m["certification"]["touchesLedgerOrTax"]}
    assert flagged == {"reports.vat_summary"}
    # vetted, not self-certified: the library ships them tested; certified copies exist only inside tests
    assert {m["certification"]["level"] for m in library().values()} == {"tested"}
