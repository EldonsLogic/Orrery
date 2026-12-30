"""The 0.5.0 samples are what the Blueprint diff gives (ADR-0187, BPL-061), and nothing emits or takes one yet."""
import json

import pytest

import cmp_helpers as H
import module_samples as M
from compiler import artifact as art
from compiler import compile_blueprint


def _file(name):
    return M.EXAMPLES / f"compiled-artifact-v0-5-module-{name}.json"


@pytest.mark.parametrize("name", M.NAMES)
def test_a_sample_is_built_from_its_revisions(name):
    built = M.build(name)
    assert _file(name).read_bytes() == art.to_bytes(built)
    assert art.check(built) == [] and art.check(built["inverse"]) == []


@pytest.mark.parametrize("name", M.NAMES)
def test_the_undo_holds_the_modules_of_the_base_word_for_word(name):
    base, target = M.revisions(name)
    held = json.loads(json.dumps(target.get("modules", {})))
    for s in json.loads(_file(name).read_text(encoding="utf-8"))["inverse"]["steps"]:
        key, p = s["subject"]["id"], s["params"]
        assert held.get(key) == (p["before"] if "before" in p else None if s["kind"] == "module.enable" else p["definition"])
        held.pop(key, None)
        if s["kind"] != "module.disable":
            held[key] = p["after"] if "after" in p else p["definition"]
    assert held == base.get("modules", {})


def test_one_op_for_the_first_modules_is_carried_by_a_step_for_each():
    a = json.loads(_file("enable").read_text(encoding="utf-8"))
    for side, kind in ((a, "module.enable"), (a["inverse"], "module.disable")):
        assert [(s["kind"], s["pointer"], s["sourceOps"]) for s in side["steps"]] == [
            (kind, "/modules/manufacturing", ["/modules"]), (kind, "/modules/projects", ["/modules"])]


@pytest.mark.parametrize("name,code", [("configure", "CMP-ART-001"), ("enable", "CMP-MAP-010"), ("disable", "CMP-MAP-010")])
def test_the_compiler_still_refuses_every_module_change(name, code):
    """Also for an adapter that lists 0.5.0: the compiler gets its rules in BPL-061's next change. On and off stop
    earlier, at the mapping gate: one mapping is held against both revisions, and its concepts fit only one of them."""
    base, target = M.revisions(name)
    r = compile_blueprint(target, H.registry(M.manifests()), M.mapping(), environment="sandbox", base=base,
                          artifact_schemas=["0.3.0", "0.4.0", "0.5.0"], adapter_features={"splitLinkCycles": True})
    assert not r.ok and r.artifact is None and {i.code for i in r.errors} == {code}
