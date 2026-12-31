"""PLT-028 slices 1 to 6: the gateway local audit spool (docs/specs/gateway-audit-spool.md 2.3).

Standalone: not wired into `gateway.edge`; the PLT-024 audit sink and its refusals are unchanged. Before it is wired
(README.md has the detail of each): a real store passed to `start` (1); the founders' words still open on Q-910 and
Q-911 (2) and on the file cap after pruning (12), all three built; the calls that conditions 3 to 8 and 10 name; the
WAL size against the `preauth` cap (9); the parts of condition 11 still not built; the spec owner's answers on one tenant filling the buffer (13), an ordinary record over
4,096 bytes (14) and the volume floor of TX9 (15); the operator and platform stream of `reconcile_missing` (16);
the ids that the spool issues (17); and the callers of the read calls, `apply_ack`, `fail_closed` and `truncate_wal`
(18).
"""
from .compare import LocalSnapshot, StoreCheckpoint, compare_snapshot
from .crypto import KeyProvider, KeyRing, KeyUnavailable, canonical_body, chain_next, lp, open_row_mac
from .recovery import VerifyResult, recompute_usage, verify_file
from .errors import (
    AdmissionRefused,
    BodyTooLarge,
    EpochFenced,
    MainFileUnseen,
    RecordRefused,
    SpoolCorrupt,
    SpoolError,
    SpoolFailedClosed,
    SpoolFull,
    SpoolLocked,
    SpoolNotServing,
    SpoolStartRefused,
    SqliteTooOld,
    StartInterrupted,
    check_sqlite_version,
)
from .ledger import AuditIdsExhausted
from .prune import AckReceipt
from .reads import SpoolRecord
from .reconcile import PlatformOperator
from .signin import SigninMark
from .spool import SpoolFile
from .store import AuditStore, StoreOpenIntent
from .writes import rotate_keys

__all__ = [
    "AckReceipt", "AdmissionRefused", "AuditIdsExhausted", "AuditStore",
    "BodyTooLarge", "EpochFenced", "KeyProvider", "KeyRing", "KeyUnavailable", "LocalSnapshot", "MainFileUnseen",
    "PlatformOperator", "RecordRefused", "SigninMark",
    "SpoolCorrupt", "SpoolError", "SpoolFailedClosed", "SpoolFile", "SpoolFull", "SpoolLocked", "SpoolNotServing",
    "SpoolRecord", "SpoolStartRefused", "SqliteTooOld", "StartInterrupted", "StoreCheckpoint", "StoreOpenIntent", "VerifyResult",
    "canonical_body", "chain_next", "check_sqlite_version",
    "compare_snapshot", "lp", "open_row_mac", "recompute_usage", "rotate_keys", "verify_file",
]
