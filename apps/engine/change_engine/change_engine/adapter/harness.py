"""Conformance harness entrypoint for ChangeEngineAdapter (BPL-012 / contracts/engine-adapter.md section 15.1)."""
from __future__ import annotations

from typing import Any, Callable

from change_engine.adapter.contracts_support import validate_context
from change_engine.adapter.engine import ChangeEngineAdapter, HooksDisabled
from change_engine.adapter.frappe_backend import FrappeRuntimeBackend, FrappeSiteResolver
from change_engine.adapter.simulated_frappe import SimulatedFrappeRuntime
from change_engine.adapter.store_api import AdapterStore

try:
    from adapter.harness import AdapterHarness as _BaseHarness
except ImportError:  # pragma: no cover - standalone apps/engine runtime without services/blueprint on sys.path
    class _BaseHarness:  # type: ignore[no-redef]
        pass


class ChangeEngineHarness(_BaseHarness):
    """AdapterHarness subclass exposing ChangeEngineAdapter for ADAPTER_HARNESS=change_engine.adapter.harness:make_harness."""

    def __init__(
        self,
        adapter: ChangeEngineAdapter | None = None,
        default_tenant: str = "t_alpha",
        db_path: str = ":memory:",
        production_store: Callable[[str], AdapterStore] | None = None,
    ) -> None:
        self.db_path = db_path
        self.adapter = adapter or ChangeEngineAdapter(test_hooks=True, db_path=db_path)
        self.default_tenant = default_tenant
        # tenant id -> a durable, tenant-bound store (ADR-0041): what without_test_hooks() builds production on
        self.production_store = production_store

    def requires_binding(self) -> bool:
        """ADP-C-075 (15.1): whether this adapter refuses pre-binding artifacts on production; its own flag."""
        return self.adapter.require_binding

    def member_rules(self) -> bool:
        """15.1: this adapter follows the member rules of contract 5.9 (ADP-C-082 and ADP-C-084), so they run on it."""
        return True

    def call(self, operation: str, context: dict[str, Any], input: dict[str, Any]) -> dict[str, Any]:  # noqa: A002
        return self.adapter.call(operation, context, input)

    def fault(
        self,
        stage: str,
        step_seq: int | None = None,
        post_condition_id: str | None = None,
        during_compensation: bool = False,
    ) -> None:
        self.adapter.fault(stage, step_seq, post_condition_id, during_compensation)

    def data_probe(self, pointer: str, value: Any = None, tenant_id: str | None = None) -> Any:
        return self.adapter.data_probe(tenant_id or self.default_tenant, pointer, value)

    def auth_probe(self, member_ref: str, tenant_id: str | None = None) -> dict[str, Any]:
        return self.adapter.auth_probe(tenant_id or self.default_tenant, member_ref)

    def action_probe(self, member_ref: str, tenant_id: str | None = None) -> dict[str, Any]:
        return self.adapter.action_probe(tenant_id or self.default_tenant, member_ref)

    def events(self) -> list[dict[str, Any]]:
        return self.adapter.events()

    def reset(self) -> None:
        self.adapter.reset()

    def on_lock_held(self, callback: Callable[[], None]) -> None:
        self.adapter.on_lock_held(callback)

    def advance_time(self, seconds: int) -> None:
        self.adapter.advance_time(seconds)

    def set_site_state(self, tenant_id: str, state: str) -> None:
        self.adapter.set_site_state(tenant_id, state)

    def audit_log(self) -> list[dict[str, Any]]:
        return self.adapter.audit_log()

    def dropped_data(self) -> list[str]:
        return self.adapter.dropped_data()

    def plan_evidence(self, evidence_ref: str, tenant_id: str | None = None) -> list[str]:
        return self.adapter.plan_evidence(tenant_id or self.default_tenant, evidence_ref)

    def execution_journal(self) -> list[dict[str, Any]]:
        return self.adapter.execution_journal()

    def without_test_hooks(self) -> "ChangeEngineHarness":
        """ADP-C-069 and ADP-C-075 run (2): a fresh instance without test hooks, so the pre-binding refusal is on and
        cannot be switched off. With `production_store` it is the production configuration: environment
        "production" and one tenant-bound store per tenant (ADR-0041). Without one (the zero-argument factories:
        offline there is no tenant MariaDB) it is environment "test": the same refusal, not the production store
        rules, so run (2) uses a harness that has one (tests/erp_046_harness.py)."""
        backend = self.adapter.frappe_backend
        if self.production_store is None:
            return ChangeEngineHarness(
                ChangeEngineAdapter(test_hooks=False, environment="test", db_path=self.db_path, frappe_backend=backend),
                default_tenant=self.default_tenant,
                db_path=self.db_path,
            )
        store = self.production_store
        return _PerTenantHarness(
            lambda tenant: ChangeEngineAdapter(environment="production", store=store(tenant), frappe_backend=backend),
            self.default_tenant,
            store,
        )


class _PerTenantHarness(ChangeEngineHarness):
    """Production runs one adapter per tenant database (ADR-0041): a call goes to its context tenant's adapter, built
    on first use; platform calls go to the default tenant's."""

    def __init__(self, build: Callable[[str], ChangeEngineAdapter], default_tenant: str, production_store: Any) -> None:
        self._build, self._adapters = build, {}
        self.default_tenant, self.db_path, self.production_store = default_tenant, ":memory:", production_store

    def adapter_for(self, tenant: str) -> ChangeEngineAdapter:
        if tenant not in self._adapters:
            self._adapters[tenant] = self._build(tenant)
        return self._adapters[tenant]

    @property
    def adapter(self) -> ChangeEngineAdapter:  # type: ignore[override]
        return self.adapter_for(self.default_tenant)

    def call(self, operation: str, context: dict[str, Any], input: dict[str, Any]) -> dict[str, Any]:  # noqa: A002
        tenant = context.get("tenantId") if isinstance(context, dict) else None
        # a context that fails validation goes to the default tenant's adapter, which refuses it: no store or adapter is
        # ever built for an unvalidated tenant id (RULES 42 L1 on ERP-046)
        valid = isinstance(tenant, str) and tenant != "platform" and not validate_context(context)
        return self.adapter_for(tenant if valid else self.default_tenant).call(operation, context, input)

    def events(self) -> list[dict[str, Any]]:
        return [e for a in self._adapters.values() for e in a.events()]

    def audit_log(self) -> list[dict[str, Any]]:
        return [r for a in self._adapters.values() for r in a.audit_log()]


def make_old_sample_adapter(**kwargs: Any) -> ChangeEngineAdapter:
    """A test build with the pre-binding refusal (ADP-C-075) switched off, by name. For tests only: the refusal is on in
    every build by default (ERP-046); this is for a test that applies a pre-binding sample (schema 0.1.0 or 0.2.0) to a
    production site and is not about the refusal. Test hooks are on, so it is refused in a production environment."""
    return ChangeEngineAdapter(test_hooks=True, require_binding=False, **kwargs)


def make_harness() -> ChangeEngineHarness:
    """Factory referenced by ADAPTER_HARNESS=change_engine.adapter.harness:make_harness. ADP-C-075 run (1): the whole
    shared suite, whose setup applies 0.1.0 samples to production sites, against a test build with the refusal off, so
    requires_binding() is False. Its without_test_hooks() instance refuses."""
    return ChangeEngineHarness(make_old_sample_adapter())


def make_frappe_adapter(
    *,
    simulated: bool = False,
    db_path: str = ":memory:",
    site_resolver: FrappeSiteResolver | None = None,
    frappe_factory: Callable[[], Any] | None = None,
    auto_create_sites: bool = False,
    sites_path: str | None = None,
    test_hooks: bool = False,
    offline_ddl_simulator: bool | None = None,
    require_binding: bool = True,
) -> ChangeEngineAdapter:
    """Create a ChangeEngineAdapter wired to FrappeRuntimeBackend (fails closed unless simulated=True or frappe_factory is set)."""
    if frappe_factory is None and simulated:
        sim = SimulatedFrappeRuntime()
        frappe_factory = lambda: sim  # noqa: E731
        auto_create_sites = True
    backend = FrappeRuntimeBackend(
        site_resolver=site_resolver,
        frappe_factory=frappe_factory,
        auto_create_sites=auto_create_sites,
        sites_path=sites_path,
        # Only the simulated runtime is offline; a caller-supplied factory must opt in explicitly.
        offline_ddl_simulator=simulated if offline_ddl_simulator is None else offline_ddl_simulator,
    )
    # require_binding=False is refused by the adapter unless test_hooks is True (ADP-C-069, ADP-C-075)
    return ChangeEngineAdapter(test_hooks=test_hooks, db_path=db_path, frappe_backend=backend, require_binding=require_binding)


def make_frappe_harness(*, simulated: bool = True, db_path: str = ":memory:") -> ChangeEngineHarness:
    """Factory referenced by ADAPTER_HARNESS=change_engine.adapter.harness:make_frappe_harness. ADP-C-075 run (1), like
    make_harness: a test build with the refusal off by name, so requires_binding() is False."""
    adapter = make_frappe_adapter(simulated=simulated, db_path=db_path, test_hooks=True, require_binding=False)
    return ChangeEngineHarness(adapter=adapter, db_path=db_path)


__all__ = [
    "ChangeEngineHarness",
    "HooksDisabled",
    "make_frappe_adapter",
    "make_frappe_harness",
    "make_harness",
    "make_old_sample_adapter",
]
