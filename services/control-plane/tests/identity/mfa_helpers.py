"""Test doubles for SEC-005. Every secret is built at run time; none is a literal."""

import hashlib
import hmac
import itertools
import secrets

from identity import Realm
from identity.mfa import InMemoryFactorRepository, MfaConfig, MfaService
from identity.mfa import totp


class FakeBox:
    """Stand-in for a KMS, tests only: a keystream per context plus an HMAC tag
    over context and ciphertext, so `open` refuses another context (the AEAD
    property the SecretBox contract requires). Not real encryption."""

    TAG = 32

    def __init__(self):
        self.k = secrets.token_bytes(32)
        self.t = secrets.token_bytes(32)

    def _stream(self, context, n):
        return hmac.new(self.k, context.encode(), hashlib.sha256).digest()[:n]

    def _tag(self, context, ct):
        return hmac.new(self.t, context.encode() + b"|" + ct, hashlib.sha256).digest()

    def seal(self, plaintext, context):
        ct = bytes(a ^ b for a, b in zip(plaintext, self._stream(context, len(plaintext))))
        return ct + self._tag(context, ct)

    def open(self, sealed, context):
        ct, tag = sealed[:-self.TAG], sealed[-self.TAG:]
        if not hmac.compare_digest(tag, self._tag(context, ct)):
            raise ValueError("authentication failed")
        return bytes(a ^ b for a, b in zip(ct, self._stream(context, len(ct))))


class FakePasswords:
    def __init__(self):
        self.good = {}

    def set(self, realm, sid):
        pw = secrets.token_urlsafe(12)
        self.good[(realm, sid)] = pw
        return pw

    def verify(self, realm, subject_id, password):
        return hmac.compare_digest(self.good.get((realm, subject_id), "x" * 99).encode(),
                                   password.encode())


class FakeBootstrap:
    def __init__(self, clock):
        self.clock = clock
        self.tickets = {}

    def issue(self, staff_id):
        t = secrets.token_urlsafe(12)
        self.tickets[staff_id] = (t, self.clock())
        return t

    def consume(self, staff_id, ticket, now):
        t, issued = self.tickets.pop(staff_id, (None, None))
        return issued if t is not None and hmac.compare_digest(t, ticket) else None


class AllowSources:
    """Gateway SourceThrottle stand-in: allows every source unless blocked."""

    def __init__(self):
        self.blocked = set()

    def allow(self, source, now):
        return source not in self.blocked


class Notices:
    """Notice outbox stand-in (F4): records each notice; `fail` makes it raise."""

    def __init__(self):
        self.sent = []
        self.fail = False

    def __call__(self, notice):
        if self.fail:
            raise RuntimeError("outbox down")
        self.sent.append(dict(notice))


class Hooked(InMemoryFactorRepository):
    """Runs `on_factors_for` right after a snapshot is returned (interleaving tests)."""

    on_factors_for = None
    fail = False

    def factors_for(self, realm, subject_id):
        if self.fail:
            raise RuntimeError("store down")
        snap = super().factors_for(realm, subject_id)
        hook, self.on_factors_for = self.on_factors_for, None
        if hook:
            hook(snap)
        return snap


FAST = MfaConfig(kdf_iterations=1000)


def fixed_keys():
    """Random bytes for the service, but the TOTP keys are the same on every run. A random key gives
    the same digits for two neighbouring steps about once in a million; the service then refuses the
    second code on purpose (test_mfa_totp.py), and a test that needs two codes fails."""
    made = itertools.count(1)

    def rng(n):
        if n == totp.SECRET_BYTES:
            return hashlib.sha256(b"test totp key %d" % next(made)).digest()[:n]
        return secrets.token_bytes(n)
    return rng


class MfaWorld:
    def __init__(self, w, repo=None):
        self.w = w
        self.factors = repo or Hooked()
        self.passwords, self.bootstrap, self.box = FakePasswords(), FakeBootstrap(w.clock), FakeBox()
        self.sources, self.notices = AllowSources(), Notices()
        self.svc = MfaService(idn=w.idn, factors=self.factors, box=self.box,
                              passwords=self.passwords, sources=self.sources,
                              notices=self.notices, rng=fixed_keys(),
                              bootstrap=self.bootstrap, config=FAST)

    def key(self, factor_id):
        f = self.factors.get_factor(factor_id)
        return self.box.open(f.sealed_secret, f"{f.realm}:{f.subject_id}:{f.factor_id}")

    def code(self, factor_id, offset=0):
        return totp.hotp(self.key(factor_id), totp.counter_at(self.w.clock()) + offset)

    def enrol_customer(self, pid="p-clerk", tenant="t-a"):
        """First factor via a live non-MFA session; returns (factor_id, recovery codes)."""
        claims = self.w.claims(pid, tenant, mfa=False)
        start = self.svc.begin_totp_enrolment(claims)
        codes = self.svc.confirm_totp_enrolment(
            Realm.CUSTOMER, pid, start.factor_id, self.code(start.factor_id), claims=claims)
        return start.factor_id, codes
