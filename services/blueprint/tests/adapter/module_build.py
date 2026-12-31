"""What the module cases share: a build of the test adapter that lets the settings of a certified component through, a site
that stands on a Blueprint revision, and calls that state the contract version of their artifact. Cases on them say nothing
about any other adapter: what each adapter that lists 0.5.0 has to pass goes through the harness."""
import copy
import json
import marshal
import sys
from pathlib import Path

from adapter import testkit as t
from adapter.fake import SECTION_OF, FakeAdapter
from adapter.harness import FakeHarness
from conftest import CheckedHarness, optional

sys.path += [str(Path(__file__).resolve().parents[1] / "compiler"), str(Path(__file__).resolve().parents[2] / "diff")]
import module_samples as M  # noqa: E402
import cmp_helpers as H  # noqa: E402
from compiler import compile_blueprint, core  # noqa: E402

REFUSALS = core.refusals
KEYS = ("crm", "manufacturing", "marketing", "projects")


def revision(on, number):
    """The example with these modules only, as a Blueprint that stands on its own: what one of them takes from another that is
    not there goes too (the campaign of crm, the product blocks of marketing)."""
    bp = M._with(on, number)
    if "crm" in on and "marketing" not in on:
        del bp["modules"]["crm"]["entities"]["campaign"]
        bp["modules"]["crm"]["campaignLink"] = False
    if "marketing" in on and "manufacturing" not in on:
        for template in bp["modules"]["marketing"]["emailTemplates"]:
            for variant in template["variants"]:
                variant["blocks"] = [b for b in variant["blocks"] if b["type"] != "product"]
    return bp


REGISTRY = H.registry(M.manifests())  # the compiler only reads it
_made: dict[bytes, bytes] = {}


def compiled(target, base=None, mapping=None):
    """The compiler's artifact for a change between two revisions, each with the example mapping as it needs it (or `mapping`, that
    of the target). The compiler gives the same artifact for the same input, so each is compiled once in a run. It is kept as bytes:
    every caller gets an artifact of its own, and what a case does to it reaches no other case."""
    mapping, own = mapping or M.mapping_for(target), core.refusals is REFUSALS  # not while a case has changed the compiler
    asked = marshal.dumps((target, base, mapping), 2)
    if own and asked in _made:
        return marshal.loads(_made[asked])
    r = compile_blueprint(target, REGISTRY, mapping, environment="sandbox", base=base,
                          base_mapping=M.mapping_for(base) if base else None, artifact_schemas=["0.3.0", "0.4.0", "0.5.0"],
                          adapter_features={"splitLinkCycles": True})
    assert r.ok, [str(i) for i in r.errors]
    if own:
        _made[asked] = marshal.dumps(r.artifact, 2)
    return r.artifact


class WithCertified(FakeAdapter):
    """Lets the settings of a certified component through, which the contract blocks until BPL-057 and BPL-058: the only way to
    run what it says of `manufacturing`, and of documents in it."""
    certified_only = staticmethod(lambda key, node: False)


def sample(name):
    return json.loads((t.EXAMPLES / f"compiled-artifact-v0-5-module-{name}.json").read_text(encoding="utf-8"))


def site_on(bp, art, adapter=None, applied=None):
    """A site that holds the revision `bp`: the one before `art`, or, with `applied`, the one that `art` led to."""
    h = CheckedHarness(FakeHarness(adapter or WithCertified()))
    assert t.provision(h, site_class="sandbox", target=art["engineTarget"], blueprint_id=art["blueprint"]["id"])["ok"]
    site = h.adapter.sites["t_alpha"]
    site.config.update({s: copy.deepcopy(bp.get(s, [])) for s in SECTION_OF.values()}, modules=copy.deepcopy(bp.get("modules", {})))
    site.history = [{"artifactId": "art_" + "0" * 32, "revision": art["blueprint"]["base"]}]
    if applied:
        site.history.append({"artifactId": art["artifactId"], "revision": art["blueprint"]["target"]})
        trial = copy.deepcopy(site)  # the record of the site from before `art`: its undo gives it
        for step in art["inverse"]["steps"]:
            h.adapter._exec(trial, step)
        site.undo[art["artifactId"]] = {"digest": art["inverse"]["integrity"]["contentHash"], "roles": {}, "changed": {}, "exact": True,
                                        "before": h.adapter._export(trial)["sections"], "moved": [], "touched": []}
    site.applied, site.applied_ids = copy.deepcopy(site.history[-1]), {a["artifactId"] for a in site.history}
    return h


def send(h, op, artifact, version=None, **more):
    return h.call(op, t.ctx(version=version or artifact["artifactSchema"]), {"artifact": artifact, **more})


def plan(h, artifact):
    r = send(h, "plan", artifact)
    assert r["ok"], r
    return r["result"]


def reasons(h, artifact):
    return [(s["disposition"], s.get("reasonCode")) for s in plan(h, artifact)["steps"]]


def apply_call(h, artifact):
    planned = plan(h, artifact)
    return send(h, "apply", artifact, idempotencyKey=t.key(), planToken=planned["planToken"], approvals=t.approvals_for(planned, artifact))


def apply(h, artifact):
    r = apply_call(h, artifact)
    assert r["ok"], r
    return r["result"]


def rollback_call(h, forward):
    return h.call("rollback", t.ctx(version=forward["artifactSchema"]), {
        "idempotencyKey": t.key(), "forwardArtifact": forward, "reason": "owner_request",
        "approvals": {"rollbackApproved": t.ulid(), "gateApproved": t.ulid()}})


def rollback(h, forward):
    r = rollback_call(h, forward)
    assert r["ok"], r
    return r["result"]


def modules(h):
    return t.export(h)["export"]["sections"].get("modules")


def gives_mapping(h, bp, mapping=None):
    """`mapping`, or the example mapping as this revision needs it, through the harness, for an adapter that lists 0.5.0: it needs one (9.4 item 8)."""
    if "0.5.0" in h.call("capabilities", t.ctx("platform"), {})["result"]["artifactSchemaVersions"]:
        optional(h.use_mapping, mapping or M.mapping_for(bp), bp["meta"]["revision"])


def new_site(bp, adapter=None):
    h = CheckedHarness(FakeHarness(adapter or WithCertified()))
    assert t.provision(h, site_class="sandbox", target=bp["meta"]["engineTarget"], blueprint_id=bp["meta"]["id"])["ok"]
    return h


def through(*revisions, mappings=None, adapter=None):
    """(a site on which these revisions were applied one after the other, the artifacts). The adapter has the example mapping as
    each revision needs it, or the one of `mappings` for that revision number; the compiler always has the first."""
    h, before, arts = new_site(revisions[0], adapter), None, []
    for bp in revisions:
        number = bp["meta"]["revision"]
        h.adapter.use_mapping((mappings or {}).get(number) or M.mapping_for(bp), number)
        arts.append(compiled(bp, before))
        assert apply(h, arts[-1])["status"] == "applied", reasons(h, arts[-1])
        before = bp
    return h, arts


def next_plan(h, base, target, mapping=None):
    """The artifact of the next revision; the adapter gets `mapping` for it, or the example mapping as it needs it."""
    h.adapter.use_mapping(mapping or M.mapping_for(target), target["meta"]["revision"])
    return compiled(target, base)


def judged(h, artifact):
    """(kind, pointer) -> reason code of every step that `plan` blocks."""
    steps = {s["seq"]: s for s in artifact["steps"]}
    return {(steps[s["seq"]]["kind"], steps[s["seq"]]["pointer"]): s["reasonCode"] for s in plan(h, artifact)["steps"]
            if s["disposition"] == "blocked"}


def together_plan(h, base, target):
    """Like `next_plan`, for an artifact that the compiler refuses to make (9.5: what cannot be undone goes first, in a plan of its
    own). An adapter has to judge it all the same, because nobody proves to it who made an artifact."""
    h.adapter.use_mapping(M.mapping_for(target), target["meta"]["revision"])
    return M.between(base, target)
