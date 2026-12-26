"""Flag changes. Humans only: the caller must present verified staff-realm claims
for an active, MFA-satisfied staff member.

Restricted flags (agent authority, money, compliance) gate code paths that act on
money, tax, compliance or agent authority, so enabling one is a two-person change:
a proposer and a different approver, each holding the configured staff role and
each spending their own single-use step-up ticket (SEC-026, ADR-0047 F2), bound to
their session, the act, its target and what they were shown (`stepup.py`); a fresh
sign-in alone pays for nothing. The approval is bound to the exact change (flag, new
value, scope, expiry), is single use, and expires. The same two-person flow lifts every
safety stop: the platform-wide kill switch, a tenant kill, and a kill on a restricted flag
(GOV-089, ADR-0076 item 12; agent authority and compliance by both founders' decision of
2026-12-24). With one person there is no other way: the stop stays on. Switching OFF,
engaging any kill and releasing a kill on a standard flag (step-up ticket, one person) need
no second human. Every change is a sealed, append-only audit record; every refusal is noted
as a denial.

Human only (Q-450, Q-431): claims carry a verified kind (PLT-034) and every caller
must be of kind human (`require_human`), so a service token is refused for its
kind. "Never an agent" also rests on (1) realm separation (an agent has no
staff-realm session), (2) the staff role, which is provisioned only to named
humans, (3) a refusal of agent-looking subject ids, and (4) two distinct people
having to agree. "Distinct" is asked of identity at approval time (PLT-047): an
approver whose staff link group meets the proposer's, or who shares a verified
channel with it, is refused (FLG-012) and cannot burn the proposal; a lookup error
refuses too. `approve` also refuses unless the store asked that question about
the very proposal it returned and got exactly False."""

import contextlib
import dataclasses
import random
import re
import secrets
import time
import unicodedata

from identity import IdentityError, Realm
from identity.tokens import AccessClaims, check_live

from .errors import FlagError
from .model import MAX_BP, MAX_ENTRIES, Proposal, valid_id, valid_key
from .stepup import approve_binding, propose_binding, release_binding, ticket_ref

PROPOSAL_TTL = 900
ENGAGE_TRIES = 5  # a stop that meets another write is tried again
ENGAGE_PAUSE = 0.01  # seconds: the longest wait before the second try, twice as long before each later one
_AGENT_TOKEN = re.compile(r"agent|svc|service|bot|system|automat|robot")


def _looks_like_agent(subject) -> bool:
    s = unicodedata.normalize("NFKC", str(subject)).casefold()
    return _AGENT_TOKEN.search(s) is not None
_BAD_CATEGORIES = {"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"}
# two-person kill releases: proposal kind -> kill level
_KILL_RELEASE_KINDS = {"release_kill_flag": "flag", "release_kill_tenant": "tenant"}


def _clean_reason(reason) -> str:
    if (not isinstance(reason, str) or not 3 <= len(reason) <= 200
            or any(unicodedata.category(c) in _BAD_CATEGORIES for c in reason)):
        raise FlagError("FLG-003")
    return reason


class FlagAdmin:
    def __init__(self, idn, registry, store, *, restricted_role=None, staff_roles=None,
                 staff_id_pattern=None, step_up=None):
        """`staff_roles.has_role(staff_id, role) -> bool` is a port to the staff
        role store. With no role name or no port configured, restricted changes
        are refused (default deny). `step_up` is `MfaService.redeem_step_up` (claims,
        ticket, action, target, digest); without it every act that needs a ticket is
        refused (FLG-011). One clock: the identity service's."""
        self.idn, self.registry, self.store = idn, registry, store
        self.restricted_role, self.staff_roles = restricted_role, staff_roles
        self._step_up = step_up
        # optional allow-pattern for staff ids, from the identity port (compiled regex)
        self.staff_id_pattern = staff_id_pattern
        for name in ("put_proposal", "take_proposal", "discard_proposal", "check_room"):
            if not callable(getattr(store, name, None)):
                raise FlagError("FLG-050")  # fail closed: a proposal could stay live
        store.pin_categories({d.key: d.category for d in registry})

    def _now(self) -> int:
        now = self.idn.now()
        if type(now) is not int or now <= 0:
            raise FlagError("FLG-030")
        return now

    # --- caller checks -------------------------------------------------
    def _staff(self, claims, action, note=True) -> AccessClaims:
        try:
            if not isinstance(claims, AccessClaims):
                raise FlagError("FLG-010")  # agents, services and raw ids are not claims
            check_live(claims, self._now())
            self.idn.require_human(claims)  # a service token is refused for its kind (PLT-034)
            if (claims.realm is not Realm.STAFF or claims.tenant is not None
                    or not claims.mfa_satisfied or _looks_like_agent(claims.subject)
                    or (self.staff_id_pattern is not None
                        and self.staff_id_pattern.fullmatch(str(claims.subject)) is None)):
                raise FlagError("FLG-010")
            staff = self.idn.repo.get_staff(claims.subject)
            if staff is None or not staff.active or staff.session_version != claims.session_version:
                raise FlagError("FLG-010")
            return claims
        except (IdentityError, FlagError) as e:
            err = e if isinstance(e, FlagError) else FlagError("FLG-010", e.code)
            if note:
                self._deny(claims, action, err.code)
            raise err from None

    def _redeem(self, claims, ticket, binding, *args, **kw) -> str:
        """Spend a single-use ticket bound to exactly `binding(*args, **kw)` and return its
        log reference. No redeemer, a refusal, an error, or any return but None is FLG-011:
        the caller never learns which part was wrong, the denial log keeps identity's code."""
        why = "stepup"
        try:
            if (self._step_up is not None
                    and self._step_up(claims, ticket, *binding(*args, **kw)) is None
                    and ticket_ref(ticket) is not None):
                return ticket_ref(ticket)
        except IdentityError as e:
            why = e.code
        except Exception:
            pass
        raise FlagError("FLG-011", why)

    @contextlib.contextmanager
    def _noted(self, claims, action, ticket, paid, target):
        """The payment and the write run in here: whatever stops them goes out unchanged and is
        noted once, with the `target` (`_named`), the ticket's log reference and whether it paid
        (`paid` is filled by the payment). The ticket is spent after every other check; a write that
        then fails (race, outage) leaves it spent, never without a trace."""
        try:
            yield
        except BaseException as e:
            code, why = (e.code, e.reason or None) if isinstance(e, FlagError) else ("FLG-050", type(e).__name__)
            self._deny(claims, action, code, reason=why, step_up=ticket_ref(ticket), step_up_paid=bool(paid),
                       **target)
            raise

    @staticmethod
    def _named(level=None, key=None, tenant_id=None, proposal_id=None) -> dict:
        """How a denial says what it was about. A value that is not shaped like one is left out,
        so nothing typed into the wrong field reaches the log."""
        out = {"level": level if level in ("platform", "tenant", "flag") else None,
               "flag_key": key if valid_key(key) else None,
               "tenant_id": tenant_id if valid_id(tenant_id) else None}
        return {**out, "proposal_id": proposal_id} if valid_id(proposal_id) else out

    def _holds_role(self, staff_id) -> bool:
        try:
            return (self.restricted_role is not None and self.staff_roles is not None
                    and self.staff_roles.has_role(staff_id, self.restricted_role) is True)
        except Exception:
            return False

    def _require_role(self, claims, action, note=None) -> None:
        """`note`: what the denial is about (`_named`), or None inside `_noted`, which notes it."""
        if not self._holds_role(claims.subject):
            if note is not None:
                self._deny(claims, action, "FLG-013", **note)
            raise FlagError("FLG-013")

    def _ask_again(self, claims, action, role=True, proposal=None) -> None:
        """Identity may answer a payment late, so before anything is written the people are asked
        for again: the caller's session, token and (`role`) staff role, and for a `proposal`
        everything `_same_human` asks. That question may be answered late too, so what is read here
        about both people is read once more after it. Runs inside `_noted`, which notes the refusal."""
        def caller():
            self._staff(claims, action, note=False)
            if role:
                self._require_role(claims, action)
        caller()
        if proposal is None:
            return
        try:
            same = self._same_human(claims, proposal)
            if same is False:
                self._proposer_counts(proposal)
        except FlagError:
            raise
        except Exception:
            same = None
        if same is not False:
            raise FlagError("FLG-012", "same_person" if same is True else "link_lookup")
        caller()

    def _proposer_counts(self, proposal) -> None:
        """The proposer must still count: active, no sessions ended since, and the role."""
        proposer = self.idn.repo.get_staff(proposal.proposer)
        if proposer is None:
            # a proposer is always a staff account: no row is a failed lookup (review item 2)
            raise IdentityError("IDN-071", "link_lookup_failed")
        if proposer.active is not True:  # disabled since: the first of the two people is gone
            raise FlagError("FLG-015", "proposer_inactive")
        if proposer.session_version != proposal.session:
            raise FlagError("FLG-015", "proposer_sessions")
        if not self._holds_role(proposal.proposer):
            raise FlagError("FLG-015", "proposer_role")

    def _same_human(self, claims, proposal) -> bool:
        """PLT-047: asked at approval time. False only when identity says the approver
        is a different human from the proposer and from the user a user rule targets
        (no link either way or through a chain, no shared verified channel, not a
        linked customer person); a lookup error raises, so the caller refuses. The
        proposer must still count too."""
        self._proposer_counts(proposal)
        parties = (proposal.proposer,) + ((proposal.user_id,) if proposal.user_id else ())
        return self.idn.same_human_as_any(claims.subject, parties)

    def _deny(self, claims, action, code, **target):
        """`target` (level, flag_key, tenant_id) says what was refused."""
        try:
            at = self._now()
        except Exception:
            at = None  # a broken clock must not hide the refusal
        try:
            subject = getattr(claims, "subject", None)
            self.store.note_denial({"at": at, "action": action, "code": code,
                                    "subject": subject if valid_id(subject) else None, **target})
        except Exception:
            pass

    def _restricted(self, d) -> bool:
        """Restricted by the definition or by the sealed pinned category."""
        from .model import RESTRICTED_CATEGORIES
        return d.restricted or self.store.pinned_category(d.key) in RESTRICTED_CATEGORIES

    def _two_person_release(self, level, key) -> bool:
        """The safety stops: a kill on the platform, a tenant or a restricted flag
        (`model.RESTRICTED_CATEGORIES`). Lifting one needs two people."""
        return level in ("platform", "tenant") or (level == "flag" and self._restricted(self.registry.get(key)))

    def _def(self, key):
        d = self.registry.get(key)
        if d is None:
            raise FlagError("FLG-002")
        return d

    # --- planning a change --------------------------------------------
    def _plan(self, kind, key, tenant_id, user_id, value):
        """(action, old, new, flag_state, kill, enabling) against current state; or
        None for a no-op. Pure: nothing is written."""
        if kind == "release_platform_kill":
            k = self.store.kill_state()
            if not k.platform:
                return None
            return ("kill.release.platform", True, False, None, dataclasses.replace(k, platform=False), True)
        if kind in _KILL_RELEASE_KINDS:
            level = _KILL_RELEASE_KINDS[kind]
            new, old = self._kill_change(self.store.kill_state(), level, key, tenant_id, False)
            if not old:
                return None
            return (f"kill.release.{level}", True, False, None, new, True)
        s = self.store.get_flag(key)
        if kind == "global":
            if value is s.global_value:
                return None
            return ("set_global", s.global_value, value, dataclasses.replace(s, global_value=value),
                    None, value is True)
        if kind == "percent":
            if value == s.percent_bp:
                return None
            return ("set_percent", s.percent_bp, value, dataclasses.replace(s, percent_bp=value),
                    None, value > s.percent_bp)
        member = tenant_id if kind == "tenant" else (tenant_id, user_id)
        cur = s.tenants if kind == "tenant" else s.users
        if (member in cur) is value:
            return None
        new = frozenset(cur | {member} if value else cur - {member})
        if len(new) > MAX_ENTRIES:
            raise FlagError("FLG-003")
        field = "tenants" if kind == "tenant" else "users"
        return (f"set_{kind}", member in cur, value, dataclasses.replace(s, **{field: new}),
                None, value is True)

    def _validate(self, kind, key, tenant_id, user_id, value):
        if kind == "release_platform_kill":
            if key is not None or tenant_id is not None or user_id is not None or value is not True:
                raise FlagError("FLG-003")
            return None
        if kind in _KILL_RELEASE_KINDS:
            level = _KILL_RELEASE_KINDS[kind]
            if user_id is not None or value is not True:
                raise FlagError("FLG-003")
            self._kill_args(level, key, tenant_id)
            if not self._two_person_release(level, key):
                raise FlagError("FLG-003")  # a kill on a standard flag: use release_kill
            return None
        d = self._def(key)
        # an id the kind does not use is refused: the record and the tickets would name a
        # tenant or user while the change applies to everyone
        if kind == "global":
            ok = tenant_id is None and user_id is None and (value is None or type(value) is bool)
        elif kind == "percent":
            ok = tenant_id is None and user_id is None and type(value) is int and 0 <= value <= MAX_BP
        elif kind == "tenant":
            ok = user_id is None and type(value) is bool and valid_id(tenant_id)
        elif kind == "user":
            ok = type(value) is bool and valid_id(tenant_id) and valid_id(user_id)
        else:
            ok = False
        if not ok:
            raise FlagError("FLG-003")
        return d

    def _commit(self, version, plan, staff_id, reason, key, tenant, user, approved_by=None, step_ups=()):
        action, old, new, flag_state, kill, _ = plan
        entry = dict(at=self._now(), staff_id=staff_id, approved_by=approved_by, action=action,
                     flag_key=key, tenant_id=tenant, user_id=user, old=old, new=new, reason=reason,
                     step_ups=step_ups)
        return self.store.commit(version, flag_key=key, flag_state=flag_state, kill=kill, entry=entry)

    # --- direct changes (never needing a second person) ----------------
    def _direct(self, claims, kind, key, tenant_id, user_id, value, reason, action):
        d = self._validate(kind, key, tenant_id, user_id, value)
        staff = self._staff(claims, action)
        reason = _clean_reason(reason)
        version = self.store.version()
        plan = self._plan(kind, key, tenant_id, user_id, value)
        if plan is None:
            return None
        if plan[5] and self._restricted(d):
            self._deny(claims, action, "FLG-014", **self._named(None, key, tenant_id))
            raise FlagError("FLG-014")  # enabling a restricted flag: propose and approve
        return self._commit(version, plan, staff.subject, reason, key, tenant_id, user_id)

    def set_global(self, claims, key, value, reason):
        """value True, False, or None to clear back to the definition default."""
        return self._direct(claims, "global", key, None, None, value, reason, "set_global")

    def set_tenant(self, claims, key, tenant_id, on, reason):
        return self._direct(claims, "tenant", key, tenant_id, None, on, reason, "set_tenant")

    def set_user(self, claims, key, tenant_id, user_id, on, reason):
        return self._direct(claims, "user", key, tenant_id, user_id, on, reason, "set_user")

    def set_percent(self, claims, key, basis_points, reason):
        return self._direct(claims, "percent", key, None, None, basis_points, reason, "set_percent")

    # --- two-person changes -------------------------------------------
    def propose(self, claims, kind, reason, *, key=None, tenant_id=None, user_id=None, value=True,
                step_up_ticket=None):
        """Step 1 (proposer: staff role, own step-up ticket minted for `propose_binding`
        of the same arguments and the kill epoch shown). Returns a Proposal; it is shown
        to a different staff human to approve."""
        action = "propose"
        d = self._validate(kind, key, tenant_id, user_id, value)
        staff = self._staff(claims, action)
        reason = _clean_reason(reason)
        plan = self._plan(kind, key, tenant_id, user_id, value)
        two_person_release = kind == "release_platform_kill" or kind in _KILL_RELEASE_KINDS
        if plan is None or not (two_person_release or (plan[5] and self._restricted(d))):
            raise FlagError("FLG-003")  # nothing to approve: use the direct call
        about = self._named(None, key, tenant_id)
        self._require_role(staff, action, about)
        # read once, before the spend: the proposal is bound to the state the ticket names, so
        # a kill engaged in between voids it
        bound = self._state_of(kind, key)
        paid = []
        with self._noted(staff, action, step_up_ticket, paid, about):
            self.store.check_room(kind, staff.subject, self._now())  # a full quota costs no ticket
            paid.append(self._redeem(staff, step_up_ticket, propose_binding, kind, reason, bound[1],
                                     key=key, tenant_id=tenant_id, user_id=user_id, value=value))
            self._ask_again(staff, action)
            if bound != self._state_of(kind, key):
                raise FlagError("FLG-040")  # it could never be approved, yet would cost the approver a code
            now = self._now()
            p = Proposal(secrets.token_urlsafe(16), kind, key, tenant_id, user_id, value, reason,
                         staff.subject, now + PROPOSAL_TTL, bound, paid[0], staff.session_version)
            self.store.put_proposal(p, now)
            if two_person_release:  # a sealed trace even if it later expires or is voided
                try:
                    self._event("kill.release.proposed", staff.subject, reason, key, tenant_id,
                                step_ups=(paid[0],))
                except Exception as exc:
                    # unrecorded: withdraw it without needing the store (it may be the
                    # reason the record failed), and keep the cause in the denial log
                    self.store.discard_proposal(p.proposal_id)
                    raise FlagError("FLG-050", type(exc).__name__) from None
                except BaseException:
                    # an interrupt or shutdown in the record write: the proposal id is never returned, so
                    # withdraw it rather than let it hold a release slot, then let the interrupt through
                    self.store.discard_proposal(p.proposal_id)
                    raise
        return p

    def _event(self, action, staff_id, reason, key, tenant, once_key=None, step_ups=()):
        """Sealed record of something that changed no state (store.record_event)."""
        return self.store.record_event(dict(at=self._now(), staff_id=staff_id, action=action,
                                            flag_key=key, tenant_id=tenant, user_id=None,
                                            old=True, new=True, reason=reason,
                                            step_ups=step_ups), once_key)

    def _state_of(self, kind, key):
        """What a proposal is bound to: the flag's rules and the kill epoch (every
        kill engage or release bumps it), so it cannot outlive the incident."""
        epoch = self.store.kill_state().epoch
        if kind == "release_platform_kill" or kind in _KILL_RELEASE_KINDS:
            return (None, epoch)
        return (self.store.get_flag(key), epoch)

    def approve(self, claims, proposal_id, step_up_ticket=None):
        """Step 2 (a different staff human, role, own step-up ticket minted for
        `approve_binding` of the proposal shown). Applies exactly the proposed change if
        it is still valid and unchanged in kind. A refused ticket leaves the proposal live. No
        lock is held while identity answers, so people, expiry and state are checked after the
        payment: what changed in between applies nothing, and the ticket stays spent."""
        action = "approve"
        staff = self._staff(claims, action)
        about = self._named(proposal_id=proposal_id)
        self._require_role(staff, action, about)
        asked = []  # (proposal, answer) for every same-person question the store asked
        paid = []  # (proposal, ticket reference) for every payment the store asked for

        def same_human(prop):
            about.update(self._named(None, prop.flag_key, prop.tenant_id))
            answer = self._same_human(staff, prop)
            asked.append((prop, answer))
            return answer

        def pay(prop):
            # a stored row that could never apply costs no ticket
            self._validate(prop.kind, prop.flag_key, prop.tenant_id, prop.user_id, prop.value)
            if prop.bound != self._state_of(prop.kind, prop.flag_key):
                raise FlagError("FLG-015", "void")  # a stop or a rule changed since it was proposed
            paid.append((prop, self._redeem(staff, step_up_ticket, approve_binding, prop)))
        with self._noted(staff, action, step_up_ticket, paid, about):
            # single use; an account of the proposer's own person is refused first (PLT-047)
            p = self.store.take_proposal(proposal_id, self._now(), not_by=staff.subject,
                                         same_human=same_human, pay=pay)
            if p is None:
                raise FlagError("FLG-015")
            # the store must have asked about exactly this proposal and every answer must be
            # exactly False; a store that skipped or ignored the check refuses here (partner
            # review, Medium 2). The proposal is then taken but not applied.
            answers = [answer for q, answer in asked if q == p]
            if not answers or any(answer is not False for answer in answers):
                raise FlagError("FLG-012", "not_asked")
            refs = [ref for q, ref in paid if q == p]
            if not refs:  # same rule for the ticket: spent for exactly this proposal, or nothing applies
                raise FlagError("FLG-011", "not_paid")
            self._validate(p.kind, p.flag_key, p.tenant_id, p.user_id, p.value)
            self._ask_again(staff, action, proposal=p)  # before the clock: this may take time too
            version = self.store.version()  # before the bound check: a change in between fails the commit
            if p.expires_at <= self._now() or p.bound != self._state_of(p.kind, p.flag_key):
                raise FlagError("FLG-015")  # it expired or the world changed since it was proposed
            plan = self._plan(p.kind, p.flag_key, p.tenant_id, p.user_id, p.value)
            if plan is None:
                self._deny(staff, action, "FLG-015", reason="nothing_to_change", step_up=refs[0], step_up_paid=True,
                           **about)
                return None
            return self._commit(version, plan, p.proposer, p.reason, p.flag_key, p.tenant_id,
                                p.user_id, approved_by=staff.subject, step_ups=(p.step_up, refs[0]))

    def withdraw_release(self, claims, proposal_id):
        """The person who asked to lift a stop takes the request back. The stop stays on, so this
        needs neither ticket nor role. The request goes first and the sealed record second: a
        record that cannot be written is an error, but never leaves a request to confirm. FLG-015
        also when the approval has already taken the request: the stop may be lifted a moment later,
        and setting it again is what stops it."""
        staff = self._staff(claims, "withdraw")
        with self._noted(staff, "withdraw", None, (), self._named(proposal_id=proposal_id)):
            p = self.store.discard_proposal(proposal_id, by=staff.subject) if isinstance(proposal_id, str) else None
            if p is None:
                raise FlagError("FLG-015")
            return self._event("kill.release.withdrawn", staff.subject, p.reason, p.flag_key, p.tenant_id,
                               step_ups=(p.step_up,))

    # --- kill switch ---------------------------------------------------
    def engage_kill(self, claims, level, reason, *, key=None, tenant_id=None):
        """Stopping is the safe direction: one staff human with MFA, no step-up. Setting a stop that
        is already on is recorded and moves the kill epoch, which ends every open request to lift
        one. A stop that meets another write waits a moment and reads again, so a lift in the same
        moment never wins. Every stop that is refused is noted, also one with bad input."""
        staff = self._staff(claims, "kill.engage")
        try:
            self._kill_args(level, key, tenant_id)
            reason = _clean_reason(reason)
            for tried in range(1, ENGAGE_TRIES + 1):
                try:
                    version, k = self.store.version(), self.store.kill_state()
                    new, old = self._kill_change(k, level, key, tenant_id, True)
                    plan = (f"kill.engage.{level}", old, True, None, new, False)
                    return self._commit(version, plan, staff.subject, reason, key, tenant_id, None)
                except FlagError as e:
                    if e.code != "FLG-040" or tried == ENGAGE_TRIES:
                        raise
                # a random wait, so that presses that met do not meet again: 0.15 s in all at most
                time.sleep(random.uniform(0, ENGAGE_PAUSE * 2 ** (tried - 1)))
        except Exception as e:
            self._deny(staff, "kill.engage", e.code if isinstance(e, FlagError) else "FLG-050",
                       **self._named(level, key, tenant_id))
            raise

    def release_kill(self, claims, level, reason, *, key=None, tenant_id=None, step_up_ticket=None):
        """Release of a kill on a standard flag: staff human, step-up ticket minted
        for `release_binding`. The platform-wide switch, a
        tenant kill and a kill on a restricted flag are released only through
        propose/approve (kinds release_platform_kill, release_kill_tenant,
        release_kill_flag); a single operator is refused here and the refusal is
        noted, whatever their role and even if nothing is engaged (sealed in the
        audit chain when the target kill is engaged)."""
        self._kill_args(level, key, tenant_id)
        target = {"level": level, "flag_key": key, "tenant_id": tenant_id}
        if level == "platform":
            self._deny(claims, "kill.release", "FLG-014", **target)
            raise FlagError("FLG-014")
        staff = self._staff(claims, "kill.release")
        if self._two_person_release(level, key):
            self._deny(staff, "kill.release", "FLG-014", **target)
            _, engaged = self._kill_change(self.store.kill_state(), level, key, tenant_id, False)
            if engaged:  # sealed, never evicted; moves no version, so it voids no approval
                # one sealed record per staff id, target and kill epoch; the rest go
                # to the denial log only (a loop cannot grow the chain)
                epoch = self.store.kill_state().epoch
                self._event("kill.release.refused", staff.subject, "single operator (FLG-014)",
                            key, tenant_id, once_key=(staff.subject, level, key, tenant_id, epoch))
            raise FlagError("FLG-014")
        reason = _clean_reason(reason)
        k = self.store.kill_state()
        new, old = self._kill_change(k, level, key, tenant_id, False)
        if not old:
            return None
        plan, paid = (f"kill.release.{level}", True, False, None, new, True), []
        with self._noted(staff, "kill.release", step_up_ticket, paid, target):
            paid.append(self._redeem(staff, step_up_ticket, release_binding, key, reason, k.epoch))
            self._ask_again(staff, "kill.release", role=False)
            if self._two_person_release(level, key):  # the flag became restricted while identity answered
                raise FlagError("FLG-014")
            # read after the payment: a change to some flag's rules does not cost the person a new
            # code, a stop set or lifted since does (the ticket names the state before it)
            version = self.store.version()
            if self.store.kill_state() != k:
                raise FlagError("FLG-040")
            return self._commit(version, plan, staff.subject, reason, key, tenant_id, None, step_ups=tuple(paid))

    def _kill_args(self, level, key, tenant_id):
        ok = ((level == "platform" and key is None and tenant_id is None)
              or (level == "flag" and valid_key(key) and tenant_id is None and self.registry.get(key))
              or (level == "tenant" and key is None and valid_id(tenant_id)))
        if not ok:
            raise FlagError("FLG-003")

    @staticmethod
    def _kill_change(k, level, key, tenant_id, engage):
        if level == "platform":
            return dataclasses.replace(k, platform=engage), k.platform
        field = "flags" if level == "flag" else "tenants"
        member = key if level == "flag" else tenant_id
        cur = getattr(k, field)
        return (dataclasses.replace(k, **{field: frozenset(cur | {member} if engage else cur - {member})}),
                member in cur)
