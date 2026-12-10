"""OPR-021, Q-105 with compiled-artifact schema 0.3.0 (ADR-0106): every component entry carries `certificationLevel`
and `manifestDigest`, which the compiler always emits for production. The reader accepts them, each checked, and still
refuses any other key, either key missing in 0.3.0, either key present before 0.3.0, and an unknown schema version.

The bound artifact is produced by the real compiler in a separate process (services/blueprint has its own `metrics`
package, which would shadow the Operate one in this process). It is compiled for sandbox with an adapter that lists
0.3.0: the same binding code path a production compile always takes. A production compile of this fixture is refused
by the compiler itself, because the fixture registry's manifests are at level `tested` (CMP-COMP-003)."""
import copy
import json
import subprocess
import sys

import pytest
from conftest import OPERATE
from toolapi import check_tool_api, generate_tool_api
from toolapi.provenance import resolved_components

REPO = OPERATE.parents[1]
EXAMPLES = sorted((REPO / "contracts/examples").glob("compiled-artifact-v0-3-*.json"))
_COMPILE = """
import glob, json, sys
from pathlib import Path
from compiler import compile_blueprint
from registry import Registry
repo = Path(sys.argv[1])
bp = json.loads((repo / "services/blueprint/fixtures/trading-distribution.blueprint.json").read_text("utf-8"))
mans = [json.loads(Path(f).read_text("utf-8"))
        for f in sorted(glob.glob(str(repo / "services/blueprint/fixtures/registry/*.json")))]
mapping = json.loads((repo / "contracts/examples/engine-mapping-golden-path.json").read_text("utf-8"))
r = compile_blueprint(bp, Registry.from_manifests(mans), mapping, environment="sandbox",
                      artifact_schemas=["0.1.0", "0.2.0", "0.3.0"])
assert r.ok, [str(e) for e in r.errors]
sys.stdout.write(json.dumps(r.artifact))
"""


def codes(issues):
    return {i.code for i in issues}


@pytest.fixture(scope="module")
def bound():
    env = {"PYTHONPATH": str(REPO / "services/blueprint"), "PATH": ""}
    out = subprocess.run([sys.executable, "-c", _COMPILE, str(REPO)], capture_output=True, env=env, check=False)
    assert out.returncode == 0, out.stderr.decode()[-2000:]
    art = json.loads(out.stdout)
    assert art["artifactSchema"] == "0.3.0" and all({"certificationLevel", "manifestDigest"} <= set(c)
                                                     for c in art["components"])
    return art


def test_compiler_bound_artifact_is_read(bp, bound):
    res = generate_tool_api(bp, compiled=bound)
    assert res.ok, [str(e) for e in res.errors]
    want = {c["id"]: f"{c['id']}@{c['version']}" for c in bound["components"]}
    tool = next(t for t in res.tools if t["name"] == "sales_order.create")
    assert tool["source"]["component"] == want["core.sales_order"]
    assert check_tool_api(res.definition_set(), compiled=bound) == []


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.name)
def test_contract_examples_0_3_0_are_read(path):
    art = json.loads(path.read_text("utf-8"))
    resolved, issues = resolved_components(art, art["blueprint"]["id"], art["blueprint"]["target"]["revision"])
    assert issues == [] and resolved == {c["id"]: c["version"] for c in art["components"]}


def test_three_0_3_0_examples_exist():
    assert len(EXAMPLES) == 3


@pytest.mark.parametrize("mutate", [
    lambda a: a["components"][0].pop("certificationLevel"),  # required in 0.3.0
    lambda a: a["components"][0].pop("manifestDigest"),
    lambda a: a["components"][0].__setitem__("certificationLevel", "gold"),
    lambda a: a["components"][0].__setitem__("certificationLevel", "reviewed\n"),
    lambda a: a["components"][0].__setitem__("manifestDigest", "sha256:XYZ"),
    lambda a: a["components"][0].__setitem__("manifestDigest", None),
    lambda a: a["components"][0].__setitem__("someNewKey", 1),  # unknown keys still refuse
    lambda a: a.__setitem__("artifactSchema", "0.4.0"),
    lambda a: a.pop("artifactSchema"),
    lambda a: a.__setitem__("artifactSchema", ["0.3.0"]),  # not text: refused, never a TypeError
    lambda a: a.__setitem__("artifactSchema", {"v": "0.3.0"}),
    lambda a: a.__setitem__("artifactSchema", "0.1.0"),  # 0.1.0 and 0.2.0 carry no binding keys
    lambda a: a.__setitem__("artifactSchema", "0.2.0"),
])
def test_bound_artifact_fails_closed(bp, bound, mutate):
    art = copy.deepcopy(bound)
    mutate(art)
    res = generate_tool_api(bp, compiled=art)
    assert not res.ok and "TAPI-COMPILED-001" in codes(res.errors)


def test_pre_binding_artifact_without_the_keys_is_still_read(bp, bound):
    art = copy.deepcopy(bound)
    art["artifactSchema"] = "0.1.0"
    for c in art["components"]:
        del c["certificationLevel"], c["manifestDigest"]
    assert generate_tool_api(bp, compiled=art).ok
