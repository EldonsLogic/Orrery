"""BPL-047 (Q-87): a frozen Blueprint migrated by the control plane drops out of owner_approved, so the build step
refuses it until a person approves it again."""
import copy

from bs_support import World, code
from migrate import OperatorGrant, Registry, migrate


def _migrated(content):
    reg = Registry(latest="0.1.0")

    @reg.register("0.1.0", "0.2.0")
    def step(d):
        d["x_marker"] = "a"
        return d
    content = copy.deepcopy(content)
    content["meta"].update(buildState="owner_approved", schemaVersion="0.1.0")
    r = migrate(content, "0.2.0", registry=reg, validate_result=False,
                allow_non_draft=OperatorGrant("op_1", True, "aud_1"), grant_verifier=lambda g: True)
    assert r.ok and r.blueprint["meta"]["buildState"] == "draft"
    return r.blueprint


def test_a_build_refuses_a_migrated_frozen_revision():
    w = World().to("owner_approved")
    from bs_support import T, BP
    w.bps.d[(T, BP)] = _migrated(w.bps.d[(T, BP)])
    assert code(w.review) == "BS-008"
    assert w.state() == "owner_approved"  # nothing was promoted on the migrated bytes
