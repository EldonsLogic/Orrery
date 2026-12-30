"""MFA for owners, staff and support access (SEC-005, ADR-0007 items 6 and 12).

Sign-in is password then factor; a successful second factor mints a token with
mfa=true and auth_time=now through the existing IdentityService. Rules:

- Sign-in: every failure is the same IDN-060 (wrong password, missing code,
  wrong TOTP, wrong recovery code), and the factor work (TOTP over every slot,
  PBKDF2 over a fixed number of recovery slots) runs whether or not the
  password was right, so neither the answer nor its timing confirms a password.
  Membership state and token-issue policy (IDN-009/010/011/012/013) are
  revealed only after password and factor both match, and checked before the
  factor is consumed or any counter is cleared.
- Throttling (SEC-026, ADR-0047 N1, N3, N4, F5): a gateway-supplied source
  is required (none means refuse, no shared counter) and so is the
  SourceThrottle. Password guesses count per (subject, source), locking only
  that pair for a fixed time. A per-account ceiling across sources slows
  unproven sources with back-off (never a long lock); a source with a recent
  successful sign-in skips it, so a stranger spraying from many sources cannot
  keep the owner out on a proven source. An attempt the back-off would refuse
  is still evaluated when it carries a second-factor code (the code lane,
  Q-837), so a paced spray cannot hold off an owner on a new device or address.
  In the code lane every failure answers IDN-061, the back-off's own answer,
  and a verified password or a verified code counts on the lane's own
  escalating key, never on the account key: guesses there can close only the
  lane (back to the plain back-off), not lock the account, and a closed lane
  looks the same as an open one. The (subject, source) key and the SourceThrottle still count every
  attempt. The account key (which locks the subject everywhere)
  counts only attempts whose password verified, and its lockouts double up to
  max_lockout; it also locks after 2 x max_attempts paced guesses since its
  last lock. Code guesses on a live session (step-up, confirm) count on their
  own escalating key, which sign-in never reads; their success clears only
  that key, never the account or lane key. A wrong password makes the
  same store write on a padding key, and a locked account answers IDN-060
  whether or not the password was right (N3: the lock is checked after the
  password, so the work is equal either way).
- First customer factor (H1): needs proof of the password now, either a
  session whose auth_time is within STEP_UP_MAX_AGE (refresh keeps the old
  auth_time, so a refreshed or stale session fails) or the password re-entered
  in `begin_totp_enrolment`. Any further factor, removal, recovery
  regeneration and every staff factor need a recent MFA step-up. A staff
  first factor needs an admin-issued, single-use, expiring bootstrap ticket.
- Any change of a subject's active factors ends every session of that person
  (all tenants) or staff member, and `mfa_enrolled` is re-derived from the
  active factors. The last factor is removed only by an atomic store write
  that refuses when policy in any of the person's tenants demands MFA.
- Every store, sealing or provider failure denies (IDN-064) and is not counted
  as a guess, except recording a proven source after a granted sign-in: that
  failure is audited platform-only and only costs back-off later. Secrets are injected opaque values: a SecretBox (AEAD bound to
  realm, subject and factor) seals TOTP keys; a PasswordVerifier,
  BootstrapAuthority and SourceThrottle come from the identity provider and
  gateway. Nothing secret is audited or put in an error.
- SEC-026 slice 2 (ADR-0047 N5, F2, F4): a factor change is marked in the
  factor store and ends every session before its write, then sets the flag and
  ends sessions again and unmarks; a mark left by a failure is repaired (flag
  re-derived, sessions ended) before any sign-in issues a token or any session
  call proceeds, and a repair that fails denies (IDN-064). `step_up_for` mints a
  single-use grant bound to session, action, target and payload digest;
  `redeem_step_up` spends it (IDN-065 for every failure). A required `notices`
  outbox gets {event, realm, subject} on factor add, removal, recovery
  regeneration and each new lock of the account, lane or step-up key; never
  for a (subject, source) or padding key, which a stranger can trip."""

import secrets
from dataclasses import dataclass, field, replace
from typing import Callable, Optional

from ..audit import DENY
from ..errors import IdentityError
from ..models import PrincipalKind, Realm, TokenPair
from ..policy import mfa_required, resolve_roles
from ..service import STEP_UP_MAX_AGE, IdentityService
from ..tokens import AccessClaims, check_live, own_tenant
from . import recovery, stepup, totp
from .ports import BootstrapAuthority, PasswordVerifier, SecretBox, SourceThrottle
from .store import FactorRepository, FactorStatus, RecoveryRecord, TotpFactor

MAX_ID = 256
MAX_SECRET_INPUT = 256

# Padding material for equal work; random per process, never a secret of anyone.
_PAD_KEY = secrets.token_bytes(totp.SECRET_BYTES)
_PAD_SALT = secrets.token_bytes(16)
_PAD_DIGEST = bytes(32)


@dataclass(frozen=True)
class MfaConfig:
    max_attempts: int = 5
    attempt_window: int = 900
    lockout: int = 900
    pending_ttl: int = 600
    max_factors: int = 3
    recovery_codes: int = 10
    kdf_iterations: int = 60_000
    bootstrap_ttl: int = 3600
    max_lockout: int = 86_400  # account-key lockouts double up to this
    attempt_retention: int = 172_800  # idle attempt rows older than this expire
    backoff_free: int = 50  # password guesses per account before back-off
    backoff_base: int = 1
    backoff_cap: int = 60
    proven_source_ttl: int = 30 * 86_400
    change_lease: int = 60  # a factor-change mark younger than this may still finish
    step_up_grant_ttl: int = 120  # an action-bound step-up grant lives this long
    issuer_label: str = "Platform"


@dataclass(frozen=True)
class EnrolmentStart:
    factor_id: str
    secret: str = field(repr=False)  # base32, shown once
    uri: str = field(repr=False)


def _ok_text(v) -> bool:
    """A bounded id exactly as the gateway or store gives it. A blank, padded or
    control-character value is refused: it would start a new throttle key for
    the same subject or source (keys are byte-exact; canonical ids only)."""
    return (isinstance(v, str) and 0 < len(v) <= MAX_ID and v == v.strip()
            and v.isprintable())


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _context(f: TotpFactor) -> str:
    return f"{f.realm}:{f.subject_id}:{f.factor_id}"


class MfaService:
    def __init__(self, *, idn: IdentityService, factors: FactorRepository, box: SecretBox,
                 passwords: PasswordVerifier, sources: SourceThrottle,
                 notices: Optional[Callable[[dict], None]] = None,
                 bootstrap: Optional[BootstrapAuthority] = None,
                 rng: Callable[[int], bytes] = secrets.token_bytes,
                 config: MfaConfig = MfaConfig()):
        c = config
        if (min(c.max_attempts, c.attempt_window, c.lockout, c.pending_ttl, c.max_factors,
                c.recovery_codes, c.kdf_iterations, c.bootstrap_ttl, c.max_lockout,
                c.backoff_free, c.backoff_base, c.backoff_cap, c.proven_source_ttl,
                c.change_lease, c.step_up_grant_ttl) <= 0
                or c.step_up_grant_ttl > STEP_UP_MAX_AGE or not callable(notices)
                or c.max_lockout < c.lockout or c.backoff_cap < c.backoff_base
                or c.attempt_retention < c.max_lockout + c.attempt_window
                or c.attempt_retention < c.backoff_cap + c.attempt_window
                or sources is None):
            raise IdentityError("IDN-051")
        self.idn, self.factors, self.box, self.passwords = idn, factors, box, passwords
        self.bootstrap, self.sources, self.rng, self.cfg = bootstrap, sources, rng, c
        self.notices = notices

    # -- helpers ----------------------------------------------------------
    @staticmethod
    def _io(fn, *args):
        """Store, box and provider failures deny (fail closed)."""
        try:
            return fn(*args)
        except IdentityError:
            raise
        except Exception:
            raise IdentityError("IDN-064") from None

    @staticmethod
    def _account_key(realm: Realm, subject_id: str) -> str:
        return f"{realm.value}:{subject_id}"

    @staticmethod
    def _pair(realm: Realm, subject_id: str, source: str) -> str:
        """(subject, source) with the subject length-prefixed, so a ':' in
        either part cannot make two pairs share a key."""
        return f"{realm.value}:{len(subject_id)}:{subject_id}:{source}"

    @classmethod
    def _source_key(cls, realm: Realm, subject_id: str, source: str) -> str:
        return "pw:" + cls._pair(realm, subject_id, source)

    @staticmethod
    def _pad_key(realm: Realm, subject_id: str) -> str:
        return f"pad:{realm.value}:{subject_id}"

    @staticmethod
    def _backoff_key(realm: Realm, subject_id: str) -> str:
        return f"pwall:{realm.value}:{subject_id}"

    @staticmethod
    def _lane_key(realm: Realm, subject_id: str) -> str:
        return f"lane:{realm.value}:{subject_id}"

    @classmethod
    def _proof_key(cls, realm: Realm, subject_id: str, source: str) -> str:
        return "ok:" + cls._pair(realm, subject_id, source)

    @staticmethod
    def _stepup_key(realm: Realm, subject_id: str) -> str:
        return f"stepup:{realm.value}:{subject_id}"

    @staticmethod
    def _bootstrap_key(staff_id: str) -> str:
        return f"boot:staff:{staff_id}"

    def _random(self, n: int) -> bytes:
        raw = self._io(self.rng, n)
        if not isinstance(raw, (bytes, bytearray)) or len(raw) != n:
            raise IdentityError("IDN-064")
        return bytes(raw)

    def _caller(self, claims) -> tuple:
        """A live, unrevoked session of this realm; returns (realm, subject). A
        half-done factor change is repaired first, which ends this session too."""
        check_live(claims, self.idn.now())
        self._repair(claims.realm, claims.subject)
        if claims.realm is Realm.CUSTOMER:
            m = self._io(self.idn.active_membership, claims.subject, claims.tenant)
            if m.session_version != claims.session_version:
                raise IdentityError("IDN-009")
        else:
            staff = self._io(self.idn.repo.get_staff, claims.subject)
            if staff is None or not staff.active:
                raise IdentityError("IDN-010")
            if staff.session_version != claims.session_version:
                raise IdentityError("IDN-009")
        return claims.realm, claims.subject

    def _mine(self, realm: Realm, subject_id: str) -> tuple:
        return tuple(f for f in self._io(self.factors.factors_for, realm.value, subject_id))

    def _active(self, realm: Realm, subject_id: str) -> tuple:
        return tuple(f for f in self._mine(realm, subject_id) if f.status is FactorStatus.ACTIVE)

    def _after_change(self, realm: Realm, subject_id: str) -> None:
        """The active factor set changed: re-derive mfa_enrolled from it and end
        every session (all tenants of the person, or the staff member's). For staff the
        flag is derived inside the write (PLT-048)."""
        repo = self.idn.repo
        if realm is Realm.CUSTOMER:
            # only the flag, on the current row: a concurrent deactivation is kept (N2)
            if not self._io(repo.set_person_mfa, subject_id,
                            lambda: bool(self._active(realm, subject_id))):
                raise IdentityError("IDN-010")
            self._io(self.idn._end_person_sessions, subject_id)
        else:
            # only these fields, on the current row: a concurrent revocation is kept
            if not self._io(repo.set_staff_mfa, subject_id,
                            lambda: bool(self._active(realm, subject_id))):
                raise IdentityError("IDN-010")

    def _end_sessions(self, realm: Realm, subject_id: str) -> None:
        if realm is Realm.CUSTOMER:
            self._io(self.idn._end_person_sessions, subject_id)
        elif not self._io(self.idn.repo.bump_staff_session, subject_id, None):  # None: their own sessions
            raise IdentityError("IDN-010")

    def _begin_change(self, realm: Realm, subject_id: str) -> str:
        """N5: mark, then end every session, before the factor write; so a failure
        after the write leaves no live session and a mark that is repaired first."""
        token = self._random(16).hex()
        self._io(self.factors.begin_change, realm.value, subject_id, token, self.idn.now())
        self._end_sessions(realm, subject_id)
        return token

    def _finish_change(self, realm: Realm, subject_id: str, token: str) -> None:
        self._after_change(realm, subject_id)
        self._io(self.factors.end_change, realm.value, subject_id, token)

    def _repair(self, realm: Realm, subject_id: str) -> int:
        """Re-derive the flag and end sessions while any change is marked. A mark
        younger than change_lease may belong to a change still running and is
        kept (its own finish removes it); older marks are removed after repair.
        Returns how many marks remain. The caller's session is checked after this
        (fail closed: a revoked but unexpired token can cause the repair writes)."""
        pending = self._marks(realm, subject_id)
        if not pending:
            return 0
        self._after_change(realm, subject_id)
        now = self.idn.now()
        lease = self.cfg.change_lease
        # A mark younger than the lease is kept; so is one less than a lease ahead
        # of this clock (writers' clocks may disagree a little). A mark a full
        # lease or more ahead is not trusted to keep anyone out (#651 L2).
        stale = tuple(token for token, at in pending
                      if not _is_int(at) or abs(now - at) >= lease)
        if stale:  # queued before the marks go: the stopped change may have sent none (L5)
            self._notice("mfa.factor_changed", realm, subject_id)
        for token in stale:
            self._io(self.factors.end_change, realm.value, subject_id, token)
        return len(pending) - len(stale)

    def _marks(self, realm: Realm, subject_id: str) -> tuple:
        """The subject's open change marks; anything but a tuple of (str, _) pairs
        is a store failure (IDN-064), never "no marks"."""
        pending = self._io(self.factors.pending_changes, realm.value, subject_id)
        if not isinstance(pending, tuple) or not all(
                isinstance(p, tuple) and len(p) == 2 and isinstance(p[0], str) for p in pending):
            raise IdentityError("IDN-064")
        return pending

    def _minted_in_time(self, realm: Realm, subject_id: str, active: tuple) -> bool:
        """After the mint: no change mark is open and the active factor set is the
        one the sign-in was checked against. A change that started and finished
        between the first mark read and the mint leaves no mark but a different
        set (#651 M1). Any doubt, including any store error, answers False."""
        try:
            if self._marks(realm, subject_id):
                return False
            now_ids = {f.factor_id for f in self._active(realm, subject_id)}
        except Exception:
            return False
        return now_ids == {f.factor_id for f in active}

    def _notice(self, event: str, realm: Realm, subject_id: str) -> None:
        """F4: ids and an event code only. The outbox must only enqueue (constant
        work); a failure is audited platform-only and never blocks or undoes."""
        try:
            self.notices({"event": event, "realm": realm.value, "subject": subject_id})
        except Exception:
            try:
                self.idn.audit.record(at=self.idn.now(), action="mfa.notice", decision=DENY,
                                      code="IDN-064", realm=realm.value, subject=subject_id,
                                      tenant=None, detail=event)
            except Exception:
                pass

    def _tick(self, key: str, escalate: bool, owner: Optional[tuple] = None) -> bool:
        """`owner` (realm, subject): send a lock notice when this attempt locks the key."""
        c = self.cfg
        a = self._io(self.factors.begin_attempt, key, self.idn.now(), c.attempt_window,
                     c.max_attempts, c.lockout, c.max_lockout if escalate else c.lockout,
                     c.attempt_retention)
        if owner is not None and a.allowed is not True and a.new_lock is True:
            self._notice("mfa.locked", *owner)
        return a.allowed is True

    def _count(self, key: str) -> None:
        """A (subject, source) or bootstrap key: fixed lockout, no escalation, so
        someone behind the owner's address cannot lock them out for long."""
        if not self._tick(key, escalate=False):
            raise IdentityError("IDN-061")

    def _attempt(self, realm: Realm, subject_id: str) -> None:
        """Code guesses on a live session or bootstrap factor (step-up, confirm):
        an escalating key of their own that sign-in never reads, so someone
        holding only a session cannot lock the owner out of sign-in."""
        if not self._tick(self._stepup_key(realm, subject_id), escalate=True,
                          owner=(realm, subject_id)):
            raise IdentityError("IDN-061")

    def _password_gate(self, realm: Realm, subject_id: str, source: str,
                       with_code: bool = False) -> tuple:
        """Before any password is checked: source throttle, then the account
        back-off for unproven sources, then the (subject, source) counter.
        Returns (keys counted, code lane): the keys are released if the provider
        cannot answer. An attempt the back-off refuses is refused here unless it
        carries a factor code; then it goes on in the code lane (Q-837)."""
        self._throttle(source)
        now, c = self.idn.now(), self.cfg
        counted, lane = [], False
        if self._io(self.factors.source_proven, self._proof_key(realm, subject_id, source),
                    now, c.proven_source_ttl) is not True:
            key = self._backoff_key(realm, subject_id)
            a = self._io(self.factors.begin_backoff, key, now, c.backoff_free, c.backoff_base,
                         c.backoff_cap, c.attempt_retention)
            if a.allowed is True:
                counted.append(key)
            elif with_code:
                lane = True
            else:
                raise IdentityError("IDN-061")
        key = self._source_key(realm, subject_id, source)
        try:
            self._count(key)
        except IdentityError:
            self._release(counted)
            raise
        return tuple(counted) + (key,), lane

    def _account_after_password(self, realm: Realm, subject_id: str, password_ok: bool,
                                lane: bool = False, code_ok: bool = False) -> bool:
        """N3: the account key is counted only for a verified password; a wrong
        one makes the same write on a padding key. Both answer IDN-060 when
        refused, so neither the answer nor the store work shows the password.
        In the code lane (Q-837) the lane's own key is counted instead, so a
        stranger whose guesses include the password cannot lock the account;
        there an attempt that proves either factor counts, so someone holding
        the second factor without the password gets max_attempts guesses per
        lane lock, not an unbounded number."""
        if password_ok or (lane and code_ok):
            key = (self._lane_key if lane else self._account_key)(realm, subject_id)
            return self._tick(key, escalate=True, owner=(realm, subject_id)) and password_ok
        # same call and arguments as the account or lane key, so the store work
        # (count, lock, escalation) has the same shape; its answer is ignored
        self._tick(self._pad_key(realm, subject_id), escalate=True)
        return False

    def _release(self, keys) -> None:
        for k in keys:
            try:
                self.factors.release_attempt(k)
            except Exception:
                pass

    def _clear_key(self, key: str) -> None:
        self._io(self.factors.clear_attempts, key)

    def _clear(self, realm: Realm, subject_id: str) -> None:
        self._clear_key(self._account_key(realm, subject_id))
        self._clear_key(self._stepup_key(realm, subject_id))
        self._clear_key(self._lane_key(realm, subject_id))

    def _throttle(self, source: str) -> None:
        if self._io(self.sources.allow, source, self.idn.now()) is not True:
            raise IdentityError("IDN-061")

    def _password_ok(self, realm: Realm, subject_id: str, password: str, counted: tuple) -> bool:
        """A provider error is not a guess: the counted attempts are released."""
        try:
            ok = self.passwords.verify(realm.value, subject_id, password)
        except Exception:
            self._release(counted)
            raise IdentityError("IDN-064") from None
        return ok is True

    @staticmethod
    def _params(f: TotpFactor) -> dict:
        if not totp.params_ok(f.algorithm, f.digits, f.period):
            raise IdentityError("IDN-064")
        return {"digits": f.digits, "period": f.period, "algorithm": f.algorithm}

    def _key_of(self, f: TotpFactor) -> bytes:
        key = self._io(self.box.open, f.sealed_secret, _context(f))
        if not isinstance(key, (bytes, bytearray)) or not key:
            raise IdentityError("IDN-064")
        return bytes(key)

    # -- second factor: match (uniform work, no side effect), then consume ----
    def _match(self, realm: Realm, subject_id: str, code, active: tuple):
        """Return ("totp", ((factor, counter), ...)) or ("recovery", record) or
        None. Work does not depend on whether the password matched, on how many
        factors exist (up to max_factors) or on how many recovery codes are left."""
        if not isinstance(code, str) or len(code) > MAX_SECRET_INPUT:
            return None
        now, n = self.idn.now(), self.cfg.kdf_iterations
        if code.isascii() and code.isdigit() and len(code) in totp.ALLOWED_DIGITS:
            hits = []
            for f in active:
                c = totp.verify(self._key_of(f), code, now, f.last_counter, **self._params(f))
                if c is not None:
                    hits.append((f, c))
            for _ in range(max(0, self.cfg.max_factors - len(active))):
                totp.verify(_PAD_KEY, code, now, -1)
            return ("totp", tuple(hits)) if hits else None
        norm = recovery.normalise(code)
        if norm is None:
            return None
        unused = [r for r in self._io(self.factors.recovery_for, realm.value, subject_id)
                  if not r.used]
        found = None
        for i in range(max(self.cfg.recovery_codes, len(unused))):  # no early exit
            if i < len(unused):
                r = unused[i]
                if recovery.matches(norm, r.salt, r.digest, n) and found is None:
                    found = r
            else:
                recovery.matches(norm, _PAD_SALT, _PAD_DIGEST, n)
        return ("recovery", found) if found is not None else None

    def _consume(self, realm: Realm, subject_id: str, match) -> str:
        kind, value = match
        if kind == "totp":
            with self.idn.decision("mfa.verify", realm, subject_id, None, "totp"):
                for f, counter in value:  # lost compare-and-set = replay or race
                    if self._io(self.factors.advance_counter, f.factor_id, f.last_counter, counter):
                        return "totp"
                raise IdentityError("IDN-060")
        with self.idn.decision("mfa.recovery_use", realm, subject_id, None):
            if not self._io(self.factors.consume_recovery, realm.value, subject_id, value.code_id):
                raise IdentityError("IDN-060")
        return "recovery"

    def _precheck(self, realm: Realm, subject_id: str, tenant_id, mfa: bool) -> None:
        """Membership, identity and token-issue policy (IDN-009/010/011/012/013),
        the checks token issue makes, run before a factor is consumed or any
        counter is cleared: a sign-in that will be denied resets nothing."""
        if realm is Realm.CUSTOMER:
            self._io(self.idn._entry_check, subject_id, tenant_id, mfa)
            return
        staff = self._io(self.idn.repo.get_staff, subject_id)
        if staff is None or not staff.active:
            raise IdentityError("IDN-010")
        if not (mfa and staff.mfa_enrolled):
            raise IdentityError("IDN-013")

    # -- sign-in ----------------------------------------------------------
    def sign_in(self, realm: Realm, subject_id, password, code=None, *, tenant_id=None,
                source=None) -> TokenPair:
        """Password, then (when a factor is enrolled) the factor. `source` is the
        gateway's client identifier (for example a keyed hash of the address),
        never a value from the request body; without it the call is refused."""
        audit_realm = realm if isinstance(realm, Realm) else Realm.CUSTOMER
        with self.idn.decision("mfa.signin", audit_realm,
                               subject_id if _ok_text(subject_id) else None, None) as ctx:
            if (not isinstance(realm, Realm) or not _ok_text(subject_id)
                    or not isinstance(password, str) or not 0 < len(password) <= MAX_SECRET_INPUT
                    or (code is not None and not isinstance(code, str))
                    or not _ok_text(source)
                    or (realm is Realm.CUSTOMER and not _ok_text(tenant_id))
                    or (realm is Realm.STAFF and tenant_id is not None)):
                raise IdentityError("IDN-060")
            # anybody can type a name: only a member's goes into the company's log, any other into ours
            if realm is Realm.CUSTOMER and self._io(self.idn.repo.get_membership, subject_id, tenant_id) is not None:
                ctx["tenant"] = tenant_id
            with_code = code is not None and 0 < len(code) <= MAX_SECRET_INPUT
            counted, lane = self._password_gate(realm, subject_id, source, with_code)
            password_ok = self._password_ok(realm, subject_id, password, counted)
            active = self._active(realm, subject_id)
            match = self._match(realm, subject_id, code, active) if code is not None else None
            allowed = self._account_after_password(realm, subject_id, password_ok, lane,
                                                   code_ok=match is not None)
            if lane and not (allowed and active and match is not None):
                raise IdentityError("IDN-061")  # code lane: one answer for every failure
            if not allowed:
                raise IdentityError("IDN-060")  # wrong password, or account locked (N3)
            if (active and match is None) or (not active and code is not None):
                raise IdentityError("IDN-060")
            # N5: a half-done change is finished first, and no token starts inside an
            # unfinished one (a mark still running could fail after this sign-in).
            # Password and factor were right, so this refusal is not a guess: the
            # attempts counted for it are released (#651 delta item 2).
            if self._repair(realm, subject_id):
                self._release(counted + ((self._lane_key if lane else self._account_key)(
                    realm, subject_id),))
                raise IdentityError("IDN-064")
            self._precheck(realm, subject_id, tenant_id, mfa=bool(active))
            if active:
                self._consume(realm, subject_id, match)
            self._clear(realm, subject_id)  # a clear that fails denies: no token
            for k in counted:
                self._clear_key(k)
            pair = self._issue(realm, subject_id, tenant_id, mfa=bool(active))
            # A change marks before it ends sessions, so a mark seen now covers a
            # change still open; a changed factor set covers one that already
            # finished. Either way end what was just minted and hand nothing out
            # (#651 delta item 1, partner M1).
            if not self._minted_in_time(realm, subject_id, active):
                self._end_sessions(realm, subject_id)
                raise IdentityError("IDN-064")
            self._remember(realm, subject_id, source)
            return pair

    def _remember(self, realm: Realm, subject_id: str, source: str) -> None:
        """Prove the source after a completed sign-in. The one store write that
        does not deny on failure (IDN-064 would only refuse a sign-in already
        granted); it costs the owner back-off next time, never a bypass. The
        failure is audited platform-only (no tenant, no source)."""
        try:
            self.factors.remember_source(self._proof_key(realm, subject_id, source),
                                         self.idn.now())
        except Exception:
            try:
                self.idn.audit.record(at=self.idn.now(), action="mfa.remember_source",
                                      decision=DENY, code="IDN-064", realm=realm.value,
                                      subject=subject_id, tenant=None)
            except Exception:
                pass

    def _issue(self, realm, subject_id, tenant_id, mfa: bool) -> TokenPair:
        now = self.idn.now()
        if realm is Realm.CUSTOMER:
            return self.idn.issue_customer_token(subject_id, tenant_id, mfa_satisfied=mfa,
                                                 auth_time=now)
        return self.idn.issue_staff_token(subject_id, mfa_satisfied=mfa, auth_time=now)

    def step_up(self, claims: AccessClaims, code) -> TokenPair:
        """Fresh factor check on a live session; returns a token with auth_time=now."""
        realm, sid = self._caller_safe(claims)
        with self.idn.decision("mfa.step_up", realm, sid, own_tenant(claims)):
            self._fresh_factor(claims, code)
            return self._issue(realm, sid, claims.tenant, mfa=True)

    def _fresh_factor(self, claims, code) -> None:
        realm, sid = self._caller(claims)
        active = self._active(realm, sid)
        if not active:
            raise IdentityError("IDN-013")
        self._attempt(realm, sid)
        match = self._match(realm, sid, code, active)
        if match is None:
            raise IdentityError("IDN-060")
        self._consume(realm, sid, match)
        self._clear_key(self._stepup_key(realm, sid))  # the factor, not the password: own key only

    def step_up_for(self, claims: AccessClaims, code, action, target, digest) -> str:
        """F2: a fresh factor check that mints a single-use ticket bound to this
        session, `action`, `target` and the payload's SHA-256 `digest` (hex)."""
        realm, sid = self._caller_safe(claims)
        ok = stepup.binding_ok(action, target, digest)
        with self.idn.decision("mfa.step_up_grant", realm, sid, own_tenant(claims),
                               f"{action} {target}" if ok else ""):
            if not ok or not _ok_text(getattr(claims, "session_id", None)):
                raise IdentityError("IDN-065")  # empty session id: defence in depth, verified claims never carry one
            if getattr(claims, "kind", None) is not PrincipalKind.HUMAN:
                raise IdentityError("IDN-070")
            self._fresh_factor(claims, code)
            ticket = self._random(32).hex()
            grant = stepup.StepUpGrant(realm.value, sid, claims.tenant, claims.session_id,
                                       action, target, digest,
                                       self.idn.now() + self.cfg.step_up_grant_ttl)
            self._io(self.factors.put_step_up, stepup.ticket_hash(ticket), grant)
            return ticket

    def redeem_step_up(self, claims: AccessClaims, ticket, action, target, digest) -> None:
        """Spend a ticket from `step_up_for` for exactly this session, action,
        target and digest. The session is checked first (IDN-009 or IDN-010 for a
        dead one, IDN-064 if a repair fails); a ticket of any other shape than
        64 lowercase hex is IDN-065 before the store is asked; after that any
        mismatch, reuse or expiry is IDN-065 and burns the ticket."""
        realm, sid = self._caller_safe(claims)
        ok = stepup.binding_ok(action, target, digest)
        with self.idn.decision("mfa.step_up_redeem", realm, sid, own_tenant(claims),
                               f"{action} {target}" if ok else ""):
            self._caller(claims)
            if not stepup.ticket_ok(ticket) or not _ok_text(claims.session_id):
                raise IdentityError("IDN-065")
            grant = self._io(self.factors.take_step_up, stepup.ticket_hash(ticket))
            want = (realm.value, sid, claims.tenant, claims.session_id, action, target, digest)
            if (not ok or not isinstance(grant, stepup.StepUpGrant)
                    or not _is_int(grant.expires_at) or self.idn.now() >= grant.expires_at
                    or (grant.realm, grant.subject_id, grant.tenant_id, grant.session_id,
                        grant.action, grant.target, grant.digest) != want):
                raise IdentityError("IDN-065")

    @staticmethod
    def _caller_safe(claims) -> tuple:
        realm = getattr(claims, "realm", None)
        sid = getattr(claims, "subject", None)
        return (realm if isinstance(realm, Realm) else Realm.CUSTOMER), sid

    # -- enrolment --------------------------------------------------------
    def _begin(self, realm: Realm, subject_id: str, bootstrap: bool) -> EnrolmentStart:
        mine = self._mine(realm, subject_id)
        if len([f for f in mine if f.status is FactorStatus.ACTIVE]) >= self.cfg.max_factors:
            raise IdentityError("IDN-062")
        for f in mine:
            if f.status is FactorStatus.PENDING:
                self._io(self.factors.delete_factor, f.factor_id)
        factor = TotpFactor(self._random(16).hex(), realm.value, subject_id, b"",
                            self.idn.now(), bootstrap=bootstrap)
        key = self._random(totp.SECRET_BYTES)
        sealed = self._io(self.box.seal, key, _context(factor))
        if not isinstance(sealed, (bytes, bytearray)) or not sealed:
            raise IdentityError("IDN-064")
        self._io(self.factors.put_factor, replace(factor, sealed_secret=bytes(sealed)))
        return EnrolmentStart(factor.factor_id, totp.b32(key),
                              totp.provisioning_uri(key, subject_id, self.cfg.issuer_label))

    def _first_factor_proof(self, claims, realm: Realm, subject_id: str, password,
                            source) -> None:
        """H1: a first customer factor needs the password proven now. Without a
        password the session's auth_time (set at password sign-in, unchanged by
        refresh) must be within STEP_UP_MAX_AGE; otherwise the password is
        re-verified here with the sign-in gates: counted per (subject, source)
        until it verifies (N4), then on the account key; failing as IDN-060."""
        if password is None:
            if self.idn.now() - claims.auth_time > STEP_UP_MAX_AGE:
                raise IdentityError("IDN-013")
            return
        if (not isinstance(password, str) or not 0 < len(password) <= MAX_SECRET_INPUT
                or not _ok_text(source)):
            raise IdentityError("IDN-060")
        counted, _ = self._password_gate(realm, subject_id, source)
        ok = self._password_ok(realm, subject_id, password, counted)
        if not self._account_after_password(realm, subject_id, ok):
            raise IdentityError("IDN-060")
        for k in counted + (self._account_key(realm, subject_id),):
            self._clear_key(k)

    def begin_totp_enrolment(self, claims: AccessClaims, password=None, *,
                             source=None) -> EnrolmentStart:
        """Customer first factor: proof of the password now (see
        `_first_factor_proof`). Any further factor, or a staff factor, needs a
        recent MFA step-up. `source` (gateway-supplied) is required with a password."""
        realm, sid = self._caller_safe(claims)
        with self.idn.decision("mfa.enrol_begin", realm, sid, own_tenant(claims)):
            realm, sid = self._caller(claims)
            if self._active(realm, sid) or realm is Realm.STAFF:
                self.idn.require_step_up(claims)
            else:
                self._first_factor_proof(claims, realm, sid, password, source)
            return self._begin(realm, sid, bootstrap=False)

    def begin_staff_bootstrap(self, staff_id, ticket, *, source=None) -> EnrolmentStart:
        """First staff factor, before any staff token can exist: an admin-issued
        single-use ticket, younger than bootstrap_ttl, proves the enrolment is
        authorised. Unknown, inactive or already-enrolled staff and a bad, used
        or expired ticket all give IDN-060; attempts are counted per staff id."""
        with self.idn.decision("mfa.enrol_begin", Realm.STAFF,
                               staff_id if _ok_text(staff_id) else None, None, "bootstrap"):
            if not _ok_text(staff_id) or not _ok_text(ticket) or not _ok_text(source):
                raise IdentityError("IDN-060")
            self._throttle(source)
            key = self._bootstrap_key(staff_id)
            self._count(key)
            now = self.idn.now()
            staff = self._io(self.idn.repo.get_staff, staff_id)
            enrolled = bool(self._active(Realm.STAFF, staff_id))
            issued = (self._io(self.bootstrap.consume, staff_id, ticket, now)
                      if self.bootstrap is not None else None)
            fresh = _is_int(issued) and 0 <= now - issued < self.cfg.bootstrap_ttl
            if staff is None or not staff.active or enrolled or not fresh:
                raise IdentityError("IDN-060")
            self._clear_key(key)
            return self._begin(Realm.STAFF, staff_id, bootstrap=True)

    def confirm_totp_enrolment(self, realm: Realm, subject_id, factor_id, code, *,
                               claims: Optional[AccessClaims] = None) -> tuple:
        """Prove the authenticator works. Returns the recovery codes (shown once)
        when this is the subject's first active factor, else an empty tuple.
        Activation ends every existing session of the subject."""
        audit_realm = realm if isinstance(realm, Realm) else Realm.CUSTOMER
        with self.idn.decision("mfa.enrol_confirm", audit_realm,
                               subject_id if _ok_text(subject_id) else None, None):
            if not isinstance(realm, Realm) or not _ok_text(subject_id):
                raise IdentityError("IDN-062")
            f = self._io(self.factors.get_factor, factor_id) if _ok_text(factor_id) else None
            if (f is None or f.realm != realm.value or f.subject_id != subject_id
                    or f.status is not FactorStatus.PENDING):
                raise IdentityError("IDN-062")
            if self.idn.now() - f.created_at >= self.cfg.pending_ttl:
                self._io(self.factors.delete_factor, factor_id)
                raise IdentityError("IDN-062")
            others = [x for x in self._active(realm, subject_id) if x.factor_id != factor_id]
            if not f.bootstrap:
                if claims is None or self._caller(claims) != (realm, subject_id):
                    raise IdentityError("IDN-013")
                if others:
                    self.idn.require_step_up(claims)
            self._attempt(realm, subject_id)
            counter = totp.verify(self._key_of(f), code, self.idn.now(), -1, **self._params(f))
            if counter is None:
                raise IdentityError("IDN-060")
            token = self._begin_change(realm, subject_id)
            count = self._io(self.factors.activate_factor, factor_id, counter)
            if not _is_int(count) or count < 1:
                raise IdentityError("IDN-062")
            self._notice("mfa.factor_added", realm, subject_id)  # sent even if a follow-up fails
            self._clear_key(self._stepup_key(realm, subject_id))  # own key only, like step-up
            codes = self._new_recovery(realm, subject_id) if count == 1 else ()
            self._finish_change(realm, subject_id, token)
            return codes

    # -- recovery codes ---------------------------------------------------
    def _new_recovery(self, realm: Realm, subject_id: str) -> tuple:
        codes = [recovery.new_code(self._random) for _ in range(self.cfg.recovery_codes)]
        records = []
        for c in codes:
            salt = self._random(16)
            records.append(RecoveryRecord(self._random(8).hex(), realm.value, subject_id, salt,
                                          recovery.hash_code(recovery.normalise(c), salt, self.cfg.kdf_iterations)))
        records = tuple(records)
        self._io(self.factors.replace_recovery, realm.value, subject_id, records)
        return tuple(codes)

    def regenerate_recovery_codes(self, claims: AccessClaims) -> tuple:
        realm, sid = self._caller_safe(claims)
        with self.idn.decision("mfa.recovery_regenerate", realm, sid, own_tenant(claims)):
            realm, sid = self._caller(claims)
            self.idn.require_step_up(claims)
            if not self._active(realm, sid):
                raise IdentityError("IDN-062")
            codes = self._new_recovery(realm, sid)
            self._notice("mfa.recovery_regenerated", realm, sid)
            return codes

    # -- removal ----------------------------------------------------------
    def remove_factor(self, claims: AccessClaims, factor_id) -> None:
        realm, sid = self._caller_safe(claims)
        with self.idn.decision("mfa.remove", realm, sid, own_tenant(claims)):
            realm, sid = self._caller(claims)
            self.idn.require_step_up(claims)
            f = self._io(self.factors.get_factor, factor_id) if _ok_text(factor_id) else None
            if f is None or f.realm != realm.value or f.subject_id != sid:
                raise IdentityError("IDN-063")
            keep_one = self._must_keep(realm, sid)
            if (keep_one and f.status is FactorStatus.ACTIVE
                    and len(self._active(realm, sid)) <= 1):
                raise IdentityError("IDN-062")  # refused before any session ends
            token = self._begin_change(realm, sid) if f.status is FactorStatus.ACTIVE else None
            # one atomic write: never leaves zero factors when policy demands one
            left = self._io(self.factors.remove_factor, factor_id, realm.value, sid, keep_one)
            if not _is_int(left) or left < 0:
                raise IdentityError("IDN-062")
            if token is not None:
                self._notice("mfa.factor_removed", realm, sid)  # sent even if a follow-up fails
                if left == 0:
                    self._io(self.factors.clear_recovery_if_no_active, realm.value, sid)
                self._finish_change(realm, sid, token)

    def _must_keep(self, realm: Realm, subject_id: str) -> bool:
        """The last factor stays when policy demands MFA: always for staff, and
        for a customer when any of the person's memberships (any tenant) does."""
        if realm is Realm.STAFF:
            return True
        repo = self.idn.repo
        for m in self._io(repo.memberships_for_person, subject_id):
            tenant = self._io(repo.get_tenant, m.tenant_id)
            roles = resolve_roles(self.idn.roles, m.tenant_id, subject_id)
            if mfa_required(roles, tenant_mfa_for_all=bool(tenant is not None and tenant.mfa_for_all),
                            membership_flag=m.mfa_required):
                return True
        return False
