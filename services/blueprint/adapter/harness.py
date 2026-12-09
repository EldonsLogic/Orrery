"""AdapterHarness (contracts/engine-adapter.md section 15.1): the only door the conformance suite uses.

The real adapter (apps/engine, BPL-012) provides its own subclass and points `ADAPTER_HARNESS=module:factory` at it.
Every method here is required: a harness that raises NotImplementedError for one makes the tests that need it FAIL,
so a green run always means every ADP-C item ran. Every method, extensions included, is defined in the contract's 15.1 (0.1.2;
requires_binding() since 0.3.0, the one method with a default).
"""
from __future__ import annotations

import abc
import importlib
import os
import re
import sys
from typing import Any, Callable

from .fake import FakeAdapter, HooksDisabled


class AdapterHarness(abc.ABC):
    # --- section 15.1
    @abc.abstractmethod
    def call(self, operation: str, context: dict, input: dict) -> dict: ...  # noqa: A002

    @abc.abstractmethod
    def fault(self, stage: str, step_seq: int | None = None, post_condition_id: str | None = None,
              during_compensation: bool = False) -> None:
        """Arm one fault, consumed by the next matching call. stage: prepare, execute, reconcile, finalize, deadline.
        during_compensation=True also makes the compensation that follows this fault fail."""

    @abc.abstractmethod
    def data_probe(self, pointer: str, value: Any = None, tenant_id: str | None = None) -> Any:
        """Write `value` (when not None) to the stored data of the field at pointer; return what is stored."""

    @abc.abstractmethod
    def auth_probe(self, member_ref: str, tenant_id: str | None = None) -> dict:
        """{"exists", "canAuthenticate", "emailSent"} for a shadow user."""

    @abc.abstractmethod
    def action_probe(self, member_ref: str, tenant_id: str | None = None) -> dict:
        """{"allowed"}: whether the shadow user can act on the tenant's behalf."""

    @abc.abstractmethod
    def events(self) -> list[dict]: ...

    @abc.abstractmethod
    def reset(self) -> None: ...

    # --- the rest of section 15.1 (0.1.2): needed by specific ADP-C items, required for a complete run
    def on_lock_held(self, callback: Callable[[], None]) -> None:
        """Run callback once while the next apply or rollback holds the site lock (ADP-C-042)."""
        raise NotImplementedError

    def advance_time(self, seconds: int) -> None:
        """Move the adapter clock forward (plan token expiry, ADP-C-034)."""
        raise NotImplementedError

    def set_site_state(self, tenant_id: str, state: str) -> None:
        """Put an existing site in provisioning or failed (ADP-C-017)."""
        raise NotImplementedError

    def audit_log(self) -> list[dict]:
        """Audit records with at least auditId (ADP-C-070)."""
        raise NotImplementedError

    def dropped_data(self) -> list[str]:
        """Pointers whose stored data an operation removed. Must stay empty (ADP-C-050)."""
        raise NotImplementedError

    def plan_evidence(self, evidence_ref: str, tenant_id: str | None = None) -> list[str]:
        """The adapter's own plan evidence (storage statements recorded at plan time) for an `evidenceRef`; an unknown
        ref is an error (ADP-C-050)."""
        raise NotImplementedError

    def execution_journal(self) -> list[dict]:
        """The durable step journal: every step actually run, in order, {artifactId, seq, phase: execute|compensate}.
        Read from the adapter, not reconstructed from exports (ADP-C-047, ADP-C-071)."""
        raise NotImplementedError

    def without_test_hooks(self) -> "AdapterHarness":
        """A fresh instance built like production, with no fault hooks (ADP-C-069)."""
        raise NotImplementedError

    def requires_binding(self) -> bool:
        """Whether the adapter refuses a pre-binding artifact (schema 0.1.0 or 0.2.0) on a production site (contract
        4.4, ADP-C-075). Defaults to False, so a harness that predates 0.3.0 keeps passing unchanged; an adapter that
        makes ADP-C-075 a MUST (the engine adapter from ERP-046) returns True for its refusing build. The whole suite
        cannot pass with True (its setup applies 0.1.0 samples to production sites), so that build runs only the
        ADP-C-075 cases (-k adp_c_075) and a test build with the refusal off (False) runs the whole suite (contract
        ADP-C-075, 15.1)."""
        return False


class FakeHarness(AdapterHarness):
    def __init__(self, adapter: FakeAdapter | None = None, default_tenant: str = "t_alpha"):
        self.adapter = adapter or FakeAdapter()
        self.default_tenant = default_tenant

    def call(self, operation, context, input):  # noqa: A002
        return self.adapter.call(operation, context, input)

    def fault(self, stage, step_seq=None, post_condition_id=None, during_compensation=False):
        self.adapter.fault(stage, step_seq, post_condition_id, during_compensation)

    def data_probe(self, pointer, value=None, tenant_id=None):
        return self.adapter.data_probe(tenant_id or self.default_tenant, pointer, value)

    def auth_probe(self, member_ref, tenant_id=None):
        return self.adapter.auth_probe(tenant_id or self.default_tenant, member_ref)

    def action_probe(self, member_ref, tenant_id=None):
        return self.adapter.action_probe(tenant_id or self.default_tenant, member_ref)

    def events(self):
        return self.adapter.events()

    def reset(self):
        self.adapter.reset()

    def on_lock_held(self, callback):
        self.adapter.on_lock_held(callback)

    def advance_time(self, seconds):
        self.adapter.advance_time(seconds)

    def set_site_state(self, tenant_id, state):
        self.adapter.set_site_state(tenant_id, state)

    def audit_log(self):
        return self.adapter.audit_log()

    def dropped_data(self):
        return list(self.adapter.dropped_data)

    def plan_evidence(self, evidence_ref, tenant_id=None):
        return self.adapter.plan_evidence(tenant_id or self.default_tenant, evidence_ref)

    def execution_journal(self):
        return self.adapter.execution_journal()

    def requires_binding(self):
        return self.adapter.require_binding

    def without_test_hooks(self):
        return FakeHarness(FakeAdapter(test_hooks=False, require_binding=self.adapter.require_binding), self.default_tenant)


_ENGINE_TOPS = frozenset({"frappe", "erpnext", "hrms"})
_LOADER_SPEC = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*:[A-Za-z_][A-Za-z0-9_]*", re.ASCII)


def refuse_engine_module(spec: str) -> tuple[str, str]:
    """Check a 'module:factory' loader spec before it is imported (QA-022 / QA-032, ADR-0080 point 3).

    Shared by every loader that carries the '# engine-import-check: validated-loader' marker. Raises ValueError for a
    spec that is not exactly 'dotted.module:factory' (ASCII identifiers) and for any module with a dotted segment named
    frappe, erpnext or hrms (any letter case), so the engine is never imported in-process by services/ or connectors/.
    Returns (module, factory) for a good spec."""
    if not isinstance(spec, str) or not _LOADER_SPEC.fullmatch(spec):
        raise ValueError("the loader spec must be 'module:factory'")
    module, _, name = spec.partition(":")
    if any(seg.lower() in _ENGINE_TOPS for seg in module.split(".")):
        raise ValueError("the loader spec names a module that must not be imported here (ADR-0080)")
    return module, name


class EngineLoaded(ValueError):
    """An engine module is loaded in-process (QA-032, ADR-0080 point 3); callers catch exactly this."""


def refuse_loaded_engine() -> None:
    """Fail closed when an engine module is in sys.modules after an adapter import (QA-032, Q-795 default, ADR-0080
    point 3): an allowed module that loads the engine in-process would run services code inside the engine process.
    This detects the load; it does not stop the adapter package's top-level code from having run. Loaders call it after
    the import, after the factory lookup and again after the factory returns. Raises EngineLoaded."""
    loaded = sorted(n for n in list(sys.modules) if n.split(".")[0].lower() in _ENGINE_TOPS)
    if loaded:
        raise EngineLoaded("the adapter loaded an engine module in-process, which is refused (ADR-0080)")


def make_harness() -> AdapterHarness:
    """The fake, or the adapter named by ADAPTER_HARNESS=module:factory (a zero-argument callable)."""
    spec = os.environ.get("ADAPTER_HARNESS")
    if not spec:
        return FakeHarness()
    module, name = refuse_engine_module(spec)
    imported = importlib.import_module(module)  # engine-import-check: validated-loader operator-set ADAPTER_HARNESS spec, shape and engine names refused by refuse_engine_module
    refuse_loaded_engine()
    factory = getattr(imported, name)
    refuse_loaded_engine()  # a lazy module __getattr__ may load the engine during the lookup (Sam #523 review 4 Medium 1)
    harness = factory()
    refuse_loaded_engine()  # the factory may load the engine too (lbl #523)
    return harness


__all__ = ["AdapterHarness", "EngineLoaded", "FakeHarness", "HooksDisabled", "make_harness", "refuse_engine_module",
           "refuse_loaded_engine"]
