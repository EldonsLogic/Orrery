"""PLT-028 slices 1, 2a and 2b-1 to 2b-4: the gateway local audit spool (docs/specs/gateway-audit-spool.md 2.3).

Standalone: not wired into `gateway.edge`; the PLT-024 audit sink and its refusals are unchanged. Before it is wired
(README.md has the detail of each): a real store passed to `start` (1); Q-910 and Q-911; the calls that conditions 3
to 8 and 10 name; the WAL size against the `preauth` cap (9); TX5, TX10, TX11, recovery step 7 and the other parts of condition 11;
the file cap after pruning (12); and the spec owner's answers on one tenant filling the buffer (13), an ordinary record
over 4,096 bytes (14) and the volume floor of TX9 (15).
"""
from .compare import LocalSnapshot, StoreCheckpoint, compare_snapshot
from .crypto import KeyProvider, KeyRing, KeyUnavailable, canonical_body, chain_next, lp, open_row_mac
from .recovery import VerifyResult, recompute_usage, verify_file
from .errors import (
    AdmissionRefused,
    BodyTooLarge,
    EpochFenced,
    RecordRefused,
    SpoolCorrupt,
    SpoolError,
    SpoolFailedClosed,
    SpoolFull,
    SpoolLocked,
    SpoolNotServing,
    SpoolStartRefused,
    SqliteTooOld,
    check_sqlite_version,
)
from .spool import SpoolFile
from .store import AuditStore
from .writes import rotate_keys

__all__ = [
    "AdmissionRefused", "AuditStore",
    "BodyTooLarge", "EpochFenced", "KeyProvider", "KeyRing", "KeyUnavailable", "LocalSnapshot", "RecordRefused",
    "SpoolCorrupt", "SpoolError", "SpoolFailedClosed", "SpoolFile", "SpoolFull", "SpoolLocked", "SpoolNotServing",
    "SpoolStartRefused", "SqliteTooOld", "StoreCheckpoint", "VerifyResult", "canonical_body", "chain_next", "check_sqlite_version",
    "compare_snapshot", "lp", "open_row_mac", "recompute_usage", "rotate_keys", "verify_file",
]
