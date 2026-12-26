#!/usr/bin/env python3
"""Contracts check: every schema under contracts/ is a valid JSON Schema (draft 2020-12), every example
validates against its schema, and cross-file $refs resolve. Needs `jsonschema` (see services/blueprint/requirements.txt).
"""
import json
import sys
from decimal import Decimal
from pathlib import Path

try:
    from jsonschema import Draft202012Validator
    from referencing import Registry, Resource
    from referencing.jsonschema import DRAFT202012
except ImportError:
    print("jsonschema with referencing is required: pip install -r services/blueprint/requirements.txt")
    sys.exit(2)

ROOT = Path(__file__).resolve().parent.parent
C = ROOT / "contracts"
# example glob -> schema file
BLUEPRINT = "blueprint.schema.json"  # its examples are checked against the version each one names (ADR-0144)
PAIRS = [("examples/blueprint-*.json", BLUEPRINT),
         ("examples/compiled-artifact-*.json", "compiled-artifact.schema.json"),
         ("examples/model-call-*.json", "model-call.schema.json"),
         ("examples/country-pack-record-*.json", "country-pack-record.schema.json"),
         ("examples/country-pack-index-*.json", "country-pack-index.schema.json"),
         ("examples/country-pack-pin-*.json", "country-pack-pin.schema.json"),
         ("examples/country-pack-change-record-*.json", "country-pack-change-record.schema.json"),
         ("examples/country-pack-registry-row-*.json", "country-pack-registry-row.schema.json"),
         ("examples/country-pack-floor-*.json", "country-pack-floor.schema.json"),
         ("examples/payments-*.json", "connector-payments.schema.json"),
         ("examples/connector-email-*.json", "connector-email.schema.json"),
         ("examples/connector-messaging-*.json", "connector-messaging.schema.json")]
# invalid example glob -> schema file: every match must FAIL its schema (negative tests)
# schemas whose examples load non-integers as Decimal, so `10.0` is not an integer (connector-payments.md 1.3)
STRICT_NUMBERS = {"connector-payments.schema.json"}


def load_example(path, schema_name):
    text = path.read_text(encoding="utf-8")
    return json.loads(text, parse_float=Decimal) if schema_name in STRICT_NUMBERS else json.loads(text)


INVALID_PAIRS = [("examples/invalid/country-pack-record-*.json", "country-pack-record.schema.json"),
                 ("examples/invalid/country-pack-index-*.json", "country-pack-index.schema.json"),
                 ("examples/invalid/country-pack-pin-*.json", "country-pack-pin.schema.json"),
                 ("examples/invalid/country-pack-change-record-*.json", "country-pack-change-record.schema.json"),
                 ("examples/invalid/country-pack-registry-row-*.json", "country-pack-registry-row.schema.json"),
                 ("examples/invalid/country-pack-floor-*.json", "country-pack-floor.schema.json"),
                 ("examples/invalid/payments-*.json", "connector-payments.schema.json"),
                 ("examples/invalid/connector-email-*.json", "connector-email.schema.json"),
                 ("examples/invalid/connector-messaging-*.json", "connector-messaging.schema.json")]


def main():
    errors = []
    schemas = sorted(C.rglob("*.schema.json"))
    registry = Registry()
    for f in schemas:
        data = json.loads(f.read_text(encoding="utf-8"))
        try:
            Draft202012Validator.check_schema(data)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{f.relative_to(ROOT)}: invalid schema: {exc}")
            continue
        res = Resource.from_contents(data, default_specification=DRAFT202012)
        registry = registry.with_resource(f.resolve().as_uri(), res)
        if "$id" in data:
            registry = registry.with_resource(data["$id"], res)
    versions = json.loads((C / "blueprint-versions.json").read_text(encoding="utf-8"))["versions"]
    for pattern, schema_name in PAIRS:
        sf = C / schema_name
        if not sf.exists():
            errors.append(f"missing schema {schema_name}")
            continue
        for ex in sorted(C.glob(pattern)):
            doc = load_example(ex, schema_name)
            if schema_name == BLUEPRINT:
                named = doc.get("meta", {}).get("schemaVersion")
                sf = next((C / r["schema"] for r in versions if r["schemaVersion"] == named), None)
                if sf is None:
                    errors.append(f"{ex.relative_to(ROOT)}: meta.schemaVersion is not listed in blueprint-versions.json")
                    continue
            validator = Draft202012Validator(json.loads(sf.read_text(encoding="utf-8")), registry=registry)
            for e in validator.iter_errors(doc):
                errors.append(f"{ex.relative_to(ROOT)}: {'/'.join(map(str, e.absolute_path))}: {e.message[:160]}")
    for pattern, schema_name in INVALID_PAIRS:
        validator = Draft202012Validator(json.loads((C / schema_name).read_text(encoding="utf-8")), registry=registry)
        matches = sorted(C.glob(pattern))
        if not matches:
            errors.append(f"no invalid examples for {schema_name}")
        for ex in matches:
            if validator.is_valid(load_example(ex, schema_name)):
                errors.append(f"{ex.relative_to(ROOT)}: invalid example unexpectedly validates")
    # Q-755: PinSource returns the floor's indexDigest and the loader refuses index_equivocation; the floor schema and
    # the store doc must both say so (a drift back to "minIndexSeq only" fails here).
    floor_rules = " ".join(json.loads((C / "country-pack-floor.schema.json").read_text(encoding="utf-8")).get("x-validator-rules", []))
    store_doc = (C / "country-pack-store.md").read_text(encoding="utf-8")
    if "PinSource returns minIndexSeq and indexDigest" not in floor_rules or "index_equivocation" not in floor_rules:
        errors.append("country-pack-floor.schema.json: x-validator-rules must say PinSource returns minIndexSeq and indexDigest and the loader refuses index_equivocation")
    if "`{siteClass, pin, minIndexSeq, indexDigest, cohort}`" not in store_doc:
        errors.append("country-pack-store.md: PinSource result must be {siteClass, pin, minIndexSeq, indexDigest, cohort}")
    for e in errors:
        print(e)
    print(f"Contracts OK ({len(schemas)} schemas)" if not errors else f"Contracts FAILED ({len(errors)})")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
