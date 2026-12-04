"""Metering and plan gating (PLT-039). The tenant comes only from verified, live
AccessClaims; no call takes a tenant argument. Fail closed: anything unexpected is
a refusal. This is a fixture-grade gate: no billing, no real entitlement
enforcement (PLT-006 and PLT-004 are not built). Allowed never means permitted:
permission checks, the human floor and the module's own flags still run."""

import datetime

from identity import IdentityError
from identity.tokens import AccessClaims, check_live

from .errors import MeterError
from .model import Decision, Usage, valid_dims, valid_units

_DENIED = "denied"


def _period(now: int) -> int:
    d = datetime.datetime.fromtimestamp(now, datetime.timezone.utc)
    return d.year * 12 + d.month - 1


class MeteringService:
    def __init__(self, plans, store, clock):
        self._plans = plans
        self._store = store
        self._clock = clock
        self._hw = 0

    # -- internals ---------------------------------------------------------
    def _now(self) -> int:
        try:
            now = self._clock()
        except Exception:
            raise MeterError("MTR-031") from None
        if type(now) is not int or now <= 0 or now < self._hw:
            raise MeterError("MTR-031")
        self._hw = now
        return now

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
        a = plan.allowance(*dims)
        return (a, None) if a is not None else (None, "MTR-020")

    @staticmethod
    def _denied(reason, used=0):
        return Decision(False, _DENIED if reason != "MTR-022" else "exhausted", reason, used=used)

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
                return self._denied(why)
            used = self._store.used(tenant, dims, _period(now))
            if a.mode == "hard" and used + units > a.free:
                return self._denied("MTR-022", used)
            return self._decide(a, used, False)
        except MeterError as e:
            return self._denied(e.code)
        except Exception:
            return self._denied("MTR-050")

    def record(self, claims, module, category, market, units, request_id, scope=None) -> Decision:
        """Count units against the caller's tenant. Policy outcomes (no plan, no such
        meter, allowance used up) come back as a denied Decision and count nothing;
        bad input, bad claims and store trouble raise MeterError."""
        now = self._now()
        tenant = self._tenant(claims, now)
        if not valid_units(units):
            raise MeterError("MTR-003")
        if not isinstance(request_id, str) or not 1 <= len(request_id) <= 128:
            raise MeterError("MTR-003")
        dims = (module, category, market, scope)
        a, why = self._allowance(tenant, dims)
        if a is None:
            return self._denied(why)
        period = _period(now)
        try:
            ok, used = self._store.apply(tenant, dims, period, request_id, units,
                                         a.free if a.mode == "hard" else None)
            if not ok:
                return self._denied("MTR-022", used)
            new = False
            if used * 10000 >= a.free * a.warn_bp:
                new = self._store.mark_warning(tenant, dims, period)
        except MeterError:
            raise
        except Exception:
            raise MeterError("MTR-050") from None
        return self._decide(a, used, new)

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
