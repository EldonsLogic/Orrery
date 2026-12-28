"""OPR-004 (ADR-0153, Proposed): Tool API 0.10.0 states that field rules hold for the rows inside a record, and what the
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
    assert "Since 0.10.0" in row and "`<relation>.<field>`" in row and "`TAPI-REF-001`" in row and "ADR-0153" in row
    assert (C.parent / "docs/decisions/ADR-0153-who-may-call-which-tool.md").is_file()


def test_every_get_says_which_records_no_tool_reads():
    row = _line("| `field_access` |")
    assert "Every `<entity>.get` also has `unread_by_role: {role: [entity ids]}`, `{}` when there is nothing to say" in row
    assert "A set with a `get` that lacks it is refused (`TAPI-SHAPE-004`)" in row


def test_an_answer_in_the_wrong_form_is_refused():
    step = _line("5. Check field-level")
    assert "does not have the form of the tool's `output_schema`" in step and "is refused as a whole" in step
    assert "A read then answers `permission_denied`." in step and "`engine_error` with `details.outcome` `unknown`" in step
    assert "never when `details.outcome` is `unknown`" in _line("| `engine_error` |")


def test_a_value_made_through_a_link_holds_back_every_figure():
    assert "made through a link to a record that none of their tools reads (`x-made-of`), gets no figure" in _line("4. For each report")


def test_sets_in_an_older_format_are_refused():
    row = _line("The stored set is ")
    assert "`0.3.0` since `field_access` names the fields of rows and `x-rows-of` what they are made of, and `x-made-of` says it for each field" in row and "`TAPI-SHAPE-003`" in row


def test_each_table_of_rows_says_what_its_rows_are_made_of():
    row = _line("| `x-rows-of` in `output_schema` |")
    assert "since 0.10.0" in row and "ADR-0153" in row and "`TAPI-SHAPE-005`" in row
    assert "one of the caller's roles hides on `<entity>.get`" in row and "whichever role gives the document" in row


def test_each_field_says_what_it_is_made_of():
    row = _line("| `x-made-of` in `output_schema` |")
    assert "since 0.10.0" in row and "ADR-0153" in row and "`TAPI-SHAPE-005`" in row and "`computed.inputs`" in row
    assert "A value made of something hidden from the caller" in row and "A field without it counts as `*`" in row


def test_a_rule_counts_also_of_a_role_that_may_not_read_the_entity():
    assert "roles that may not read the entity" in _line("| `field_access` |")
    step = _line("5. Check field-level")
    assert "whether or not that role may read the entity, and so is every value made of it (`x-made-of`)" in step


def test_a_hidden_field_is_refused_like_one_that_does_not_exist():
    assert "refused like one the input schema does not have: `invalid_arguments`" in _line("5. Check field-level")
    assert "a hidden field answers `invalid_arguments`" in _line("| `permission_denied` | Role/scope")


def test_step_5_covers_rows_filters_order_and_every_role():
    step = _line("5. Check field-level")
    assert "on the rows inside it, in arguments, filters, order and results" in step and "one of the caller's roles" in step


def test_audit_fields_keep_the_claim_apart_from_the_loaded_roles():
    fields = _line("`audit_id`, `ts`,")
    assert "`role_ids` (the roles loaded in section 4 step 2, empty when none were)" in fields and "`claimed_role_ids`" in fields
