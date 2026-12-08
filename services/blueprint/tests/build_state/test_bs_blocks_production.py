"""BPL-071 (PR #505 review round 1): an item that blocks production (an uncovered or not analysed gap row, Q-340) can
never reach production. The owner-approvals port reports `blocksProduction` from the live gap report; go-live and any
re-issue of a live apply refuse while it is not exactly False. Earlier gates (draft approval, review, sandbox,
simulation, cutover) are not production and stay open, so the owner can see and fix what blocks."""
import pytest

from bs_support import World, code


def at_cutover(blocks=False):
    w = World()
    w.create()
    w.oa.blocks_production = blocks
    w.approve(); w.review(); w.sandbox(); w.simulated(); w.cutover(); w.sign()
    return w


def test_a_blocked_item_does_not_stop_the_steps_before_production():
    w = at_cutover(blocks=True)
    assert w.state() == "simulated" and "cutover" in str(w.status())


def test_go_live_is_refused_while_an_item_blocks_production():
    w = at_cutover(blocks=True)
    n = len(w.engine.calls)
    assert code(w.live) == "BS-006"
    assert w.state() == "simulated" and len(w.engine.calls) == n      # the live apply was never started
    assert all(c[1] != "live" for c in w.engine.calls)


def test_go_live_is_refused_when_the_block_appears_after_cutover():
    w = at_cutover(blocks=False)
    w.oa.blocks_production = True
    assert code(w.live) == "BS-006" and w.state() == "simulated"


def test_go_live_passes_once_nothing_blocks():
    w = at_cutover(blocks=True)
    assert code(w.live) == "BS-006"
    w.oa.blocks_production = False
    w.live()
    assert w.state() == "live"


@pytest.mark.parametrize("bad", (None, 0, 1, "false", "False", [], {}))
def test_a_malformed_block_flag_fails_closed(bad):
    w = at_cutover()
    w.oa.blocks_production = bad
    assert code(w.live) == "BS-006" and w.state() == "simulated"


def test_a_missing_block_flag_fails_closed():
    w = World()
    w.create()
    w.oa.drop = ("blocksProduction",)                   # the key is absent, not None (PR #505 review finding 6)
    assert code(w.approve) == "BS-006" and w.state() == "draft"


def test_a_missing_block_flag_refuses_go_live():
    w = at_cutover()
    w.oa.drop = ("blocksProduction",)
    n = len(w.engine.calls)
    assert code(w.live) == "BS-006" and w.state() == "simulated" and len(w.engine.calls) == n


@pytest.mark.parametrize("bad", (None, 0, 1, "false", "False", [], {}))
def test_a_malformed_block_flag_fails_closed_at_approval(bad):
    w = World()
    w.create()
    w.oa.patch = {"blocksProduction": bad}
    assert code(w.approve) == "BS-006" and w.state() == "draft"


def test_a_live_apply_is_not_re_issued_while_an_item_blocks_production():
    w = at_cutover()
    w.engine.script = ["unknown"]
    assert code(w.live) == "BS-010"                     # the first live apply is in an unknown state
    w.oa.blocks_production = True
    w.engine.status_script = ["unknown"]
    n = len(w.engine.calls)
    assert code(w.m.resolve_apply, "runner", **w.args()) == "BS-006"
    assert len(w.engine.calls) == n                     # no re-issue
