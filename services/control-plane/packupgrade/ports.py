"""Ports of tenant upgrade scheduling. Real implementations come with CMP-047 (registry rows and the pin mover,
which is the `check_upgrade` caller) and CMP-054 (SEC-008 AuditStore, versioned pack store); `fakes.py` holds
in-memory stand-ins for tests. `TrustedSigners` and `AuditStore` are the packpublish ports, reused as they are."""
from __future__ import annotations

from typing import Optional, Protocol


class UpgradeStore(Protocol):
    def get_schedule(self, schedule_id: str) -> Optional[dict]: ...
    def get_request(self, request_id: str) -> Optional[tuple]:
        """(fingerprint, result) of an earlier request id, or None."""
    def open_schedule(self, country: str) -> Optional[str]:
        """The id of the market's open schedule (state scheduled, held or rolling_back), or None."""
    def put_schedule(self, schedule_id: str, expected_seq: int, schedule: dict,
                     request_id: str, fingerprint: str, result: dict) -> None:
        """Atomic compare-and-set on the schedule's `seq` (0 for a new schedule); stores the request with it.
        Raise on a conflict, a reused request id, or a write that would leave two open schedules for one market
        (checked inside the same atomic write)."""


class IndexSource(Protocol):
    def latest_index(self, country: str) -> Optional[bytes]:
        """Payload bytes of the newest verified country index, or None."""


class Registry(Protocol):
    def cohort_rows(self, country: str, cohort: str) -> list:
        """The tenant registry rows (`country_pack_registry_row`) of one market and cohort. Read only: the cohort
        is the registry's, never the caller's (CMP39-T49)."""


class PinMover(Protocol):
    """The registry's own pin writer (CMP-047). It re-runs the ADR-0071 item 2 checks live, writes its own audit
    entry first and is idempotent on `request_id`."""

    def current_version(self, tenant_id: str, country: str) -> Optional[str]:
        """The version of the tenant's current pin, read live from the registry, or None."""

    def check_upgrade(self, request_id: str, *, tenant_id: str, country: str, target_version: str,
                      content_digest: str, publish_id: str, schedule_ref: str, actor: dict, approval: dict) -> dict:
        """`approval` is the pin's `accountantBoundary` ({kind, ref, scheduleRef}). Returns {"status": "moved" |
        "current", "fromVersion", "pinSeq", "auditId"}; raise or any other status is a refusal. A refusal must mean
        the pin did not move."""

    def rollback(self, request_id: str, *, tenant_id: str, country: str, to_version: str, expected_version: str,
                 schedule_ref: str, approval: dict, actor: dict) -> dict:
        """`approval` is the pin's `founderRollback`. Moves the pin to `to_version` only when it is on
        `expected_version` (so a newer move is never undone). It need not check that `to_version` is still
        allowed: the scheduler checks the published index (present, not withdrawn, at or above the floor) before
        each roll-back move and never asks for one that is not. Returns {"status": "moved" | "current", "pinSeq",
        "auditId"}, "current" when the pin is already on `to_version`; raise or any other status is a refusal."""
