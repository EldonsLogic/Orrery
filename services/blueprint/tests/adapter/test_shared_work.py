"""What the cases of one run share must hide no difference (not an ADP-C item): documents that a schema accepted before are not read
again (validator/accepted.py), a module node is checked once (adapter/fake_modules.py), and `compiled` makes an artifact once
(module_build.py). Each case puts something in first and then asks for its nearest neighbour."""
import copy
import random

import pytest

import module_build
from adapter import fake_modules, testkit as t
from adapter.contract import schema_urn, validator_for
from compiler import core
from module_build import M, compiled, judged, plan, revision, send, site_on
from validator import accepted
from validator.versions import load_versions


def _takes(artifact):
    """The contract's own answer, through the same door as an adapter's request."""
    validator = validator_for(schema_urn("plan") + "#/$defs/request/properties/input")
    return validator.is_valid({"artifact": artifact})


def _fresh(fn):
    """The answer without any memory."""
    with accepted.remembered(read=False):
        return fn()


NEIGHBOURS = {
    "another version": lambda a: a.update(artifactSchema="0.4.0"),
    "a version nobody knows": lambda a: a.update(artifactSchema="0.6.0"),
    "true in place of one": lambda a: a["steps"][0].update(seq=True),
    "a word more": lambda a: a.update(note="x"),
    "a step without its flag": lambda a: a["steps"][0].pop("reversible"),
    "only the undo differs": lambda a: a["inverse"]["steps"][0].pop("reversible"),
}


@pytest.mark.parametrize("name", NEIGHBOURS)
def test_an_accepted_artifact_does_not_speak_for_its_neighbour(name):
    good = module_build.sample("enable")
    assert _takes(good) and _takes(copy.deepcopy(good))
    other = copy.deepcopy(good)
    NEIGHBOURS[name](other)
    assert _takes(other) is _fresh(lambda: _takes(other)) is False


def test_the_same_artifact_at_another_contract_version_is_refused():
    base, target = M.revisions("enable")
    art = module_build.sample("enable")
    h = site_on(base, art)
    assert plan(h, art)["verdict"] == "needs_gate_approval"
    assert t.code_of(send(h, "plan", art, version="0.4.0")) == "unsupported_contract_version"
    assert t.code_of(send(h, "plan", {**art, "artifactSchema": "0.4.0"}, version="0.4.0")) == "invalid_request"


def test_the_same_artifact_is_judged_anew_on_a_site_in_another_state():
    """The memory answers for a document, never for what a site does with it."""
    base, _ = M.revisions("enable")
    art = module_build.sample("enable")
    free, held = site_on(base, art), site_on(base, art)
    held.set_site_state("t_alpha", "recovery_required")
    assert judged(free, art) == {} and set(judged(held, art).values()) == {"recovery_required"}
    held.set_site_state("t_alpha", "ready")
    held.adapter.sites["t_alpha"].config["modules"] = copy.deepcopy(M._with(("projects",), 1)["modules"])
    assert judged(held, art) == {("module.enable", "/modules/projects"): "subject_exists"} and judged(free, art) == {}


def test_a_module_node_that_was_known_does_not_speak_for_its_neighbour():
    nodes = M._example()["modules"]
    schema = validator_for(list(load_versions().values())[-1]["$id"] + "#/$defs/crmModule")
    assert all(fake_modules.known(key, node) for key, node in nodes.items())
    assert not fake_modules.known("projects", nodes["crm"])  # the same node under another name
    other = copy.deepcopy(nodes["crm"])
    other["campaignLink"] = 1 if other["campaignLink"] is True else 0
    assert fake_modules.known("crm", other) is schema.is_valid(other) is False


def _askings():
    """(target, base, mapping): the first one, and others that differ from it in one thing only."""
    base, target = revision((), 1), revision(("projects",), 2)
    label, number, start = copy.deepcopy(target), copy.deepcopy(target), copy.deepcopy(base)
    label["modules"]["projects"]["taskStatuses"][0]["labels"]["en"] += "!"
    number["meta"]["revision"] = 3
    start["entities"][0]["labels"]["en"] += "!"
    return {"first": (target, base), "a label": (label, base), "another number": (number, base), "another start": (target, start), "no start": (target,)}


def test_each_question_gets_its_own_artifact():
    """In any order, each answer is the one that the compiler gives with nothing kept."""
    asked = _askings()
    names = sorted(asked) * 2
    random.Random(1).shuffle(names)
    got = {}
    for name in names:
        kept, module_build._made = module_build._made, {}
        fresh = compiled(*copy.deepcopy(asked[name]))
        module_build._made = kept
        assert compiled(*asked[name]) == fresh, name
        got[name] = fresh["artifactId"]
    assert len(set(got.values())) == len(asked)


def test_another_mapping_is_another_question():
    target, base = _askings()["first"]
    compiled(target, base)
    with pytest.raises(AssertionError):
        compiled(target, base, {**M.mapping_for(target), "entities": []})


def test_what_a_case_does_to_its_artifact_reaches_no_other_case():
    target, base = _askings()["first"]
    mine, kept = compiled(target, base), copy.deepcopy(compiled(target, base))
    mine["steps"].clear()
    mine["inverse"]["steps"][0]["params"]["definition"]["entities"].clear()
    assert compiled(target, base) == kept


def test_a_case_that_changed_the_compiler_neither_takes_nor_leaves_anything(monkeypatch):
    base, target = revision((), 1), revision(("projects",), 3)
    for bp, length in ((base, 40), (target, 60)):
        bp["entities"][0]["fields"][0]["maxLength"] = length
    with monkeypatch.context() as changed:
        changed.setattr(core, "refusals", lambda *_: [])
        assert compiled(target, base)["steps"]  # one plan, which the compiler refuses to make
    with pytest.raises(AssertionError, match="CMP-ART-010"):
        compiled(target, base)
