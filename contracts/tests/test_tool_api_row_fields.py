"""OPR-004 (ADR-0153, Proposed): Tool API 0.7.0 states that field rules hold for the rows inside a record, and what the
audit record says about roles.

Run: python3 -m pytest contracts/tests -q
"""
from pathlib import Path

C = Path(__file__).resolve().parent.parent
LINES = (C / "tool-api.md").read_text(encoding="utf-8").splitlines()


def _line(start):
    found = [x for x in LINES if x.startswith(start)]
    assert len(found) == 1, start
    return found[0]


def test_field_access_names_the_fields_of_rows():
    row = _line("| `field_access` |")
    assert "Since 0.7.0" in row and "`<relation>.<field>`" in row and "`TAPI-REF-001`" in row and "ADR-0153" in row
    assert (C.parent / "docs/decisions/ADR-0153-who-may-call-which-tool.md").is_file()


def test_sets_in_an_older_format_are_refused():
    row = _line("The stored set is ")
    assert "`0.3.0` since `field_access` names the fields of rows" in row and "`TAPI-SHAPE-003`" in row


def test_step_5_covers_rows_filters_order_and_every_role():
    step = _line("5. Check field-level")
    assert "on the rows inside it, in arguments, filters, order and results" in step and "one of the caller's roles" in step


def test_audit_fields_keep_the_claim_apart_from_the_loaded_roles():
    fields = _line("`audit_id`, `ts`,")
    assert "`role_ids` (the roles loaded in section 4 step 2, empty when none were)" in fields and "`claimed_role_ids`" in fields
