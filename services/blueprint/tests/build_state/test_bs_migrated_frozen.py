"""BPL-047 (Q-87): a frozen Blueprint migrated by the control plane drops out of owner_approved, so the build step
refuses it until a person approves it again."""
import copy

import pytest
from bs_support import BP, T, World, code
from migrate import OperatorGrant, Registry, migrate


def _migrated(content, meta_only=False):
    reg = Registry(latest="0.1.0")

    @reg.register("0.1.0", "0.2.0")
    def step(d):
        if meta_only:
            d["meta"]["title"] = "changed by migration"  # a meta field, not a protected one
        else:
            d["x_marker"] = "a"
        return d
    content = copy.deepcopy(content)
    content["meta"].update(buildState="owner_approved", schemaVersion="0.1.0")
    r = migrate(content, "0.2.0", registry=reg, validate_result=False,
                allow_non_draft=OperatorGrant("op_1", True, "aud_1", content["meta"]["id"], content["meta"]["revision"], "0.2.0"), grant_verifier=lambda g: True)
    assert r.ok and r.blueprint["meta"]["buildState"] == "draft"
    return r.blueprint


def test_a_build_refuses_a_migrated_frozen_revision():
    w = World().to("owner_approved")
    from bs_support import T, BP
    w.bps.d[(T, BP)] = _migrated(w.bps.d[(T, BP)])
    assert code(w.review) == "BS-008"
    assert w.state() == "owner_approved"  # nothing was promoted on the migrated bytes


def test_a_step_that_changes_only_meta_still_needs_a_new_approval():
    """The approval digest covers the whole document including meta, so a meta-only change is a different digest."""
    from bs_support import T, BP
    from build_state import content_digest
    w = World().to("owner_approved")
    before = copy.deepcopy(w.bps.d[(T, BP)])
    moved = _migrated(before, meta_only=True)
    assert moved["meta"]["title"] == "changed by migration"
    assert content_digest(moved) != content_digest(before)
    w.bps.d[(T, BP)] = moved
    assert code(w.review) == "BS-008"


@pytest.mark.parametrize("state", ["draft", "owner_approved"])
def test_a_plan_the_machine_recorded_cannot_be_approved_after_a_migration_yet(state):
    """Why no stored plan is migrated (ADR-0144 decision 5 and open point 3): once a plan is recorded, the machine takes
    new content only with a higher `revision`, and a migration keeps the number (Q-86). This test changes with the
    answer to open point 3."""
    w = World()
    w.bps.d[(T, BP)]["meta"]["schemaVersion"] = "0.1.0"
    w.to(state)
    old = copy.deepcopy(w.bps.d[(T, BP)])
    old["meta"]["buildState"] = state
    grant = None if state == "draft" else OperatorGrant("op_1", True, "aud_1", BP, 3, "0.16.0")
    r = migrate(old, validate_result=False, allow_non_draft=grant, grant_verifier=lambda g: True)  # the real chain
    assert r.ok and r.to_version == "0.16.0" and r.blueprint["meta"]["revision"] == 3
    if state == "owner_approved":
        w.m.roll_back("owner", **w.args(to_state="draft", reason="content_changed"))
    w.bps.d[(T, BP)] = r.blueprint
    assert (code(w.approve), code(w.m.revise, "author", **w.args()), w.state()) == ("BS-008", "BS-008", "draft")
    w.bps.d[(T, BP)]["meta"]["revision"] = 4  # only an edit that raises the number is taken
    w.m.revise("author", **w.args())
    w.approve()
    assert w.state() == "owner_approved"


def test_a_plan_the_machine_never_recorded_is_created_and_approved_after_a_migration():
    """The limit is about recorded plans only: a plan that is migrated first is new to the machine."""
    w = World()
    plan = w.bps.d[(T, BP)]
    plan["meta"]["schemaVersion"] = "0.1.0"
    r = migrate(plan, validate_result=False)  # the real chain
    assert r.ok and r.to_version == "0.16.0"
    w.bps.d[(T, BP)] = r.blueprint
    w.to("draft")
    w.approve()
    assert w.state() == "owner_approved"
