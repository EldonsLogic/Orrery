"""BPL-084 (PR #505 finding 2, ADR-0098): the simulated -> live row of contracts/build-states.md and the build state
machine agree. Each precondition the contract text states for go-live is paired with the machine check that enforces
it, so the test fails if either side drops it: the text loses the clause, or the machine stops refusing. Not paired,
because the machine does not hold them: "entitlements applied; metering on" in the result cell (the control plane's
provisioning) and "the owner screens also refuse a stale quote earlier" (the owner-approval screens, OA tests)."""
import re
from pathlib import Path

import pytest
from bs_support import World, code
from build_state import CUTOVER_CHECKS, STATES, BuildStateError

CONTRACT = Path(__file__).resolve().parents[4] / "contracts" / "build-states.md"
TEXT = CONTRACT.read_text(encoding="utf-8")


def _row(frm, to):
    rows = [ln for ln in TEXT.splitlines() if re.match(rf"^\| {re.escape(frm)} \| {re.escape(to)} \|", ln)]
    assert len(rows) == 1, f"exactly one {frm} -> {to} row in the contract"
    return rows[0]


LIVE = _row("simulated", "live")
_, _, _, TRIGGER, PRE, RESULT, _ = (c.strip() for c in LIVE.split("|"))


def at_cutover(blocks=False, sign=True):
    w = World()
    w.create()
    w.oa.blocks_production = blocks
    w.approve(); w.review(); w.sandbox(); w.simulated(); w.cutover()
    if sign:
        w.sign()
    return w


def test_the_state_line_matches_the_machine():
    line = next(ln for ln in TEXT.splitlines() if ln.startswith("draft -> "))
    assert tuple(s.strip() for s in line.split("->")) == STATES


def test_text_names_the_production_block_and_the_machine_refuses_it():
    assert "`blocksProduction` false" in PRE and "ADR-0098" in PRE
    assert "single go-live enforcement point" in PRE
    w = at_cutover(blocks=True)
    n = len(w.engine.calls)
    with pytest.raises(BuildStateError) as refused:   # BPL-074: a named blocking item is BS-018; tie the refusal to this clause
        w.live()
    assert refused.value.code == "BS-018" and refused.value.detail == "blocks_production"
    assert w.state() == "simulated" and len(w.engine.calls) == n


def test_text_names_the_cutover_checks_and_the_machine_requires_exactly_them():
    for clause in ("opening balances approved", "backups verified", "compliance onboarding done"):
        assert clause in PRE, clause
    assert CUTOVER_CHECKS == ("backups_verified", "compliance_onboarding", "opening_balances")
    for missing in CUTOVER_CHECKS:                                   # each check is required on its own
        w = World()
        w.to("simulated")
        assert code(w.m.start_cutover, "rev", **w.args(checks=[c for c in CUTOVER_CHECKS if c != missing])) == "BS-009", missing
        assert w.status()["cutoverStarted"] is False
    w = World()
    w.to("simulated")
    assert code(w.m.start_cutover, "rev", **w.args(checks=[*CUTOVER_CHECKS, "unknown_check"])) == "BS-009"   # exactly


def test_text_says_the_reviewer_starts_cutover_and_the_machine_refuses_go_live_without_it():
    assert TRIGGER.startswith("Team reviewer starts cutover")
    w = World()
    w.to("simulated")
    w.sign()
    assert code(w.live) == "BS-005" and w.state() == "simulated"
    assert code(w.cutover, "owner") == "BS-003"                      # only a team reviewer starts the cutover


def test_text_says_the_owner_confirms_and_the_machine_refuses_anyone_else():
    assert "owner confirms" in TRIGGER
    for who in ("rev", "runner", "author"):
        w = at_cutover()
        assert code(w.live, who) == "BS-003" and w.state() == "simulated", who


def test_text_says_the_owner_signs_off_and_the_machine_refuses_go_live_without_it():
    assert "Owner signs off on the simulation" in PRE
    w = at_cutover(sign=False)
    n = len(w.engine.calls)
    assert code(w.live) == "BS-006" and w.state() == "simulated" and len(w.engine.calls) == n
    w.sign()
    w.live()
    assert w.state() == "live"                                       # the sign-off was the only thing missing


def test_with_every_stated_precondition_met_the_machine_goes_live():
    assert "Production tenant active" in RESULT
    w = at_cutover()
    w.live()
    assert w.state() == "live"
