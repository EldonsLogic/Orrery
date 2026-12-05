"""BPL-067: the module template manifest stays valid and its checklist stays complete."""
import json
from pathlib import Path

import jsonschema

ROOT = Path(__file__).resolve().parents[4]
TPL = ROOT / "services" / "blueprint" / "module_template"


def test_manifest_valid_against_contract():
    schema = json.loads((ROOT / "contracts" / "component.manifest.schema.json").read_text())
    manifest = json.loads((TPL / "component.manifest.json").read_text())
    jsonschema.validate({k: v for k, v in manifest.items() if k != "$schema"}, schema)


def test_template_certification_level_is_draft():
    # "tested" means all blocking tests pass in CI; the template's own tests do not exist yet, so a copy must start as draft.
    manifest = json.loads((TPL / "component.manifest.json").read_text())
    assert manifest["certification"]["level"] == "draft"


def test_manifest_is_bilingual_and_names_isolation_and_field_tests():
    m = json.loads((TPL / "component.manifest.json").read_text())
    assert m["name"]["ar"] and m["name"]["en"]
    assert m["i18n"]["locales"] == ["ar", "en"]
    ids = {t["id"] for t in m["tests"]}
    assert {"isolation", "field_permissions"} <= ids


def test_checklist_covers_the_row():
    text = (TPL / "exit-checklist.md").read_text().lower()
    for item in ("load budget", "string parity", "no engine names", "egyptian and gulf", "isolation", "reconciliation", "field-level permission"):
        assert item in text


def test_template_text_has_no_engine_names():
    for p in TPL.iterdir():
        if p.is_file():
            body = p.read_text().lower()
            assert "frappe" not in body and "erpnext" not in body
