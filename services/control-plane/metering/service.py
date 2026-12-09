"""Metering and plan gating (PLT-039). The tenant comes only from verified, live
AccessClaims; no call takes a tenant argument. Fail closed: anything unexpected is
a refusal. This is a fixture-grade gate: no billing, no real entitlement
enforcement (PLT-006 and PLT-004 are not built). Allowed never means permitted:
permission checks, the human floor and the module's own flags still run. Every
record and every denial is written to the audit port; a failed audit write refuses.
Audit volume (rules for the real audit port; the fake stores everything):
- a denial from `check` is written once per (tenant, subject, meter, outcome) per minute;
  further identical denials in that minute are counted, not stored.
- every `record` "attempt" event is stored; none is collapsed or dropped.
- a `record` policy denial (MTR-020, MTR-021, MTR-022) is written once per (tenant, subject,
  meter, request id, outcome) per minute; repeats in that minute are counted, not stored.
- "attempt" events are capped at 300 per (tenant, subject) per minute (so at most 600 `record`
  events); past the cap the attempt write raises, so `record` refuses with MTR-050 before
  counting anything (fail closed: a refusal, never a dropped event). The cap never refuses
  the outcome event after an attempt it accepted. Callers must not retry a policy denial with the
  same id in the same month, and must back off (1 s, doubling) before retrying an MTR-050.
The live plan directory must return no plan for suspended, exported and deleted tenants
(live claims still verify after a suspension, so this is the only block; PLT-006 on PLT-004)."""

import dataclasses
import datetime
import threading

from identity import IdentityError
from identity.tokens import AccessClaims, check_live

from .errors import MeterError
from .model import Allowance, Decision, Plan, Usage, valid_dims, valid_request_id, valid_units

_DENIED = "denied"


def _period(now: int) -> int:
    d = datetime.datetime.fromtimestamp(now, datetime.timezone.utc)
    return d.year * 12 + d.month - 1


class MeteringService:
    def __init__(self, plans, store, clock, audit):
        self._plans = plans
        self._store = store
        self._clock = clock
        self._audit = audit
        self._hw = 0
        self._hw_lock = threading.Lock()

    # -- internals ---------------------------------------------------------
    def _now(self) -> int:
        # Read, compare and set under one lock, so threads racing across a clock
        # tick never see the clock go backwards.
        with self._hw_lock:
            try:
                now = self._clock()
            except Exception:
                raise MeterError("MTR-031") from None
            if type(now) is not int or now <= 0 or now < self._hw:
                raise MeterError("MTR-031")
            self._hw = now
            return now

    def _log(self, action, claims, now, dims, units, request_id, outcome):
        """Write one audit event; any failure is MTR-050 (fail closed)."""
        try:
            self._audit.record(at=now, action=action, tenant=claims.tenant, subject=claims.subject,
                               token_id=claims.token_id, request_id=request_id,
                               module=dims[0], category=dims[1], market=dims[2], scope=dims[3],
                               units=units, outcome=outcome)
        except Exception:
            raise MeterError("MTR-050") from None

    @staticmethod
    def _tenant(claims, now) -> str:
        if not isinstance(claims, AccessClaims):
            raise MeterError("MTR-010")
        try:
            check_live(claims, now)
        except IdentityError:
            raise MeterError("MTR-010") from None
        t = claims.tenant
        if not isinstance(t, str) or not t:
            raise MeterError("MTR-010")
        return t

    def _allowance(self, tenant, dims):
        """(allowance, None) or (None, reason). Plan or directory trouble raises."""
        if not valid_dims(*dims):
            raise MeterError("MTR-003")
        try:
            plan = self._plans.plan_for(tenant)
        except Exception:
            raise MeterError("MTR-050") from None
        if plan is None:
            return None, "MTR-021"
        if not isinstance(plan, Plan):
            raise MeterError("MTR-050")
        a = plan.allowance(*dims)
        return (a, None) if a is not None else (None, "MTR-020")

    @staticmethod
    def _denied(reason, used=0, free=0):
        if reason == "MTR-022":
            return Decision(False, "exhausted", reason, used=used, remaining=max(free - used, 0))
        return Decision(False, _DENIED, reason, used=used)

    # -- API ---------------------------------------------------------------
    def check(self, claims, module, category, market, scope=None, units=1) -> Decision:
        """Would `units` more be allowed? Reads only; never raises."""
        try:
            now = self._now()
            tenant = self._tenant(claims, now)
            if not valid_units(units):
                raise MeterError("MTR-003")
            dims = (module, category, market, scope)
            a, why = self._allowance(tenant, dims)
            if a is None:
                self._log("check", claims, now, dims, units, None, why)
                return self._denied(why)
            used = self._store.used(tenant, dims, _period(now))
            if a.mode == "hard" and used + units > a.free:
                self._log("check", claims, now, dims, units, None, "MTR-022")
                return self._denied("MTR-022", used, a.free)
            return self._decide(a, used, False)
        except MeterError as e:
            return self._denied(e.code)
        except Exception:
            return self._denied("MTR-050")

    def record(self, claims, module, category, market, units, request_id, scope=None) -> Decision:
        """Count units against the caller's tenant. Policy outcomes (no plan, no such
        meter, allowance used up) come back as a denied Decision and count nothing;
        bad input, bad claims and store or audit trouble raise MeterError.
        MTR-050 means the outcome is unknown (the units may have been counted):
        retry with the same request id, never a new one, so nothing counts twice.
        A retry returns the first call's result (marked `replayed=True`), even across a month
        boundary, after the allowance is used up and after the plan's free, mode or warn_bp change:
        the allowance in force at the first count is stored with the request and used again.
        A replay is answered only while the tenant still has a live plan with that meter; if the
        plan or meter is gone, the current denial (MTR-021 or MTR-020) is returned, nothing counted.

        Calling rules (for module code; this service has no permission check of its own):
        - `request_id` must be derived on the server from the unit of work (for example the order
          id), never chosen by a client; a replay means "already counted", not "allowed again".
        - Record first, then act, using the same id on every retry. There is no refund: if the act
          fails, the units stay counted (a deliberate fixture-grade rule; any refund path is a
          PLT-008 decision).
        - Dimensions come from trusted state, never from caller input; any live member can reach a
          call that passes them through, so module code authorises the caller itself.
        - If the audit write after the count fails, MTR-050 is raised although the units were
          counted; the "attempt" event already on record covers that, and a retry with the same id
          adds the "replayed" event."""
        now = self._now()
        tenant = self._tenant(claims, now)
        if not valid_units(units):
            raise MeterError("MTR-003")
        if not valid_request_id(request_id):
            raise MeterError("MTR-003")
        dims = (module, category, market, scope)
        a, why = self._allowance(tenant, dims)
        if a is None:
            self._log("record", claims, now, dims, units, request_id, why)
            return self._denied(why)
        warn_at = -(-a.free * a.warn_bp // 10000)  # smallest used with used/free >= warn_bp
        # The attempt is on record before anything is counted: if a later write fails, the audit still
        # shows that this request id may have been counted. A failed write here refuses, counting nothing.
        self._log("record", claims, now, dims, units, request_id, "attempt")
        try:
            ok, used, new, replay, first = self._store.apply(
                tenant, dims, _period(now), request_id, units,
                a.free if a.mode == "hard" else None, warn_at, a)
        except MeterError as e:
            self._log("record", claims, now, dims, units, request_id, e.code)  # MTR-030: id reused for another count
            raise
        except Exception:
            raise MeterError("MTR-050") from None
        if not ok:
            self._log("record", claims, now, dims, units, request_id, "MTR-022")
            return self._denied("MTR-022", used, a.free)
        if not isinstance(first, Allowance):
            raise MeterError("MTR-050")
        self._log("record", claims, now, dims, units, request_id, "replayed" if replay else "allowed")
        return dataclasses.replace(self._decide(first, used, new), replayed=replay)

    def usage(self, claims, module, category, market, scope=None) -> Usage:
        now = self._now()
        tenant = self._tenant(claims, now)
        dims = (module, category, market, scope)
        a, why = self._allowance(tenant, dims)
        if a is None:
            raise MeterError(why)
        try:
            used = self._store.used(tenant, dims, _period(now))
        except Exception:
            raise MeterError("MTR-050") from None
        return Usage(used, a.free, max(a.free - used, 0))

    @staticmethod
    def _decide(a, used, new_warning) -> Decision:
        over = max(used - a.free, 0)
        warned = used * 10000 >= a.free * a.warn_bp
        state = "beyond_free" if over else ("warning" if warned else "ok")
        return Decision(True, state, used=used, remaining=max(a.free - used, 0), beyond_free=over,
                        new_warning=new_warning,
                        charged_by="tenant_provider" if over and a.mode == "soft" else "")
