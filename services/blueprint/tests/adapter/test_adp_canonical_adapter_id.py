"""BPL-047 (Q-53, Q-77): `change_engine` is the one adapter id. The fake reports it and every sample artifact and
example Blueprint names it, so the engine's own name never appears in an artifact (ADR-0016)."""
import json
from pathlib import Path

import pytest

from adapter import fake
from adapter.contract import CONTRACTS
from adapter import testkit as t
from compiler.artifact import content_hash
from compiler._deps import bpdiff, blueprint_hash, canonical
import copy
import hashlib

CANONICAL = "change_engine"
SAMPLES = sorted((CONTRACTS / "examples").glob("compiled-artifact-*.json"))


def test_fake_reports_the_canonical_id():
    assert fake.ADAPTER_ID == CANONICAL and t.ENGINE_TARGET["adapter"] == CANONICAL


def test_there_are_sample_artifacts():
    assert SAMPLES


@pytest.mark.parametrize("path", SAMPLES, ids=lambda p: p.name)
def test_sample_artifacts_use_the_canonical_id_and_stay_sealed(path):
    a = json.loads(path.read_text(encoding="utf-8"))
    for art in (a, a["inverse"]):
        assert art["engineTarget"]["adapter"] == CANONICAL
        assert art["integrity"]["contentHash"] == content_hash(art)
        assert art["artifactId"] == "art_" + art["integrity"]["contentHash"][7:39]


def test_example_blueprint_uses_the_canonical_id():
    bp = json.loads((CONTRACTS / "examples" / "blueprint-trading-minimal.json").read_text(encoding="utf-8"))
    assert bp["meta"]["engineTarget"]["adapter"] == CANONICAL


def test_capabilities_reports_it(h):
    assert h.call("capabilities", t.ctx("platform"), {})["result"]["adapterId"] == CANONICAL


def _chain():
    """Revisions 1 to 3 of the example Blueprint, rebuilt from the steps the samples carry (PR #476 review finding 2)."""
    r1 = t.blueprint()
    def rev(bp, n):
        b = copy.deepcopy(bp)
        b["meta"]["revision"] = n
        return b
    field = t.sample("add-field")["steps"][0]["params"]["definition"]
    r2 = rev(r1, 2)
    customer = next(e for e in r2["entities"] if e["id"] == "customer")
    customer["fields"].append(field)
    r3 = rev(r2, 3)
    next(e for e in r3["entities"] if e["id"] == "customer")["fields"] = [f for f in customer["fields"] if f["id"] != field["id"]]
    flow = t.sample("add-workflow-state")["steps"][0]["params"]["definition"]
    r2w = rev(r1, 2)
    r2w["workflows"] = [flow if w["id"] == flow["id"] else w for w in r2w["workflows"]]
    return {"add-field": (r1, r2), "add-workflow-state": (r1, r2w), "remove-field": (r2, r3)}


def _h(d):
    return "sha256:" + hashlib.sha256(canonical(d)).hexdigest()


@pytest.mark.parametrize("name", ["add-field", "add-workflow-state", "remove-field"])
def test_sample_blueprint_and_diff_hashes_match_the_blueprint_chain(name):
    base, target = _chain()[name]
    a = t.sample(name)
    d = bpdiff.diff(base, target)
    ref = a["blueprint"]
    assert (ref["base"], ref["target"]) == ({"hash": blueprint_hash(base), "revision": base["meta"]["revision"]},
                                            {"hash": blueprint_hash(target), "revision": target["meta"]["revision"]})
    assert ref["diffHash"] == _h(d)
    inv = a["inverse"]["blueprint"]
    assert (inv["base"], inv["target"]) == (ref["target"], ref["base"])
    assert inv["diffHash"] == _h(bpdiff.invert(d))
