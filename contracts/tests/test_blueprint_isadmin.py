"""BPL-081: role isAdmin also covers tenant memory admin (ADR-0091 item 2, Q-791 (1)).

The company-scope rule is enforced by the gateway (ADR-0091); the schema stays a boolean and carries the
meaning in its description and version. Run: python3 -m pytest contracts/tests -q (needs jsonschema).
"""
import json
import re
from pathlib import Path

C = Path(__file__).resolve().parent.parent
SCHEMA = json.loads((C / "blueprint.schema.json").read_text(encoding="utf-8"))
README = (C / "README.md").read_text(encoding="utf-8")
ROLE = SCHEMA["$defs"]["role"]["properties"]["isAdmin"]


def test_description_keeps_old_powers():
    d = ROLE["description"].lower()
    assert "branding" in d and "blueprint change" in d
    assert "at least one role must be admin" in d


def test_description_covers_memory_admin_with_company_scope():
    d = ROLE["description"].lower()
    assert "memory admin" in d
    assert "company" in d and "scope" in d
    assert "step-up" in d and "gateway" in d


def test_description_states_the_rule_not_a_status():
    d = ROLE["description"]
    assert "ADR-0047" not in d and "Accepted" not in d and "nothing is active" not in d


def test_still_a_plain_boolean_default_false():
    assert ROLE["type"] == "boolean" and ROLE["default"] is False
    assert set(ROLE) == {"type", "default", "description"}


def test_version_bumped_and_in_sync():
    assert SCHEMA["version"] == "0.6.0"
    assert SCHEMA["$id"].endswith(":0.6.0")
    row = next(l for l in README.splitlines() if "blueprint.schema.json" in l and l.startswith("| 1 |"))
    assert row.rstrip().endswith("| 0.6.0 |")


ADR = C.parent / "docs" / "decisions" / "ADR-0095-blueprint-0-6-0-isadmin-covers-memory-admin.md"


def test_adr_records_the_change():
    text = ADR.read_text(encoding="utf-8")
    assert "BPL-081" in text and "BPL-070" not in text
    assert re.search(r"0\.5\.0.*0\.6\.0", text, re.S) and "ADR-0091" in text and "Q-791" in text


def test_adr_names_the_scope_guard_owner_wording_row_and_link():
    text = ADR.read_text(encoding="utf-8")
    assert "OPR-023" in text and "branch-scoped" in text and "scope.type" in text
    assert "BPL-082" in text and "owner approval" in text.lower()
    assert "pull/532" in text


def test_no_stale_row_id_in_this_change():
    assert "BPL-070" not in ROLE["description"]
    assert "BPL-070" not in (C / "blueprint-modules.md").read_text(encoding="utf-8")
