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
from typing import Any, Callable, Sequence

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

    # --- since 0.5.0: asked only of an adapter that lists artifact schema 0.5.0 (ADP-C-080, 083, 085 and 089; 5.6.6, 5.9, 9.4
    # item 8), so a harness that predates it stays as it is. All of them are for test builds.
    def use_mapping(self, mapping: dict, revision: int = 0) -> None:
        """The engine mapping (contracts/engine-mapping.md) that fits this Blueprint revision and each later one, until a later
        one is given its own. Given before the artifact that leads to the revision is planned."""
        raise NotImplementedError

    def right_probe(self, role_id: str, entity_id: str, tenant_id: str | None = None) -> dict | None:
        """What a role reaches on the records of an entity, read on the site itself and not through the gateway: {"actions" (sorted),
        "closed" (field -> 1 read-only, 2 hidden), "scope" (as in the Blueprint)}, or None when it reaches nothing."""
        raise NotImplementedError

    def open_document(self, kind: str, document_id: str, status: str, hours: Sequence[dict] | None = (), tenant_id: str | None = None) -> None:
        """Somebody opens a document on the site, or brings it into another status. kind: work_order, timesheet, task, opportunity
        or send; hours: those of a timesheet, {"billable", "invoice"} each, with the status of the invoice that the hour is on
        (draft, submitted or cancelled) or None without one; None in place of the hours: the adapter cannot read them.
        `document_id` is an id of the case."""
        raise NotImplementedError

    def kept_record(self, audit_id: str) -> dict | None:
        """The adapter's own record of the documents that a run counted in `keptDocuments`: {"operationId", "documents": {module:
        [document_id, ...]}}, with the ids of `open_document`; None when the run left no record."""
        raise NotImplementedError

    def add_job(self, module: str, job_id: str, after_seconds: int | None = None, tenant_id: str | None = None) -> None:
        """A job that the adapter runs for a module: due after so many seconds of the adapter's clock, or, with None, already
        waiting in the queue."""
        raise NotImplementedError

    def run_jobs(self, tenant_id: str | None = None) -> None:
        """The worker of the site comes by once: it starts what is due and works the queue off."""
        raise NotImplementedError

    def jobs(self, tenant_id: str | None = None) -> dict[str, str]:
        """The view of the jobs of a site: job_id -> scheduled, queued, done (it had its effect) or ended (without effect)."""
        raise NotImplementedError

    def lose_member(self, member_ref: str, tenant_id: str | None = None) -> None:
        """The adapter's own record loses a member. The shadow user stays on the site as it is, so an active one can still act."""
        raise NotImplementedError

    def lost_accounts(self, tenant_id: str | None = None) -> list[dict]:
        """The lines that the adapter wrote to its own log about such accounts of a tenant, oldest first: {"auditId" of the call,
        "tenant", "site" (an opaque id), "accounts" (how many it switched off)}."""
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

    def use_mapping(self, mapping, revision=0):
        self.adapter.use_mapping(mapping, revision)

    def right_probe(self, role_id, entity_id, tenant_id=None):
        return self.adapter.right_probe(tenant_id or self.default_tenant, role_id, entity_id)

    def open_document(self, kind, document_id, status, hours=(), tenant_id=None):
        self.adapter.open_document(tenant_id or self.default_tenant, kind, document_id, status, hours)

    def kept_record(self, audit_id):
        return self.adapter.kept_record(audit_id)

    def add_job(self, module, job_id, after_seconds=None, tenant_id=None):
        self.adapter.add_job(tenant_id or self.default_tenant, module, job_id, after_seconds)

    def run_jobs(self, tenant_id=None):
        self.adapter.run_jobs(tenant_id or self.default_tenant)

    def jobs(self, tenant_id=None):
        return self.adapter.jobs(tenant_id or self.default_tenant)

    def lose_member(self, member_ref, tenant_id=None):
        self.adapter.lose_member(tenant_id or self.default_tenant, member_ref)

    def lost_accounts(self, tenant_id=None):
        return self.adapter.lost_accounts(tenant_id or self.default_tenant)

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
