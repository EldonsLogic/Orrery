"""Ports of tenant upgrade scheduling. Real implementations come with CMP-047 (registry rows and the pin mover,
which is the `check_upgrade` caller) and CMP-054 (SEC-008 AuditStore, versioned pack store, step-up
verification); `fakes.py` holds
in-memory stand-ins for tests. `AuditStore` is the packpublish port, reused as it is; `TrustedSigners` adds one
read to the port of the same name there."""
from __future__ import annotations

from typing import Optional, Protocol

from packpublish import ports as packpublish_ports


class TrustedSigners(packpublish_ports.TrustedSigners, Protocol):
    def former_accountant(self, market: str, signer_id: str) -> Optional[str]:
        """The moment (`YYYY-MM-DDTHH:MM:SSZ`) from which this person is no longer an accountant of `market`, from the
        dated list of former accountants in the signed trust file (ADR-0152, question B). When the list gives only a day:
        the start of that day in the market. Anything but a real day and hour in the digits 0 to 9 counts as no answer.
        None for a person who is not on that list for this market, whose end is still to come, or whose access was
        withdrawn (fraud, a stolen passkey), also when both lists name them. Raise when a list cannot be read. An
        implementation without this read gives nothing: its former accountants are refused."""


class UpgradeStore(Protocol):
    def get_schedule(self, schedule_id: str) -> Optional[dict]: ...
    def last_completed(self, country: str, cohort: str) -> Optional[dict]:
        """The market's newest schedule (by creation) that is `completed` now and names `cohort`, or None. One that was
        rolled back, or whose roll-back runs, is not completed."""
    def stopped_after(self, schedule_id: str) -> bool:
        """True when a person stopped another schedule of the same market and `contentDigest` at or after the creation of
        this one: its roll-back is approved, running or ended, or it is held with `staff`. The time of the stop counts
        (`stoppedAt`, written by the scheduler with the stop; for a roll-back never earlier than the creation of a
        schedule that had completed by then), not when that schedule was created; a stop without a time counts as
        later. This completed schedule then no longer gives that content to a new company."""
    def ever_completed(self, country: str) -> bool:
        """Whether any schedule of the market was ever `completed`, also one that was rolled back later. Only the very
        first version of a market may be tested by first pins (ADR-0152, question A). The store notes it in the
        `put_schedule` that writes `completed` and never takes it back. Raise when it cannot be told."""
    def get_request(self, request_id: str) -> Optional[tuple]:
        """(fingerprint, result) of an earlier request id, or None."""
    def open_schedule(self, country: str) -> Optional[str]:
        """The id of the market's open schedule (state scheduled, held or rolling_back), or None."""
    def put_schedule(self, schedule_id: str, expected_seq: int, schedule: dict,
                     request_id: str, fingerprint: str, result: dict) -> None:
        """Atomic compare-and-set on the schedule's `seq` (0 for a new schedule); stores the request with it.
        A real store (CMP-054) writes `rolled_back` only when, in the same transaction, no pin of the market is on the
        schedule's content but those of tenants named in the schedule: the scheduler's own look (`companies_on`) comes
        before the write, and a first pin can land in between.
        Raise on a conflict, a reused request id, or a write that would leave two open schedules for one market
        (checked inside the same atomic write)."""


class IndexSource(Protocol):
    def latest_index(self, country: str) -> Optional[bytes]:
        """Payload bytes of the newest verified country index, or None."""


class Registry(Protocol):
    def cohort_rows(self, country: str, cohort: str) -> list:
        """The tenant registry rows (`country_pack_registry_row`) of one market and cohort. Read only: the cohort
        is the registry's, never the caller's (CMP39-T49)."""

    def companies_on(self, country: str, version: str, content_digest: str) -> list:
        """The ids of every company of the market whose pin is exactly this signed content now, in any cohort and
        whatever put it there. Raise when a row or pin cannot be read or is not valid: a roll-back ends on this."""

    def first_pins(self, country: str, version: str, content_digest: str, publish_id: str,
                   approval: dict) -> Optional[dict]:
        """{company: `changedAt`} of every company of the market whose current pin is the first signed one it ever had,
        written by the registry itself for exactly this version, content, publish and `approval` (`accountantBoundary`,
        which names the schedule). None when a company of the market ever had another signed version or content: this is
        then not the market's first version. Read only, from the registry's own pins and their history. Raise when a
        row, a pin or a history cannot be read or do not fit together."""


class StepUpVerifier(Protocol):
    def verify(self, ref: str, subject: str) -> Optional[str]:
        """The verified authTime (`YYYY-MM-DDTHH:MM:SSZ`) of the step-up `ref`, read from the identity service, when
        that step-up belongs to `subject`; None when the ref is unknown or belongs to someone else. The caller's own
        `authTime` is never trusted."""

    def consume(self, ref: str, subject: str, statement: str) -> bool:
        """Bind the step-up `ref` to `statement` (a digest of the exact schedule it approves, or of one release or roll-back) and spend it: True the
        first time, and again for the same `statement` (a retry after a lost write); False when `ref` was already spent on a different
        statement, is unknown or belongs to someone else. Atomic.

        The statement must be bound when the step-up is issued: the real verifier puts the statement digest into
        the step-up challenge the accountant signs, and `consume` refuses any statement other than the one the
        accountant attested to. Without that, whoever holds a fresh unspent step-up ref could spend it on any
        target or windows (first use wins), because the scheduler computes the digest itself."""

    def spent_on(self, ref: str, subject: str) -> Optional[str]:
        """The statement `subject`'s step-up `ref` was spent on, or None (unspent, unknown or someone else's). Read
        only: it never spends. It also answers for a person who is no longer a founder or an accountant: another
        founder can approve a running roll-back again only then (Q-947). The roll-back approval check rests on it (`approval.py`, CMP-047). The answer must stay
        readable until the schedule has ended: if a spent step-up is deleted or expires, the running roll-back is
        refused `PU-013` for good and its market stays blocked. The accountant's step-up of a completed schedule
        must stay readable longer, until a newer schedule of the market has completed: a company's first version
        rests on it (`firstpins.py`)."""


class PinMover(Protocol):
    """The registry's own pin writer (CMP-047). It re-runs the ADR-0071 item 2 checks live, writes its own audit
    entry first and is idempotent on `request_id`."""

    def current_version(self, tenant_id: str, country: str) -> Optional[str]:
        """The version of the tenant's current pin, read live from the registry, or None."""

    def check_upgrade(self, request_id: str, *, tenant_id: str, country: str, target_version: str,
                      content_digest: str, publish_id: str, schedule_ref: str, actor: dict, approval: dict,
                      expected_version: str) -> dict:
        """`approval` is the pin's `accountantBoundary` ({kind, ref, scheduleRef}). The pin moves only when it is
        still on `expected_version` (the version the scheduler recorded, compare-and-set in the same write). Returns {"status": "moved" |
        "current", "fromVersion", "pinSeq", "auditId"}, or {"status": "refused", "code", "permanent"}: the pin did not
        move, and `permanent` says that the same call can never pass. A raise or any other answer means that the
        outcome is unknown. It refuses a `target_version` lower than the tenant's current pin (never a downgrade);
        the scheduler also holds with `tenant_ahead` before asking."""

    def cancel_upgrade(self, request_id: str, *, tenant_id: str, country: str, target_version: str,
                       content_digest: str, publish_id: str, schedule_ref: str, actor: dict, approval: dict,
                       expected_version: str) -> dict:
        """Settle one forward request whose answer was lost: the same id and arguments as its `check_upgrade`.
        Returns {"status": "landed"} when that request moved the pin, or {"status": "cancelled"} when it did not and
        from now on never can. A raise or any other answer settles nothing; the call can be repeated."""

    def rollback(self, request_id: str, *, tenant_id: str, country: str, to_version: str, expected_version: str,
                 schedule_ref: str, approval: dict, actor: dict) -> dict:
        """`approval` is the pin's `founderRollback`. Moves the pin to `to_version` only when it is on
        `expected_version` (so a newer move is never undone). It refuses a `to_version` that is withdrawn or below
        the floor of the published index, as its own check; the scheduler checks the same before each roll-back
        move and never asks for one that is not allowed. Returns {"status": "moved" | "current", "pinSeq",
        "auditId"}, "current" when the pin is already on `to_version`; otherwise as `check_upgrade`."""


class StoreConflict(Exception):
    """A `PinStore` compare-and-set lost (the expected seq moved, or the request id is taken): nothing was written.
    Any other exception from a put means the outcome is unknown."""


class ScheduleReader(Protocol):
    """The read side of `UpgradeStore` that `PinRegistry` gets: the committed schedule, never a cached copy."""

    def get_schedule(self, schedule_id: str) -> Optional[dict]: ...
    def last_completed(self, country: str, cohort: str) -> Optional[dict]: ...
    def stopped_after(self, schedule_id: str) -> bool: ...
    def open_schedule(self, country: str) -> Optional[str]: ...


class PackFiles(Protocol):
    """The published packs in the pack store (CMP-054)."""

    def files(self, country: str, content_digest: str) -> Optional[dict]:
        """The exact stored files (path -> bytes) of the version with this content, also of a withdrawn one, or None.
        Live from the store, never a cache (Q-654). The registry computes the digest again and trusts nothing else."""

    def get_record(self, publish_id: str) -> Optional[dict]:
        """The publish record (`country_pack_version`) with this id, also of a withdrawn version, or None: the payload of
        its signed envelope, only after the envelope was verified. Only `changeKind` says that a version was urgent."""


class CompanySettings(Protocol):
    """A company's own locale settings (`company_overrides`) against a pack."""

    def accepted(self, tenant_id: str, country: str, pack: dict) -> bool:
        """True only when the company's settings, read now, pass the loader's override rules for this `pack.json`
        (ADR-0071 3.2: the existing merge in `components/compliance/country_pack`, the partner's lane, CMP-044).
        False only when a setting is locked or not allowed there: on a roll-back that answer is final for the company
        (Q-980). Raise when either cannot be read."""


class RepoPacks(Protocol):
    def pack(self, country: str, version: str) -> Optional[dict]:
        """The `pack.json` of exactly this version among the draft packs that ship with the code, or None
        (`repopacks.RepoPackDir`)."""


class IndexHistory(Protocol):
    """Verified country indexes (CMP-047 `PinRegistry`)."""

    def latest_index(self, country: str) -> Optional[bytes]:
        """Payload bytes of the newest verified index, or None."""

    def index_at(self, country: str, index_seq: int) -> Optional[bytes]:
        """Payload bytes of the verified index at `index_seq`, or None."""


class PinStore(Protocol):
    """The tenant registry's rows, current pins, floors and pin request ids (CMP-047). Every put is an atomic
    compare-and-set; raise `StoreConflict` on a conflict and only then."""

    def get_row(self, tenant_id: str, country: str) -> Optional[dict]: ...
    def list_rows(self, country: str) -> list: ...
    def get_pin(self, tenant_id: str, country: str) -> Optional[dict]: ...
    def pin_history(self, tenant_id: str, country: str) -> list:
        """Every pin record `commit_pin` has written for the tenant and market, oldest first, the last one too; [] when
        there is none. A record is added in the pin's own write and never changed or removed, also when a draft is taken
        off, so the last one is what `get_pin` returns. It is the only proof of which versions a company has had, and
        since when (`changedAt`). Raise when it cannot be read in full."""

    def get_floor(self, country: str, key_env: str) -> Optional[dict]: ...
    def get_request(self, request_id: str) -> Optional[tuple]:
        """(fingerprint, result) of a committed pin move, or None."""

    def commit_pin(self, tenant_id: str, country: str, expected_row_seq: int, row: dict, pin: dict,
                   request_id: str, fingerprint: str, result: dict, approval_use: Optional[str] = None,
                   schedule_move: Optional[tuple] = None, event: Optional[dict] = None,
                   leaves: Optional[str] = None) -> None:
        """Write the new pin, the row (its `pinSeq` and `rowSeq`), the request, its `schedule_move` ((key, record),
        replacing an earlier record of that key), the `event` for the company's own event stream (an outbox row) and,
        for a roll-back, its `approval_use` in one atomic write, only when the row's `rowSeq` still equals
        `expected_row_seq` and the request id and the approval use are new.
        The caller's last look at other records comes just before this write, and `rowSeq` does not cover them. So a real
        store (CMP-054) must check these in the same transaction and raise `StoreConflict` when one no longer holds:
        for every signed pin, that the newest index and the floor still allow its version and content (a withdrawal or a
        raised floor of the same moment); for a forward move and a scheduled roll-back, that the schedule is still in the
        state the caller read (a hold or a stop of the same moment);
        for a first pin, that its schedule (`approval.scheduleRef`) is as the caller read it and `stopped_after` is
        False; for a repo pin, that the company has no production row in any market and is not on the open schedule's
        list. `leaves` is given for a roll-back without a schedule: the version the company leaves. The store then asks
        `approval.open_schedule_refusal` for the market's open schedule in the same transaction, and raises
        `StoreConflict` on any code. It must take the same lock as the write that opens or changes a schedule of the
        market, so that neither of two at the same moment misses the other."""

    def put_request(self, request_id: str, fingerprint: str, result: dict) -> None:
        """Store the result of a request that writes no pin (a cancelled one). Raises `StoreConflict` when this id
        already has a result. It takes the id under the same uniqueness as `commit_pin`, so of a cancel and a late
        pin write with one id exactly one is ever stored."""

    def approval_used(self, approval_use: str) -> bool:
        """True when a committed roll-back stored this `approval_use`."""

    def schedule_move(self, key: str) -> Optional[dict]:
        """The record last committed under `key`, or None: a schedule's forward move of one tenant and market
        (`pinregistry.schedule_move_key`: both versions, the content, the `pinSeq` it wrote and the one it replaced),
        or the move a tenant stands on again after a roll-back (`pinregistry.pin_origin_key`). Written only by
        `commit_pin`, so nobody who can only write schedules can change it."""

    def put_row(self, tenant_id: str, country: str, expected_row_seq: int, row: dict,
                event: Optional[dict] = None) -> None:
        """0 for a first row. The `event` for the company's own stream is written with the row or not at all. For a
        production row a real store (CMP-054) must check in the same transaction that no other row of the company names a
        repo pin, else `StoreConflict`. A row without `pinSeq` names no pin: the store keeps the last pin record of the
        tenant and market, and `get_pin` still returns it."""

    def put_floor(self, country: str, key_env: str, expected_floor_seq: int, floor: dict) -> None:
        """0 for a first floor."""
