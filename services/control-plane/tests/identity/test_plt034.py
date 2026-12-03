"""PLT-034: verified principal kind, stable session id, staff links, founder,
staff lookup by verified channel (Q-431, Q-444, Q-450, Q-451, Q-456, Q-480, Q-490,
Q-609). Synthetic data only."""
import base64
import dataclasses
import json

import pytest
from conftest import email

from identity import (Channel, IdentityError, PrincipalKind, Realm, StaffIdentity)
from identity.tokens import decode, encode


def code(fn):
    with pytest.raises(IdentityError) as e:
        fn()
    return e.value.code


class Roles:
    def __init__(self, table):
        self.table = table

    def staff_roles_for(self, staff_id):
        return self.table.get(staff_id, frozenset())


def staff(w, sid, **kw):
    w.repo.put_staff(StaffIdentity(sid, sid, mfa_enrolled=True, **kw))


def admin_world(w):
    staff(w, "s-admin")
    staff(w, "s-2")
    staff(w, "s-3")
    w.idn.staff_roles = Roles({"s-admin": frozenset({"platform_admin"})})
    return w.staff_claims("s-admin")


# -- kind ---------------------------------------------------------------
def test_customer_and_staff_claims_are_human(w):
    assert w.claims("p-owner").kind is PrincipalKind.HUMAN
    assert w.staff_claims().kind is PrincipalKind.HUMAN
    assert w.idn.require_human(w.claims("p-owner")).kind is PrincipalKind.HUMAN


def test_agent_kind_is_refused_everywhere(w):
    now = w.clock()
    for cfg, tenant in ((w.customer_cfg, "t-a"), (w.staff_cfg, None)):
        assert code(lambda: encode(cfg, subject="x", tenant=tenant, session_version=1,
                                   mfa_satisfied=True, auth_time=now, now=now,
                                   kind=PrincipalKind.AGENT, session_id="s")) == "IDN-070"


def test_customer_service_kind_is_refused(w):
    now = w.clock()
    assert code(lambda: encode(w.customer_cfg, subject="p", tenant="t-a", session_version=1,
                               mfa_satisfied=True, auth_time=now, now=now,
                               kind=PrincipalKind.SERVICE, session_id="s")) == "IDN-070"


def test_forged_kind_value_is_refused_on_decode(w):
    tok, _ = encode(w.staff_cfg, subject="s-1", tenant=None, session_version=1,
                    mfa_satisfied=True, auth_time=w.clock(), now=w.clock(),
                    kind=PrincipalKind.HUMAN, session_id="s")
    h, c, sig = tok.split(".")
    claims = json.loads(base64.urlsafe_b64decode(c + "=="))
    claims["kind"] = "agent"
    forged = base64.urlsafe_b64encode(json.dumps(claims, sort_keys=True,
                                                 separators=(",", ":")).encode()).rstrip(b"=").decode()
    # signature no longer matches: refused before the kind is even read
    assert code(lambda: decode(f"{h}.{forged}.{sig}", w.staff_cfg, now=w.clock(),
                               tenant=None)) == "IDN-003"


def test_service_token_flow(w):
    staff(w, "svc-1", kind=PrincipalKind.SERVICE)
    assert code(lambda: w.idn.issue_staff_token("svc-1", mfa_satisfied=True,
                                                auth_time=w.clock())) == "IDN-070"
    assert code(lambda: w.idn.issue_service_token("svc-1", workload_verified=False,
                                                  auth_time=w.clock())) == "IDN-013"
    assert code(lambda: w.idn.issue_service_token("s-1", workload_verified=True,
                                                  auth_time=w.clock())) == "IDN-070"
    pair = w.idn.issue_service_token("svc-1", workload_verified=True, auth_time=w.clock())
    assert pair.refresh_token is None
    c = w.idn.verify_staff_token(pair.access_token)
    assert c.kind is PrincipalKind.SERVICE and c.mfa_satisfied is False
    # never a human decision, never a step-up, never support grants
    assert code(lambda: w.idn.require_human(c)) == "IDN-070"
    assert code(lambda: w.idn.require_step_up(c)) == "IDN-070"
    assert code(lambda: w.support.request(c, "t-a", "why", frozenset({"read"}), 600)) == "IDN-070"


def test_service_token_dies_when_staff_kind_changes(w):
    staff(w, "svc-1", kind=PrincipalKind.SERVICE)
    tok = w.idn.issue_service_token("svc-1", workload_verified=True, auth_time=w.clock())
    staff(w, "svc-1", kind=PrincipalKind.HUMAN)
    assert code(lambda: w.idn.verify_staff_token(tok.access_token)) == "IDN-070"


# -- stable session id --------------------------------------------------
def test_session_id_survives_refresh_and_differs_per_login(w):
    first = w.login("p-owner")
    sid = w.idn.verify_customer_token(first.access_token, "t-a").session_id
    second = w.idn.refresh(first.refresh_token, "t-a")
    third = w.idn.refresh(second.refresh_token, "t-a")
    for pair in (second, third):
        assert w.idn.verify_customer_token(pair.access_token, "t-a").session_id == sid
    assert w.claims("p-owner").session_id != sid
    assert w.claims("p-owner").token_id != w.claims("p-owner").session_id


def test_staff_session_id_present(w):
    assert w.staff_claims().session_id


# -- staff links and founder -------------------------------------------
def test_link_staff_is_symmetric_audited_and_readable(w):
    admin = admin_world(w)
    w.idn.link_staff(admin, "s-2", "s-3")
    assert w.idn.linked_staff_ids("s-2") == frozenset({"s-3"})
    assert w.idn.linked_staff_ids("s-3") == frozenset({"s-2"})
    assert any(e.action == "staff.link" and e.decision == "allow" for e in w.audit.events())
    w.idn.unlink_staff(admin, "s-2", "s-3")
    assert w.idn.linked_staff_ids("s-2") == frozenset()


def test_link_staff_refusals(w):
    admin = admin_world(w)
    assert code(lambda: w.idn.link_staff(admin, "s-2", "s-2")) == "IDN-071"
    assert code(lambda: w.idn.link_staff(admin, "s-2", "nobody")) == "IDN-010"
    staff(w, "svc-1", kind=PrincipalKind.SERVICE)
    assert code(lambda: w.idn.link_staff(admin, "s-2", "svc-1")) == "IDN-071"
    assert code(lambda: w.idn.linked_staff_ids("nobody")) == "IDN-010"


def test_restricted_changes_need_role_store_role_and_step_up(w):
    staff(w, "s-2")
    staff(w, "s-3")
    plain = w.staff_claims("s-2")
    # no staff role store: refused (fail closed)
    assert code(lambda: w.idn.link_staff(plain, "s-2", "s-3")) == "IDN-071"
    w.idn.staff_roles = Roles({})
    assert code(lambda: w.idn.link_staff(plain, "s-2", "s-3")) == "IDN-071"
    assert code(lambda: w.idn.set_founder(plain, "s-3", True)) == "IDN-071"

    class Boom:
        def staff_roles_for(self, _):
            raise RuntimeError

    w.idn.staff_roles = Boom()
    assert code(lambda: w.idn.link_staff(plain, "s-2", "s-3")) == "IDN-071"
    # stale MFA step-up is refused even for the role holder
    w.idn.staff_roles = Roles({"s-2": frozenset({"platform_admin"})})
    w.clock.advance(400)
    assert code(lambda: w.idn.link_staff(plain, "s-2", "s-3")) == "IDN-013"


def test_customer_and_service_cannot_change_staff(w):
    admin_world(w)
    assert code(lambda: w.idn.link_staff(w.claims("p-owner"), "s-2", "s-3")) == "IDN-006"


def test_set_founder(w):
    admin = admin_world(w)
    assert not w.idn.is_founder("s-2")
    w.idn.set_founder(admin, "s-2", True)
    assert w.idn.is_founder("s-2")
    assert code(lambda: w.idn.set_founder(admin, "s-admin", True)) == "IDN-071"  # not self
    assert code(lambda: w.idn.set_founder(admin, "s-2", "yes")) == "IDN-071"
    w.repo.put_staff(dataclasses.replace(w.repo.get_staff("s-2"), active=False))
    assert not w.idn.is_founder("s-2")
    assert not w.idn.is_founder("unknown")


# -- staff lookup by verified channel ----------------------------------
def test_staff_for_channel_and_person_overlap(w):
    staff(w, "s-2", verified_channels=frozenset({email("Shared@Example.test")}))
    staff(w, "s-3", verified_channels=frozenset({Channel("phone", "+10000000001")}))
    assert w.idn.staff_for_channel(email("shared@example.test")) == ("s-2",)
    assert w.idn.staff_for_channel(email("s1@example.test")) == ("s-1",)
    assert w.idn.staff_for_channel(email("none@example.test")) == ()
    w.add_person("p-shared", "SHARED@example.test", mfa=False)
    assert w.idn.staff_sharing_channels_with_person("p-shared") == ("s-2",)
    assert code(lambda: w.idn.staff_for_channel("shared@example.test")) == "IDN-034"
    assert code(lambda: w.idn.staff_sharing_channels_with_person("nobody")) == "IDN-010"
