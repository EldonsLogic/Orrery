"""Plans, allowances and decisions (PLT-039). Fixture-grade: no prices, no money.
A meter is (module, category, market, scope). scope names a sub-unit such as one
WhatsApp number, or is None. Plans are data handed in through a directory port."""

import dataclasses
import re
import types

from .errors import MeterError

_ID = re.compile(r"^[a-z][a-z0-9_.-]{0,63}$")
_MARKET = re.compile(r"^[A-Z]{2}$")
_SCOPE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
MAX_UNITS = 10**9
MODES = ("hard", "soft")


def valid_dims(module, category, market, scope) -> bool:
    return (isinstance(module, str) and _ID.fullmatch(module) is not None
            and isinstance(category, str) and _ID.fullmatch(category) is not None
            and isinstance(market, str) and _MARKET.fullmatch(market) is not None
            and (scope is None or (isinstance(scope, str) and _SCOPE.fullmatch(scope) is not None)))


_REQUEST_ID = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")


def valid_request_id(r) -> bool:
    return isinstance(r, str) and _REQUEST_ID.fullmatch(r) is not None


def valid_units(n) -> bool:
    return type(n) is int and 1 <= n <= MAX_UNITS


@dataclasses.dataclass(frozen=True)
class Allowance:
    """free units per UTC month. hard: refuse past free (our own add-on allowance).
    soft: keep allowing; units past free are the tenant's own provider's charge
    (for example Meta's), which Seshna neither bills nor collects."""
    free: int
    mode: str
    warn_bp: int  # warn once when used reaches this share of free, in basis points

    def __post_init__(self):
        if (type(self.free) is not int or not 0 <= self.free <= MAX_UNITS
                or self.mode not in MODES
                or type(self.warn_bp) is not int or not 1 <= self.warn_bp <= 10000):
            raise MeterError("MTR-001")


@dataclasses.dataclass(frozen=True)
class Plan:
    plan_id: str
    allowances: dict

    def __post_init__(self):
        if not isinstance(self.plan_id, str) or not self.plan_id:
            raise MeterError("MTR-001")
        if not isinstance(self.allowances, dict):
            raise MeterError("MTR-001")
        for key, a in self.allowances.items():
            if (not isinstance(key, tuple) or len(key) != 4 or not valid_dims(*key)
                    or not isinstance(a, Allowance)):
                raise MeterError("MTR-001")
        object.__setattr__(self, "allowances", types.MappingProxyType(dict(self.allowances)))  # read-only copy

    def allowance(self, module, category, market, scope):
        return self.allowances.get((module, category, market, scope))


@dataclasses.dataclass(frozen=True)
class Decision:
    allowed: bool
    state: str  # ok | warning | beyond_free | exhausted | denied
    reason: str = ""  # MTR code when denied
    used: int = 0
    remaining: int = 0
    beyond_free: int = 0
    new_warning: bool = False
    charged_by: str = ""  # "tenant_provider" when units past free are the tenant's own provider's
    replayed: bool = False  # True: this request id was already counted; nothing was added now, and every
    #                         field is the first call's (its used and allowance), not the meter's current state


@dataclasses.dataclass(frozen=True)
class Usage:
    used: int
    free: int
    remaining: int
