"""ERP-046: the refusing conformance harness for ADP-C-075 run (2) (contracts/engine-adapter.md ADP-C-075, 15.1).

Run (2) selects only the ADP-C-075 cases against a build that refuses pre-binding artifacts on production sites:

    PYTHONPATH=services/blueprint:apps/engine/change_engine \
    ADAPTER_HARNESS=change_engine.tests.erp_046_harness:make_refusing_harness \
    python3 -m pytest services/blueprint/tests/adapter -k adp_c_075

Its `without_test_hooks()` instance is built in the production configuration except the store backend: offline there
is no tenant MariaDB (ADR-0041), so each tenant gets the durable, tenant-bound stand-in below, which declares itself
production grade (the pattern of test_erp_026_review_fixes._FakeDurable). Test code only; never used by the adapter.
"""
from __future__ import annotations

from change_engine.adapter.engine import ChangeEngineAdapter
from change_engine.adapter.harness import ChangeEngineHarness
from change_engine.adapter.storage import SQLiteAdapterStore


class DurableStandIn(SQLiteAdapterStore):
    """In-memory SQLite that passes the production store guard: tenant-bound, marked durable and production grade."""

    production_grade = True

    def __init__(self, tenant_id: str) -> None:
        super().__init__(":memory:", tenant_id=tenant_id)
        self.volatile = False


def make_refusing_harness() -> ChangeEngineHarness:
    """A test build with the ADP-C-075 refusal on by default (no switch passed, so run (2) tests the default); its
    no-hooks instance uses the production configuration."""
    return ChangeEngineHarness(ChangeEngineAdapter(test_hooks=True), production_store=DurableStandIn)
