"""WEB-010, ADR-0159: who sees the people of a company, and that what they see is true."""
import dataclasses
import json
import logging

import pytest
from members_support import A, ACCOUNTANT, ADMIN, B, BLUEPRINT, INVITE, OWNER, SALES, T0

from identity import Channel, IdentityError, Membership, RoleInfo
from identity.service import secret_hash
from members import MembersError, directory


def code(fn, *a, **k):
    with pytest.raises(MembersError) as e:
        fn(*a, **k)
    return e.value.code


def names(answer):
    return [m["name"] for m in answer["members"]]


# --- who may see ------------------------------------------------------------------------------------------------
def test_an_owner_and_an_admin_see_the_people_of_their_own_company_only(w):
    assert names(w.read()) == names(w.read("p-admin")) == ["Adam Sample", "Huda Sample", "سالم تجريبي"]
    assert names(w.read("p-other", B)) == ["Other Company Owner"]


def test_any_other_member_is_refused_and_told_nothing(w):
    w.join("p-acct", "Sample Accountant", ACCOUNTANT)
    w.join("p-none", "No Role")
    for pid in ("p-sales", "p-acct", "p-none"):
        assert code(w.read, pid) == "MBR-001"
        assert w.routes.list(w.claims(pid)) == (403, {"code": "MBR-001"})


def test_an_owner_who_is_no_admin_in_the_plan_still_sees_the_people(w):
    w.held[(A, "p-owner")] = (RoleInfo("owner", functions=frozenset({"owner"}), scope_type="company"),)
    assert len(w.read()["members"]) == 3


@pytest.mark.parametrize("role", [ADMIN, OWNER])
@pytest.mark.parametrize("scope", ["branch", "warehouse", "department", "own_records", "assigned_records", "", "Company", None])
def test_an_owner_or_admin_role_that_is_not_for_the_whole_company_or_does_not_say_so_is_refused(w, role, scope):
    w.invite()
    w.held[(A, "p-admin")] = (dataclasses.replace(role, scope_type=scope),)
    assert w.routes.list(w.claims("p-admin")) == (403, {"code": "MBR-001"})
    assert w.routes.change_role(w.claims("p-admin")) == (403, {"code": "MBR-001"})
    w.held[(A, "p-admin")] += (ACCOUNTANT,)  # a plain role for the whole company does not widen the narrow one
    assert code(w.read, "p-admin") == "MBR-001"
    w.held[(A, "p-admin")] += (ADMIN,)
    assert len(w.read("p-admin")["members"]) == 3


def test_a_role_store_that_names_no_scope_opens_the_list_to_nobody():
    assert RoleInfo("owner", is_admin=True, functions=frozenset({"owner"})).scope_type is None


def test_a_role_taken_away_a_suspension_and_an_ended_session_stop_the_next_read(w):
    c = w.claims("p-owner")
    w.held[(A, "p-owner")] = (SALES,)
    assert code(w.directory.read, c) == "MBR-001"
    w.held[(A, "p-owner")] = (OWNER,)
    assert w.directory.read(c)["members"]
    w.repo.bump_membership_session("p-owner", A)
    assert code(w.directory.read, c) == "denied"


def test_what_is_not_a_live_customer_sign_in_with_a_second_factor_gets_nothing(w):
    pair = w.idn.issue_staff_token("s-1", mfa_satisfied=True, auth_time=T0)
    staff = w.idn.verify_staff_human_token(pair.access_token)
    old, weak = w.claims("p-owner"), w.claims("p-sales", mfa=False)
    w.held[(A, "p-sales")] = (OWNER,)  # became an owner after a sign-in without a second factor
    for bad in (None, {"subject": "p-owner", "tenant": A}, staff):
        assert w.routes.list(bad) == (401, {"code": "denied"})
    assert {e[3:] for e in w.logged()} == {(None, None)}  # above all no staff id in the log of the customers
    assert w.routes.list(weak) == (401, {"code": "denied"})
    assert w.logged()[-1] == ("member.list", "deny", "denied", "p-sales", A)  # the company sees a try with a password only
    w.t += 3600
    assert w.routes.list(old) == (401, {"code": "denied"})


# --- what is true about people -----------------------------------------------------------------------------------
def test_each_person_is_shown_with_the_roles_and_the_state_the_control_plane_holds(w):
    w.held[(A, "p-sales")] = (SALES, ACCOUNTANT)
    w.repo.bump_membership_session("p-admin", A, status=type(w.repo.get_membership("p-admin", A).status).SUSPENDED)
    got = w.read()["members"]
    assert [(m["name"], m["roleIds"], m["status"], m["self"]) for m in got] == [
        ("Adam Sample", ["it_admin"], "suspended", False), ("Huda Sample", ["owner"], "active", True),
        ("سالم تجريبي", ["sales_rep", "accountant"], "active", False)]


def test_someone_who_left_is_off_the_list_at_once(w):
    w.repo.remove_membership_recording_version("p-sales", A, at=w.t)
    assert names(w.read()) == ["Adam Sample", "Huda Sample"]


def test_an_account_that_is_switched_off_or_gone_is_not_called_active(w):
    w.repo._store_person(dataclasses.replace(w.repo.get_person("p-sales"), active=False))
    w.repo.put_membership(Membership("p-gone", A))
    got = {m["name"]: m["status"] for m in w.read()["members"]}
    assert got == {"Adam Sample": "active", "Huda Sample": "active", "سالم تجريبي": "closed", None: "closed"}


def test_no_id_that_works_outside_this_answer_leaves(w):
    w.invite()
    secret_hashes = [i.invite_hash for i in w.invites_of(A)]
    text = json.dumps(w.read())
    assert not any(x in text for x in ("p-owner", "p-admin", "p-sales", A, *secret_hashes))
    assert [m["ref"] for m in w.read()["members"]] == ["m1", "m2", "m3"]


def test_a_name_cannot_carry_signs_that_reorder_or_hide_text(w):
    w.repo.put_person(dataclasses.replace(w.repo.get_person("p-sales"), display_name="\u202eadmin\u2066  Sample\x00\n"))
    assert "admin Sample" in names(w.read())
    w.repo.put_person(dataclasses.replace(w.repo.get_person("p-sales"), display_name="\u202e"))
    assert None in names(w.read())
    w.repo.put_person(dataclasses.replace(w.repo.get_person("p-sales"), display_name="\u3164 \ufe0f"))  # blank glyphs
    assert None in names(w.read())


def test_an_invite_address_shows_where_a_hidden_sign_or_a_space_is_and_never_reads_as_another_one(w):
    for typed, shown in {"bo\u200bss@example.test": "bo\ufffdss@example.test", "bo\u3164ss@example.test": "bo\ufffdss@example.test",
                         "bo\u00a0ss@example.test": "bo\ufffdss@example.test", "bo\nss@example.test": "bo\ufffdss@example.test",
                         "bo ss@example.test": "bo\ufffdss@example.test", "bo  ss@example.test": "bo\ufffd\ufffdss@example.test",
                         "\u202e": "\ufffd"}.items():
        w.repo._invites.clear()
        w.invite(typed)
        assert [i["address"] for i in w.read()["invites"]] == [shown]


def test_a_text_that_is_cut_says_so(w):
    w.invite("a" * directory.MAX_ADDRESS)
    assert w.read()["invites"][0]["address"] == "a" * directory.MAX_ADDRESS
    w.repo._invites.clear()
    w.invite("a" * directory.MAX_ADDRESS + "@example.test")
    assert w.read()["invites"][0]["address"] == "a" * (directory.MAX_ADDRESS - 1) + "…"
    w.repo.put_person(dataclasses.replace(w.repo.get_person("p-sales"), display_name="b" * (directory.MAX_NAME + 1)))
    assert "b" * (directory.MAX_NAME - 1) + "…" in names(w.read())


# --- open invites -----------------------------------------------------------------------------------------------
def test_open_invites_are_shown_and_used_or_ended_ones_are_not(w):
    w.join("p-new", "New Person", tenant=B)
    used = w.invite("p-new@example.test")
    w.invites.accept(used, "p-new")
    w.invite("ended@example.test", ttl=60)
    w.t += 60  # an invite ends at its last second, as `accept` counts it
    w.invite("+966500000001", kind="phone")
    refs = {m["name"]: m["ref"] for m in w.read()["members"]}
    assert w.read()["invites"] == [{"kind": "phone", "address": "+966500000001", "expiresAt": w.t + 72 * 3600,
                                    "invitedBy": refs["Huda Sample"]}]


def test_an_invite_that_is_withdrawn_or_whose_sender_left_is_off_the_list(w):
    w.may[(A, "p-admin")] = INVITE
    theirs, ours, stays = w.invite("a@example.test", by="p-admin"), w.invite("b@example.test"), w.invite("c@example.test")
    assert [i["address"][0] for i in w.read()["invites"]] == ["a", "b", "c"]
    w.invites.withdraw(w.claims("p-owner"), A, secret_hash(ours))
    w.repo.remove_membership_recording_version("p-admin", A, at=w.t)
    assert [i["address"][0] for i in w.read()["invites"]] == ["c"]
    other = w.repo.get_person("p-other")
    w.repo.put_person(dataclasses.replace(other, verified_channels=frozenset(
        Channel("email", f"{x}@example.test") for x in "abc")))
    for secret in (theirs, ours):  # what the list leaves out lets nobody in
        with pytest.raises(IdentityError, match="IDN-031"):
            w.invites.accept(secret, "p-other")
    assert w.invites.accept(stays, "p-other").tenant_id == A


# --- roles of the applied plan ----------------------------------------------------------------------------------
def test_the_roles_come_from_the_applied_plan_with_their_place_names(w):
    got = {r["id"]: r for r in w.read()["roles"]}
    assert got["owner"] == {"id": "owner", "labels": {"en": "Owner", "ar": "المالك"}, "function": "owner",
                            "scope": {"type": "company", "places": []}, "isAdmin": True}
    assert got["sales_rep"]["scope"] == {"type": "branch", "places": [{"en": "Riyadh branch", "ar": "فرع الرياض"}]}
    assert got["sales_rep"]["isAdmin"] is False and set(got) == {"owner", "sales_rep", "accountant"}


# --- all or nothing ---------------------------------------------------------------------------------------------
def with_role(**change):
    return {**BLUEPRINT, "roles": [{**BLUEPRINT["roles"][0], **change}]}


def _boom(*_, **__):
    raise TimeoutError("store is away")


@pytest.mark.parametrize("fault", [
    lambda w: w.held.update({(A, "p-owner"): TimeoutError()}),  # the reader's own roles: no reason to sign in again
    lambda w: w.held.update({(A, "p-sales"): TimeoutError()}),
    lambda w: w.held.update({(A, "p-sales"): ("sales_rep",)}),
    lambda w: w.held.update({(A, "p-sales"): (RoleInfo("Sales Rep"),)}),
    lambda w: w.held.update({(A, "p-sales"): (SALES,) * (directory.MAX_HELD + 1)}),
    lambda w: w.held.update({(A, "p-sales"): (dataclasses.replace(SALES, scope_type=1),)}),
    lambda w: setattr(w.repo, "memberships_for_tenant", _boom),
    lambda w: setattr(w.repo, "memberships_for_tenant", lambda t: (Membership("p-owner", A), Membership("p-other", B))),
    lambda w: setattr(w.repo, "memberships_for_tenant", lambda t: tuple(Membership(f"p-{i}", A) for i in range(1001))),
    lambda w: setattr(w.directory, "invites", _boom),
    lambda w: setattr(w.directory, "invites", None),
    lambda w: setattr(w.directory, "invites", lambda t: tuple(dataclasses.replace(i, tenant_id=B) for i in w.invites_of(A))),
    lambda w: setattr(w.directory, "invites",
                      lambda t: (dataclasses.replace(w.invites_of(A)[0], channel=Channel("fax", "1")),)),
    lambda w: setattr(w.directory, "blueprint", _boom),
    lambda w: w.plans.update({A: with_role(labels={"en": "Owner", "ar": "\u202e"})}),
    lambda w: w.plans.update({A: with_role(scope={"type": "branch", "values": ["riyadh"] * (directory.MAX_PLACES + 1)})}),
    lambda w: w.plans.update({A: {**w.plans[A], "roles": []}}),
    lambda w: w.plans.update({A: {**w.plans[A], "roles": w.plans[A]["roles"][:1] * (directory.MAX_ROLES + 1)}}),
    lambda w: w.plans.update({A: {**w.plans[A], "locations": []}}),
])
def test_a_part_that_cannot_be_read_gives_a_plain_refusal_and_no_half_list(w, fault):
    w.invite()
    c = w.claims("p-owner")
    fault(w)
    assert w.routes.list(c) == (503, {"code": "MBR-002"})


@pytest.mark.parametrize("fault, part", [
    (lambda w: w.held.update({(A, "p-owner"): TimeoutError("Huda")}), "roles of the reader"),
    (lambda w: setattr(w.repo, "memberships_for_tenant", _boom), "people: TimeoutError"),
    (lambda w: w.held.update({(A, "p-sales"): (RoleInfo("Sales Rep"),)}), "roles of a person: MembersError"),
    (lambda w: setattr(w.directory, "invites", _boom), "invites: TimeoutError"),
    (lambda w: setattr(w.directory, "blueprint", _boom), "roles: TimeoutError"),
    (lambda w: w.plans.update({A: {**w.plans[A], "locations": []}}), "places: KeyError"),
])
def test_our_log_says_which_part_failed_and_holds_no_name(w, fault, part, caplog):
    w.invite()
    c = w.claims("p-owner")
    fault(w)
    with caplog.at_level(logging.ERROR, "members"):
        assert w.routes.list(c) == (503, {"code": "MBR-002"})
    assert [r.getMessage() for r in caplog.records] == [f"members: member.list failed ({part})"]


def test_the_limits_refuse_a_list_that_is_too_long_and_never_cut_it(w):
    first = w.repo.get_membership("p-owner", A)
    many = (first, *(Membership(f"p-{i}", A) for i in range(directory.MAX_MEMBERS - 1)))
    w.repo.memberships_for_tenant = lambda t: many
    assert len(w.read()["members"]) == directory.MAX_MEMBERS
    w.invite()
    still_open = w.invites_of(A)[0]
    w.directory.invites = lambda t: (still_open,) * directory.MAX_INVITES
    assert len(w.read()["invites"]) == directory.MAX_INVITES
    w.directory.invites = lambda t: (still_open,) * (directory.MAX_INVITES + 1)
    assert code(w.read) == "MBR-002"
    w.directory.invites = w.invites_of
    w.held[(A, "p-sales")] = (SALES,) * directory.MAX_HELD
    w.plans[A] = with_role(scope={"type": "branch", "values": ["riyadh"] * directory.MAX_PLACES})
    assert len(w.read()["roles"][0]["scope"]["places"]) == directory.MAX_PLACES


def test_a_full_answer_of_the_invite_store_is_refused_also_when_one_of_them_has_just_ended(w):
    w.invite()
    still_open = w.invites_of(A)[0]
    just_ended = dataclasses.replace(still_open, expires_at=w.t)
    stored = (just_ended,) + (still_open,) * (directory.MAX_INVITES + 5)
    w.directory.invites = lambda t: stored[:directory.MAX_INVITES + 1]  # the store stops there, so more may be open
    assert code(w.read) == "MBR-002"
    w.directory.invites = lambda t: stored[:directory.MAX_INVITES]  # not full, so it is all there is
    assert len(w.read()["invites"]) == directory.MAX_INVITES - 1


# --- the log ----------------------------------------------------------------------------------------------------
def test_each_read_and_each_refusal_is_logged_with_the_person_and_no_names(w):
    w.read()
    code(w.read, "p-sales")
    assert w.logged() == [("member.list", "allow", "OK", "p-owner", A), ("member.list", "deny", "MBR-001", "p-sales", A)]


def test_a_caller_who_was_not_verified_writes_into_no_companys_log(w):
    class Forged:
        subject, tenant = "p-owner", A
    assert code(w.directory.read, Forged()) == "denied"
    assert w.logged() == [("member.list", "deny", "denied", None, None)] and w.audit.for_tenant(A) == ()


def test_without_the_log_nothing_is_shown(w, caplog):
    c, weak = w.claims("p-owner"), w.claims("p-sales")
    w.audit.record = _boom
    assert code(w.directory.read, c) == "MBR-002"
    caplog.clear()
    assert code(w.directory.read, weak) == "MBR-001"  # a refusal stays the refusal it was
    assert [r.getMessage() for r in caplog.records] == ["members: a refused member.list is not in the audit log (TimeoutError)"]


# --- changing a role: not possible yet ---------------------------------------------------------------------------
def test_nobody_changes_a_role_here_and_the_list_says_so(w):
    before = dict(w.held)
    assert w.read()["canChangeRoles"] is False
    assert w.routes.change_role(w.claims("p-owner")) == (501, {"code": "MBR-003"})
    assert w.routes.change_role(w.claims("p-sales")) == (403, {"code": "MBR-001"})
    assert w.routes.change_role(None) == (401, {"code": "denied"})
    assert w.held == before
    assert [e[:3] for e in w.logged()][1:] == [("member.role_change", "deny", c) for c in ("MBR-003", "MBR-001", "denied")]
