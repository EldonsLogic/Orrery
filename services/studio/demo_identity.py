"""Local-only owner identity for the demo host's decisions (WEB-062, ADR-0133, Q-897 option b). Synthetic owner only.

The REAL `IdentityService` and `MfaService` (services/control-plane/identity) run here with three TEST-ONLY parts, which
exist for tests and for this loopback demo and nowhere else: the `TestOnlyHmacSha256Signer`, the in-memory factor and
identity stores, and the test `FakeBox` (services/control-plane/tests/identity/mfa_helpers.py; its folder is on the
import path for that one import only). Nothing is stored on disk; a restart forgets everything.

- Enrolment: `begin_enrolment` returns the TOTP secret and otpauth URI, which the host prints to its own terminal only
  (no QR service, no network). `confirm_enrolment` takes the first code from the owner's authenticator app through the
  real `confirm_totp_enrolment` (its own attempt counter). Until then `ready` is False and no decision is served.
- Session: the owner's session is a real customer token minted after enrolment (mfa true) and re-verified on every use;
  the demo token printed at start stands in for the first factor (there is no password).
- Step-up (ADR-0047 F2, ADR-0124, Q-544, Q-505): `grant` runs the real `step_up_for` (fresh TOTP, the real escalating
  attempt key, replay refused by the counter compare-and-set) and returns a single-use ticket bound to the session,
  the action, the Blueprint id and the digest of the exact decision request. `available` is the NON-consuming check
  for that same ticket (a read of the grant the store holds, nothing removed); `redeem` spends it through the real
  `redeem_step_up`. So the flow's `step_up_available` and the step-up its `resolve(..., step_up=True)` or the build
  machine's gate consume are one and the same ticket."""
from __future__ import annotations

import secrets
import sys
import threading
import time

from . import _paths as P

_CP = P.REPO / "services" / "control-plane"
if str(_CP) not in sys.path:
    sys.path.append(str(_CP))

from identity import (AuditLog, IdentityError, IdentityService, InMemoryRepository, Membership,  # noqa: E402
                      Person, Realm, RealmConfig, RoleInfo, TenantState, TestOnlyHmacSha256Signer)
from identity.mfa import InMemoryFactorRepository, MfaConfig, MfaService  # noqa: E402
from identity.mfa import stepup  # noqa: E402
from identity.policy import is_owner  # noqa: E402

ACTION = "owner_approval.decide"
SOURCE = "loopback"  # the one client source of a loopback demo; any other is refused
OWNER_ROLE = RoleInfo("owner", is_admin=True, functions=frozenset({"owner"}))


def _test_box():
    """The test SecretBox (Q-897: the standard library has no AEAD). Test-only, demo-only: its folder is on the import
    path for this one import and taken off again."""
    folder = str(_CP / "tests" / "identity")
    sys.path.insert(0, folder)
    try:
        import mfa_helpers
    finally:
        sys.path.remove(folder)
    return mfa_helpers.FakeBox()


class _Factors(InMemoryFactorRepository):
    """The in-memory factor store plus one non-consuming read of a step-up grant (Q-505). It returns the grant the
    store holds for a ticket hash and removes nothing; `take_step_up` stays the only way to spend it."""

    def peek_step_up(self, ticket_hash):
        with self._lock:
            return self._grants.get(ticket_hash)


class _Roles:
    def __init__(self, tenant, subject):
        self._key = (tenant, subject)

    def roles_for(self, tenant_id, person_id):
        return (OWNER_ROLE,) if (tenant_id, person_id) == self._key else ()

    def permissions_for(self, tenant_id, person_id):
        return frozenset()


class _NoPassword:
    def verify(self, realm, subject_id, password):
        return False  # the demo has no password sign-in


class _LoopbackSource:
    def allow(self, source, now):
        return source == SOURCE


class DemoIdentity:
    def __init__(self, tenant: str, subject: str, *, clock=None, issuer_label: str = "Seshna demo"):
        self.tenant, self.subject = tenant, subject
        self._clock = clock or (lambda: int(time.time()))
        self.repo = InMemoryRepository()
        self.repo.put_tenant(TenantState(tenant))
        # Seeded as enrolled only so the one bootstrap session that begins enrolment can be minted (an owner needs MFA);
        # confirming re-derives the flag from the real factor and ends that session. Nothing is served before that.
        self.repo.put_person(Person(subject, "Demo owner", mfa_enrolled=True))
        self.repo.put_membership(Membership(subject, tenant))
        self.idn = IdentityService(
            repo=self.repo, roles=_Roles(tenant, subject), audit=AuditLog(), clock=self._clock,
            customer=RealmConfig(Realm.CUSTOMER, "https://id.demo.localhost", "demo-app",
                                 TestOnlyHmacSha256Signer(secrets.token_bytes(32), "demo-customer")),
            staff=RealmConfig(Realm.STAFF, "https://staff-id.demo.localhost", "demo-staff",
                              TestOnlyHmacSha256Signer(secrets.token_bytes(32), "demo-staff")))
        self.factors, self.box, self.notices = _Factors(), _test_box(), []
        self.mfa = MfaService(idn=self.idn, factors=self.factors, box=self.box, passwords=_NoPassword(),
                              sources=_LoopbackSource(), notices=self.notices.append,
                              config=MfaConfig(issuer_label=issuer_label))
        self.idn.step_up_redeemer = self.mfa.redeem_step_up
        self._boot = self._factor = self._pair = None
        self._lock = threading.Lock()
        self.ready = False

    # ----- enrolment (terminal only) -----------------------------------------------------------------------------
    def begin_enrolment(self):
        """EnrolmentStart(factor_id, secret, uri): print the secret and URI to the host's own terminal, nowhere else."""
        pair = self.idn.issue_customer_token(self.subject, self.tenant, mfa_satisfied=True, auth_time=self._clock())
        self._boot = self.idn.verify_customer_token(pair.access_token, self.tenant)
        start = self.mfa.begin_totp_enrolment(self._boot)
        self._factor = start.factor_id
        return start

    def confirm_enrolment(self, code: str) -> None:
        """Raises IdentityError on a wrong code (the real attempt counter applies). The recovery codes are discarded:
        the demo has none, and a lost authenticator means a restart."""
        if self._boot is None:
            raise IdentityError("IDN-062")
        # fresh bootstrap claims for each try: the ones from begin_enrolment expire (access TTL) while the owner types;
        # the real service still checks the factor's own pending window and the code
        pair = self.idn.issue_customer_token(self.subject, self.tenant, mfa_satisfied=True, auth_time=self._clock())
        self._boot = self.idn.verify_customer_token(pair.access_token, self.tenant)
        self.mfa.confirm_totp_enrolment(Realm.CUSTOMER, self.subject, self._factor, code, claims=self._boot)
        self._boot = None
        self._pair = self.idn.issue_customer_token(self.subject, self.tenant, mfa_satisfied=True,
                                                   auth_time=self._clock())
        self.ready = True

    # ----- the owner's session -----------------------------------------------------------------------------------
    def session(self):
        """The live, verified claims of the owner's session (refreshed when the access token expired)."""
        if not self.ready:
            raise IdentityError("IDN-013")
        with self._lock:
            try:
                return self.idn.verify_customer_token(self._pair.access_token, self.tenant)
            except IdentityError:
                self._pair = self.idn.refresh(self._pair.refresh_token, self.tenant)
                return self.idn.verify_customer_token(self._pair.access_token, self.tenant)

    def owner(self, claims) -> bool:
        """Live session, current version, and the owner role from the resolver (never from the request)."""
        return is_owner(self.idn.caller_roles(claims, self.tenant))

    # ----- step-up: one ticket, checked without spending, then spent once ---------------------------------------
    def grant(self, claims, code, target: str, digest: str) -> str:
        return self.mfa.step_up_for(claims, code, ACTION, target, digest)

    def available(self, claims, ticket, target: str, digest: str) -> bool:
        try:
            if not self.owner(claims):
                return False
            if not isinstance(ticket, str) or not ticket:
                return False
            g = self.factors.peek_step_up(stepup.ticket_hash(ticket))
            want = (Realm.CUSTOMER.value, claims.subject, claims.tenant, claims.session_id, ACTION, target, digest)
            return (isinstance(g, stepup.StepUpGrant) and type(g.expires_at) is int and self._clock() < g.expires_at
                    and (g.realm, g.subject_id, g.tenant_id, g.session_id, g.action, g.target, g.digest) == want)
        except Exception:
            return False

    def redeem(self, claims, ticket, target: str, digest: str) -> None:
        self.mfa.redeem_step_up(claims, ticket, ACTION, target, digest)

    def discard(self, ticket) -> None:
        """Burn a ticket the request did not spend (a refused decision), so it cannot outlive its request."""
        if isinstance(ticket, str) and ticket:
            self.factors.take_step_up(stepup.ticket_hash(ticket))
