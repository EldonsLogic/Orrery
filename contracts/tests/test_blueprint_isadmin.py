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
    # 0.10.0 (BPL-081) or a later minor (0.12.0, BPL-066; 0.13.0, PLT-036 money); $id and README stay in step.
    v = SCHEMA["version"]
    assert tuple(int(x) for x in v.split(".")) >= (0, 10, 0)
    assert SCHEMA["$id"].endswith(":" + v)
    row = next(l for l in README.splitlines() if "blueprint.schema.json" in l and l.startswith("| 1 |"))
    assert row.rstrip().endswith("| " + v + " |")


ADR = C.parent / "docs" / "decisions" / "ADR-0095-blueprint-0-10-0-isadmin-covers-memory-admin.md"


def test_adr_records_the_change():
    text = ADR.read_text(encoding="utf-8")
    assert "BPL-081" in text and STALE not in text
    assert re.search(r"0\.7\.0.*0\.10\.0", text, re.S) and "ADR-0091" in text and "Q-791" in text


def test_adr_names_the_scope_guard_owner_wording_row_and_link():
    text = ADR.read_text(encoding="utf-8")
    assert "OPR-023" in text and "branch-scoped" in text and "scope.type" in text
    assert "BPL-082" in text and "owner approval" in text.lower()
    assert re.search(r"github\.com/EldonsLogic/Orrery/pull/\d+", text)
    assert "OPR-022" in text


STALE = "BPL" + "-070"  # the old row id; it is now the diffHash row


def test_no_stale_row_id_in_this_change():
    assert STALE not in ROLE["description"]
    assert STALE not in (C / "blueprint-modules.md").read_text(encoding="utf-8")


def test_changelog_says_it_grants_a_power():
    line = next(l for l in (C / "blueprint-modules.md").read_text(encoding="utf-8").splitlines() if "0.10.0 (BPL-081)" in l)
    assert "grants a power" in line and "additive" not in line
    assert "once the owner approves" in line


def test_schema_description_carries_the_approval_condition():
    d = ROLE["description"].lower()
    assert "owner approval" in d
    # normative for implementers: the gateway control does not exist yet (Eldon's item 4)
    assert "gateway must check" in d and "denied until then" in d


def test_adr_fails_closed_on_missing_scope_and_needs_explicit_approval_for_new_blueprints():
    adr = ADR_TEXT.lower()
    assert "missing, unreadable or not exactly `company` gets no claim" in adr
    assert "created after 0.10.0" in adr and "never defaulted, batched or inferred" in adr


def test_opr_023_waits_for_the_scope_guard_once_both_rows_exist():
    """Eldon's item 5: OPR-023 (carried by #472) must list OPR-022 in Depends once both rows are in one plan."""
    rows = {l.split("|")[1].strip(): l for l in (C.parent / "docs" / "PLAN.md").read_text(encoding="utf-8").splitlines()
            if l.startswith("| OPR-0")}
    if "OPR-023" in rows and "OPR-022" in rows:
        assert "OPR-022" in [x.strip() for x in rows["OPR-023"].split("|")[-4].split(",")]


def test_guard_row_depends_on_the_approval_screen_row():
    """BPL-082 (approval wording) is folded into OPR-022 (partner decision 2026-12-07): the screen row stays a Depends.
    BPL-081 is folded into #532 on main, and a Depends entry may not name an ID folded into a PR (PLAN.md Folded rows),
    so the row names BPL-081 and #532 in its text instead."""
    row = next(l for l in (C.parent / "docs" / "PLAN.md").read_text(encoding="utf-8").splitlines() if l.startswith("| OPR-022 "))
    deps = row.split("|")[-4].strip().split(",")
    assert "WEB-027" in deps and "SEC-024" in deps and "BPL-082" not in deps and "BPL-081" not in deps
    assert "was BPL-082" in row and "BPL-081" in row and "#532" in row


def test_guard_row_in_plan():
    plan = (C.parent / "docs" / "PLAN.md").read_text(encoding="utf-8")
    row = next(l for l in plan.splitlines() if l.startswith("| OPR-022 "))
    # identity and durable criteria only: the status moves from todo to doing to done and must not fail this test
    assert "scope.type" in row and "company" in row and "BPL-081" in row
    assert row.rstrip().split("|")[-2].strip() in ("todo", "doing", "blocked", "done")


def _row(plan_id):
    plan = (C.parent / "docs" / "PLAN.md").read_text(encoding="utf-8")
    return next(l for l in plan.splitlines() if l.startswith(f"| {plan_id} "))


ADR_TEXT = (C.parent / "docs" / "decisions" / "ADR-0095-blueprint-0-10-0-isadmin-covers-memory-admin.md").read_text(encoding="utf-8")


def test_old_admin_grants_need_a_recorded_owner_approval():
    """Sam M1: widened rights are a permission change (RULES 21, ADR-0027); an old grant is denied until approved."""
    adr = ADR_TEXT.lower()
    assert "recorded owner approval" in adr and "pending approval" in adr
    assert "denied" in adr and "bpl-082" in adr and "old bare-admin screen does not count" in adr
    row = _row("OPR-022")
    assert "pending approval" in row and "bpl-082 wording" in row.lower()
    assert "denied" in row and "pre-0.10.0" in row


def test_adr_no_longer_says_old_admins_gain_the_power_without_consent():
    assert "without a fresh owner consent" not in ADR_TEXT


def test_owner_approval_view_names_the_purge_override_and_gated_reveal():
    """Sam M2: ADR-0091 items 3 and 11. The approval view describes the override and that reveal is step-up gated."""
    row = _row("OPR-022").lower()  # BPL-082 folded into OPR-022 with its full terms (partner decision 2026-12-07)
    assert "purge" in row and "override" in row and "deletion cap" in row
    assert "reveal" in row and "step-up" in row and "action-bound" in row
    assert "arabic and english" in row
    assert "ADR-0091" in _row("OPR-022")


def test_guard_row_carries_the_adr_0095_scope_denial_and_per_role_approval_tests():
    """Sam #532 Medium 1: OPR-022 names a denial test for each of missing, unreadable and non-company scope, and a
    test that a new Blueprint's admin role is denied until its own separate explicit owner approval is recorded."""
    row = _row("OPR-022").lower()
    for case in ("missing scope", "unreadable scope", "non-company scope"):
        assert case in row, case
    assert "new blueprint" in row and "each admin role" in row
    assert "own explicit owner approval on the bpl-082 screen" in row and "never defaulted, batched or inferred" in row
    assert "later change to an older blueprint" in row
    assert "approval of one admin role does not cover another" in row
