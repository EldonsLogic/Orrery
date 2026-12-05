"""BPL-071: the component request pipeline accepts gap requests of kind `vat`, `payroll`, `wps` (DSC-020) and routes them
to the human-built path: they are rigid-zone (RULES 21, 30), so no agent ever drafts them, whatever `kind_hint` says,
and a refused request cannot be drafted, reviewed or approved (it never reaches a component, so never production)."""
import pytest
from cr_support import AGENT, REVIEWER, CLERK, TEN, T0, T1, T2, T3, ask, build, forge, gap

from component_request import RequestError, codes

STATUTORY = ("vat", "payroll", "wps")


@pytest.mark.parametrize("kind", STATUTORY)
@pytest.mark.parametrize("hint", ["rigid", "configurable"])
def test_statutory_kinds_are_accepted_and_refused_for_drafting(kind, hint):
    s, d = build()
    out = ask(s, gap(ref=f"{kind}.sa", kind=kind, hint=hint, evidence=[{"kind": "blueprint", "id": "/compliance/vat"}]), T0, TEN)
    assert out["outcome"] == "refused"
    rec = out["request"]
    assert rec["need"]["kind"] == kind and rec["status"] == codes.REFUSED
    assert rec["refusal"]["code"] == codes.FORBIDDEN_SCOPE and rec["refusal"]["route"] == "human_built"
    assert rec["history"][-1]["detail"] == {"why": "rigid_or_compliance", "kind": kind}
    assert d.briefs == []                                  # the model never saw it


@pytest.mark.parametrize("kind", STATUTORY)
def test_a_refused_statutory_request_cannot_be_drafted_or_approved(kind):
    s, _ = build()
    rec = ask(s, gap(ref=f"{kind}.sa", kind=kind, hint="rigid"), T0, TEN)["request"]
    for fn in (lambda: s.draft(rec["id"], T1, AGENT), lambda: s.submit_for_review(rec["id"], T2, CLERK),
               lambda: s.approve(rec["id"], REVIEWER, T3), lambda: s.reopen(rec["id"], REVIEWER, T3)):
        with pytest.raises(RequestError) as e:
            fn()
        assert e.value.code == codes.BAD_TRANSITION


@pytest.mark.parametrize("kind", STATUTORY)
def test_a_store_writer_who_reopens_a_statutory_request_still_cannot_get_it_drafted(kind):
    """Even with the integrity key, moving the record back to `requested` does not help: the need is re-judged."""
    s, d = build()
    rec = ask(s, gap(ref=f"{kind}.sa", kind=kind, hint="rigid"), T0, TEN)["request"]

    def back_to_requested(x):
        x["status"], x["refusal"] = codes.REQUESTED, None
        x["history"][-1]["to"] = codes.REQUESTED
    forge(s, rec["id"], back_to_requested, reseal=True)
    out = s.draft(rec["id"], T1, AGENT)
    assert out["status"] == codes.REFUSED and out["draft"] is None


def test_record_check_accepts_statutory_kinds():
    s, _ = build()
    rec = ask(s, gap(ref="wps.sa", kind="wps", hint="rigid"), T0, TEN)["request"]
    assert s.get(rec["id"])["need"]["kind"] == "wps"
    assert s.invalid() == []


def test_unknown_kinds_are_still_malformed():
    s, _ = build()
    for kind in ("gosi", "tax", "Integration", "PLATFORM", ""):
        with pytest.raises(RequestError) as e:
            ask(s, gap(ref=f"{kind}.sa", kind=kind, hint="rigid"), T0, TEN)
        assert e.value.code == codes.MALFORMED_INTAKE


NOT_DRAFTABLE = (("integration", "integration.stripe"), ("platform", "platform.roles"))


@pytest.mark.parametrize("kind,ref", NOT_DRAFTABLE)
@pytest.mark.parametrize("hint,code,why", [("rigid", codes.FORBIDDEN_SCOPE, "rigid_or_compliance"),
                                           ("configurable", codes.UNCLASSIFIED, "not_draftable")])
def test_integration_and_platform_kinds_are_accepted_and_refused_to_the_human_built_path(kind, ref, hint, code, why):
    """DSC-020 emits these two kinds (Eldon, 2026-12-04): accepted and recorded, then refused at once (route
    human_built) before any classification, so no model drafts a connector or the roles and approvals capability."""
    s, d = build()
    out = ask(s, gap(ref=ref, kind=kind, hint=hint), T0, TEN)
    rec = out["request"]
    assert out["outcome"] == "refused" and rec["status"] == codes.REFUSED
    assert rec["need"]["kind"] == kind
    assert rec["refusal"]["code"] == code and rec["refusal"]["route"] == "human_built"
    assert rec["history"][-1]["detail"] == {"why": why, "kind": kind}
    assert d.briefs == []                                  # the model never saw it
    assert s.invalid() == []


@pytest.mark.parametrize("kind,ref", NOT_DRAFTABLE)
def test_a_refused_integration_or_platform_request_cannot_be_drafted_or_approved(kind, ref):
    s, d = build()
    rec = ask(s, gap(ref=ref, kind=kind, hint="configurable"), T0, TEN)["request"]
    for fn in (lambda: s.draft(rec["id"], T1, AGENT), lambda: s.submit_for_review(rec["id"], T2, CLERK),
               lambda: s.approve(rec["id"], REVIEWER, T3), lambda: s.reopen(rec["id"], REVIEWER, T3)):
        with pytest.raises(RequestError) as e:
            fn()
        assert e.value.code == codes.BAD_TRANSITION
    assert d.briefs == []


@pytest.mark.parametrize("kind,ref", NOT_DRAFTABLE)
def test_a_store_writer_who_reopens_an_integration_or_platform_request_still_cannot_get_it_drafted(kind, ref):
    s, d = build()
    rec = ask(s, gap(ref=ref, kind=kind, hint="configurable"), T0, TEN)["request"]

    def back_to_requested(x):
        x["status"], x["refusal"] = codes.REQUESTED, None
        x["history"][-1]["to"] = codes.REQUESTED
    forge(s, rec["id"], back_to_requested, reseal=True)
    out = s.draft(rec["id"], T1, AGENT)
    assert out["status"] == codes.REFUSED and out["draft"] is None
    assert d.briefs == []
