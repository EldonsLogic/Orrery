"""Every way around the drafting gate, tried on `Drafter.draft_tests` (BPL-017, ADR-0065).

The gate tests of `Drafter.draft` run here again, unchanged, through the `env` of codegen_support, where each `draft` call
drafts tests and translations. A gate test added there for `draft` is a test of this path too. Left out by name: tests of
what a component draft holds."""
import inspect
import json

import pytest

import codegen_support as S
import test_drafting as T
import test_drafting_approved_record as R
from test_drafting_approved_record import *  # noqa: F401, F403
from test_drafting import (  # noqa: F401
    test_audit_gets_a_copy_and_drafted_only_after_the_rename, test_audit_is_written_before_the_rename_and_a_crash_leaves_a_record,
    test_budget_exhaustion_fails_closed, test_common_words_are_not_over_refused,
    test_engine_name_in_the_request_is_refused_before_any_model_call, test_existing_draft_is_refused_before_the_model_call,
    test_failing_audit_sink_leaves_no_draft, test_ids_in_audit_are_only_copied_when_valid,
    test_injection_in_request_is_refused_before_any_model_call, test_internal_error_is_a_refusal_with_an_audit_record,
    test_model_refusal_fails_closed, test_more_rigid_words_route_to_human, test_namespaces_in_use_are_reserved,
    test_non_staff_principal_is_refused_before_any_model_call, test_replayed_reply_is_marked_in_the_audit_record,
    test_request_refusals, test_rigid_request_routes_to_human, test_sandbox_root_inside_repo_is_refused,
    test_staff_principal_may_draft, test_stale_temp_folders_are_cleaned, test_target_created_during_the_call_is_not_overwritten,
    test_untraceable_or_empty_reply_is_refused)
from codegen_support import component_env, env  # noqa: F401  (after the star import: this `env`, not the component's)
from factory import promotion as P
from factory.codegen import codes

CONTENT = ("test_everything_the_model_is_told_comes_from_the_record", "test_a_model_reply_that_claims_approval_is_refused")
for _name in CONTENT:
    del globals()[_name]


def test_every_gate_test_of_a_component_draft_runs_here():
    theirs = {n for n in vars(R) if n.startswith("test_")}
    assert theirs - set(globals()) == set(CONTENT) and len(theirs) > 40


def test_draft_tests_takes_a_record_id_and_no_approval_or_content():
    assert list(inspect.signature(T.D.Drafter.draft_tests).parameters) == ["self", "record_id", "now", "attempt"]


@pytest.mark.parametrize("extra", [{"approved": True}, {"status": "approved"}, {"decision": {"outcome": "approved", "by": "founder-b"}}])
def test_a_reply_that_claims_approval_is_refused(env, tmp_path, extra):
    out = S.go(env(reply=json.dumps({**json.loads(S.reply_of(S.GOOD)), **extra}))[0])
    assert (out.status, out.code) == ("refused", codes.MALFORMED_OUTPUT) and T.empty(tmp_path)


# ---- the two parts of one component -------------------------------------------------------------------------------------
def test_a_component_and_its_tests_are_two_drafts_and_two_calls(component_env, env, tmp_path):
    source = T.store()
    first, _, sent_a, audit_a = component_env(source=source)
    second, _, sent_b, audit_b = env(source=source)
    a, b = T.go(first), S.go(second)
    assert (a.status, b.status) == ("drafted", "drafted"), (a.reason, b.reason)
    assert a.draft_dir != b.draft_dir and sent_a[0]["idempotency_key"] != sent_b[0]["idempotency_key"]
    assert [r["part"] for r in audit_a + audit_b] == ["component"] * 2 + ["tests"] * 2
    assert a.record["approved_record"] == b.record["approved_record"]                            # one approval, two parts
    assert (sent_a[0]["prompt_version"], sent_b[0]["prompt_version"]) == ("factory.drafter.v1", "blueprint.factory.v1")
    assert S.go(second).reason == "draft_exists"


# ---- the third person -----------------------------------------------------------------------------------------------------
def promoter(tmp_path, out, source, audit, **who):
    (tmp_path / "cand").mkdir(exist_ok=True)
    principal = dict(T.PRINCIPAL, actor_id="reviewer-2", role_ids=["component_reviewer"], **who)
    return P.Promoter(principal, tmp_path / "sbx", tmp_path / "cand", lambda name: dict(out.record), audit.append, source)


@pytest.mark.parametrize("who,code,reason", [
    ({"actor_id": "requester-1"}, P.SELF_REVIEW, "reviewer_is_requester"),
    ({"actor_id": "founder-b"}, P.SELF_REVIEW, "reviewer_is_approver"),
    ({"actor_id": "Reviewer-C"}, P.SELF_REVIEW, "reviewer_is_approver"),
    ({"role_ids": ["component_requester"]}, P.NO_REVIEWER, "component_reviewer_role_required"),
    ({"mfa_satisfied": False}, P.NO_REVIEWER, "verified_staff_reviewer_required"),
    ({"agent_id": "ag_1"}, P.NO_REVIEWER, "verified_staff_reviewer_required"),
    ({}, None, None)])
def test_only_a_third_person_promotes_drafted_tests(env, tmp_path, who, code, reason):
    source, audit = T.store(), []
    out = S.go(env(source=source)[0])
    review = {"draft": out.draft_dir.name, **{k: out.record[k] for k in ("manifest_sha256", "files_sha256")}}
    p = promoter(tmp_path, out, source, audit)
    p.principal.update(who)
    got = p.promote(review, "2026-11-24T09:00:00Z")
    assert (got.code, got.reason) == (code, reason) and [x.name for x in (tmp_path / "cand").iterdir()] == ([] if code else [out.draft_dir.name])
    assert audit[-1]["part"] == (None if code == P.NO_REVIEWER else "tests")


@pytest.mark.parametrize("approved_says", [False, True])
def test_a_candidate_never_carries_a_claim_nobody_checked(env, tmp_path, approved_says):
    def claim(rec):
        m = rec["draft"]["manifest"]
        m["i18n"]["rtlVerified"], m["tests"][0]["blocking"] = True, False
        m["dataHandling"].update(storesPersonalData=approved_says, promotableToLibrary=True)
    source, audit = T.store(), []
    out = S.go(env(source=source)[0], claim)
    assert out.status == "drafted", out.reason
    review = {"draft": out.draft_dir.name, **{k: out.record[k] for k in ("manifest_sha256", "files_sha256")}}
    got = promoter(tmp_path, out, source, audit).promote(review, "2026-11-24T09:00:00Z")
    assert got.status == "promoted", got.reason
    for folder in (out.draft_dir, got.candidate_dir):
        m = json.loads((folder / "component" / "manifest.json").read_text(encoding="utf-8"))
        assert m["i18n"] == {"locales": ["ar", "en"], "rtlVerified": False} and all(t["blocking"] is True for t in m["tests"])
        assert m["dataHandling"] == {"storesPersonalData": True, "sendsDataToModels": False, "promotableToLibrary": False}
    approved = source.get(T.CR.RID)["draft"]["manifest"]
    assert approved["i18n"]["rtlVerified"] is True                                     # the record itself is not rewritten


@pytest.mark.parametrize("part", [None, "", "code", ["tests"]])
def test_a_draft_of_no_known_part_is_not_promoted(env, tmp_path, part):
    source, audit = T.store(), []
    out = S.go(env(source=source)[0])
    out.record["part"] = part
    review = {"draft": out.draft_dir.name, **{k: out.record[k] for k in ("manifest_sha256", "files_sha256")}}
    got = promoter(tmp_path, out, source, audit).promote(review, "2026-11-24T09:00:00Z")
    assert (got.code, got.reason) == (P.NOT_FOUND, "no_drafted_record") and list((tmp_path / "cand").iterdir()) == []
