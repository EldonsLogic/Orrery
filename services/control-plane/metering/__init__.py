"""Metering and plan gating per tenant, module, category and market (PLT-039).
Fixtures only: no billing, no real entitlement enforcement (PLT-006). A hard
allowance (the storefront add-on) refuses past its limit; a soft one (WhatsApp
service messages) keeps allowing and reports units past the free tier as the
tenant's own provider's charge. Tenancy comes only from verified claims."""

from .errors import MeterError
from .model import Allowance, Decision, Plan, Usage
from .service import MeteringService
from .store import InMemoryMeterAudit, InMemoryMeterStore, StaticPlanDirectory

__all__ = ["Allowance", "Decision", "InMemoryMeterAudit", "InMemoryMeterStore", "MeterError", "MeteringService",
           "Plan", "StaticPlanDirectory", "Usage"]
