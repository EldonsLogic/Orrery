"""BPL-071 (PR #505 review round 1): an item that blocks production (an uncovered or not analysed gap row, Q-340) can
never reach production. The owner-approvals port reports `blocksProduction` from the live gap report; go-live and any
re-issue of a live apply refuse while it is not exactly False. Earlier gates (draft approval, review, sandbox,
simulation, cutover) are not production and stay open, so the owner can see and fix what blocks.

BPL-074: the refusal has its own code, BS-018 (not BS-006), and names the uncovered items: the port returns their ids in
`uncoveredItems` and the error carries them in `items`; the bilingual label names one item through `{item}`. A block
with no item named (the gap report cannot be read) or any malformed or contradictory answer stays BS-006 (fail closed)."""
import json
import re
from pathlib import Path

import pytest

from bs_support import World, code
from build_state import BuildStateError, label_keys
from build_state.errors import CODES


def at_cutover(blocks=False, items=None):
    w = World()
    w.create()
    w.oa.blocks_production, w.oa.uncovered_items = blocks, items
    w.approve(); w.review(); w.sandbox(); w.simulated(); w.cutover(); w.sign()
    return w


def test_a_blocked_item_does_not_stop_the_steps_before_production():
    w = at_cutover(blocks=True)
    assert w.state() == "simulated" and "cutover" in str(w.status())


def test_go_live_is_refused_while_an_item_blocks_production():
    w = at_cutover(blocks=True)
    n = len(w.engine.calls)
    assert code(w.live) == "BS-018"
    assert w.state() == "simulated" and len(w.engine.calls) == n      # the live apply was never started
    assert all(c[1] != "live" for c in w.engine.calls)


def test_go_live_is_refused_when_the_block_appears_after_cutover():
    w = at_cutover(blocks=False)
    w.oa.blocks_production = True
    assert code(w.live) == "BS-018" and w.state() == "simulated"


def test_go_live_passes_once_nothing_blocks():
    w = at_cutover(blocks=True)
    assert code(w.live) == "BS-018"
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
    assert code(w.m.resolve_apply, "runner", **w.args()) == "BS-018"
    assert len(w.engine.calls) == n                     # no re-issue


# ----- BPL-074: BS-018 names the uncovered items --------------------------------------------------------------------
LABELS = json.loads((Path(__file__).resolve().parents[2] / "build_state" / "labels.json").read_text(encoding="utf-8"))


def err(fn, *a, **kw):
    with pytest.raises(BuildStateError) as e:
        fn(*a, **kw)
    return e.value


def test_a_blocked_item_returns_bs_018_with_the_uncovered_item_ids():
    w = at_cutover(blocks=True)
    w.oa.uncovered_items = ["vat:vat.sa", "payroll:payroll.unmapped"]
    e = err(w.live)
    assert e.code == "BS-018" and e.code != "BS-006"
    assert e.items == ("vat:vat.sa", "payroll:payroll.unmapped") and e.detail == "blocks_production"
    assert "BS-018" in CODES and "vat:vat.sa" not in str(e)          # the message stays fixed; the ids travel in `items`


def test_the_bs_018_label_names_the_uncovered_item_in_both_languages():
    w = at_cutover(blocks=True)
    w.oa.uncovered_items = ["vat:vat.sa"]
    e = err(w.live)
    for lang in ("en", "ar"):
        text = LABELS[lang]["bs.error.BS-018"]
        assert set(re.findall(r"{(\w+)}", text)) == {"item"}
        shown = text.format(item=e.items[0])
        assert "vat:vat.sa" in shown and "{" not in shown
    assert re.search(r"[\u0600-\u06FF]", LABELS["ar"]["bs.error.BS-018"])


def test_bs_018_has_a_label_in_both_languages_like_every_code():
    for lang in ("en", "ar"):
        # one label per code, plus the no-placeholder BS-018 wording for none or several items (Fable review, BPL-074)
        assert {k for k in LABELS[lang] if k.startswith("bs.error.")} == {k for k in label_keys() if k.startswith("bs.error.")}
        assert "bs.error.BS-018.some" in label_keys() and set(LABELS[lang]) == label_keys()


def test_a_block_that_names_no_item_stays_bs_006():
    w = at_cutover(blocks=True)
    w.oa.uncovered_items = []                          # the gap report could not be read: nothing to name
    assert code(w.live) == "BS-006" and w.state() == "simulated"


@pytest.mark.parametrize("bad", ("vat:vat.sa", ("vat:vat.sa",), [None], [1],
                                 ["vat:vat.sa", "vat:vat.sa"], [f"vat:v{i}" for i in range(202)]))
def test_malformed_uncovered_items_fail_closed(bad):
    w = at_cutover(blocks=True)
    w.oa.uncovered_items = bad
    assert code(w.live) == "BS-006" and w.state() == "simulated"


def test_a_null_uncovered_items_fails_closed():
    w = at_cutover(blocks=True)
    w.oa.patch = {"uncoveredItems": None}
    assert code(w.live) == "BS-006" and w.state() == "simulated"


def test_items_named_while_nothing_blocks_is_a_contradiction_and_fails_closed():
    w = at_cutover(blocks=False, items=["vat:vat.sa"])   # blocksProduction False but an item named
    assert w.state() == "simulated" and code(w.live) == "BS-006"


@pytest.mark.parametrize("items", (["vat:" + "x" * 120], [f"vat:v{i}" for i in range(201)], [None]))
def test_items_the_machine_cannot_name_never_close_the_earlier_gates(items):
    w = at_cutover(blocks=True, items=items)           # long ids or too many: earlier gates open, go-live refused
    assert w.state() == "simulated" and "cutover" in str(w.status()) and code(w.live) in ("BS-006", "BS-018")


@pytest.mark.parametrize("items,named", (
    (["vat:vat.sa", "component:" + "x" * 150], ("vat:vat.sa",)),          # long ref: the other id is still named
    (["component:Café ledger 1", "vat:vat.sa", "wps:a/b"], ("vat:vat.sa",)),  # characters outside the id set
    (["component:<b>x</b>"], ()), (["x" * 81], ()), ([""], ())))
def test_one_unnameable_id_is_bs_018_partial_not_bs_006(items, named):
    w = at_cutover(blocks=True, items=items)
    e = err(w.live)
    assert e.code == "BS-018" and e.detail == "blocks_production_partial" and e.items == named
    assert all(i not in str(e) for i in items if i) and w.state() == "simulated"


@pytest.mark.parametrize("bad", ([None], [1], ["vat:vat.sa", None], [f"vat:v{i}" for i in range(202)]))
def test_wrong_types_and_too_many_stay_bs_006(bad):
    assert code(at_cutover(blocks=True, items=bad).live) == "BS-006"


@pytest.mark.parametrize("n,partial", ((200, False), (201, True)))
def test_the_cap_names_two_hundred_and_says_so_when_cut(n, partial):
    """BPL-074 (Sam, PR #529 item 1): 200 ids are all named; the port sends at most 201, and 201 means "more than 200":
    the first 200 are named with the partial detail, never the generic BS-006."""
    items = [f"vat:v{i}" for i in range(n)]
    e = err(at_cutover(blocks=True, items=items).live)
    assert e.code == "BS-018" and e.items == tuple(items[:200])
    assert e.detail == ("blocks_production_partial" if partial else "blocks_production")


def test_the_port_cuts_a_long_report_at_one_over_the_cap_and_the_machine_names_the_first_200():
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "discovery"))
    from owner_approval.sections import uncovered_items
    for n, partial in ((200, False), (201, True), (450, True)):
        gap = {"requirements": [{"id": f"vat:v{i}", "status": "uncovered"} for i in range(n)]}
        ids = uncovered_items(gap)
        assert len(ids) == min(n, 201) and ids == [f"vat:v{i}" for i in range(len(ids))]
        e = err(at_cutover(blocks=True, items=ids).live)
        assert e.code == "BS-018" and len(e.items) == 200
        assert e.detail == ("blocks_production_partial" if partial else "blocks_production")


def test_a_real_gap_report_with_a_long_odd_id_goes_through_the_port_to_bs_018():
    """The ids come from `owner_approval.sections.uncovered_items` over a report shaped as `analyse` builds it
    (`f"{kind}:{ref}"`, ref a Blueprint component id up to 200 characters, no character rule)."""
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "discovery"))
    from owner_approval.sections import uncovered_items
    ref = "ledger café " + "z" * 188
    gap = {"requirements": [{"id": "vat:vat.sa", "status": "uncovered"}, {"id": f"component:{ref}", "status": "not_analysed"},
                            {"id": "wps:wps.sa", "status": "covered"}]}
    w = at_cutover(blocks=True, items=uncovered_items(gap))
    e = err(w.live)
    assert e.code == "BS-018" and e.items == ("vat:vat.sa",) and e.detail == "blocks_production_partial"


def test_a_missing_uncovered_items_key_fails_closed():
    w = World()
    w.create()
    w.oa.drop = ("uncoveredItems",)
    assert code(w.approve) == "BS-006" and w.state() == "draft"


def test_the_steps_before_production_ignore_named_items():
    w = at_cutover(blocks=True, items=["vat:vat.sa"])
    assert w.state() == "simulated" and code(w.live) == "BS-018"


def test_the_some_label_has_no_placeholder_for_none_or_several_items_in_both_languages():
    # A renderer shows `bs.error.BS-018` for exactly one named item and `bs.error.BS-018.some` for none or several,
    # so a literal `{item}` never reaches the owner (e.g. a partial answer where no id could be named).
    for lang in ("en", "ar"):
        text = LABELS[lang]["bs.error.BS-018.some"]
        assert "{" not in text and len(text) > 20
    assert re.search(r"[\u0600-\u06FF]", LABELS["ar"]["bs.error.BS-018.some"])
    e = err(at_cutover(blocks=True, items=["component:Caf\u00e9"]).live)
    assert e.code == "BS-018" and e.items == ()          # the case the `some` label is for


@pytest.mark.parametrize("bad", ([True], [{}], [[]], {"vat:vat.sa": 1}, {"vat:vat.sa"}, ["vat:vat.sa\n"], ["vat:vat.sa", b"x"]))
def test_more_malformed_shapes_never_reach_live(bad):
    w = at_cutover(blocks=True, items=bad)
    c = code(w.live)
    assert c in ("BS-006", "BS-018") and w.state() == "simulated"
    if c == "BS-018":                                      # a trailing newline is not an identifier: it is never named
        assert "vat:vat.sa\n" not in err(w.live).items


def test_a_partial_answer_is_also_bs_018_when_a_live_apply_is_resumed():
    w = at_cutover()
    w.engine.script = ["unknown"]
    assert code(w.live) == "BS-010"
    w.oa.blocks_production, w.oa.uncovered_items = True, ["component:Caf\u00e9"]
    w.engine.status_script = ["unknown"]
    n = len(w.engine.calls)
    e = err(w.m.resolve_apply, "runner", **w.args())
    assert e.code == "BS-018" and e.items == () and e.detail == "blocks_production_partial" and len(w.engine.calls) == n
