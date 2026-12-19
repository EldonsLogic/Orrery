"""PLT-028 slices 1, 2a and 2b-1: the gateway local audit spool (docs/specs/gateway-audit-spool.md, revision 2.3).

Standalone: not wired into `gateway.edge`; the PLT-024 audit sink and its refusals are unchanged. Before it is wired
(README.md has the detail of each): recovery step 5; Q-910 and Q-911; the path S buckets and pre-lock check; the TX12
caller's own code, count and page; path R and the buffer; the cap of 8 in flight; `writes_ready`; the `preauth` volume
floor; the WAL size against the `preauth` cap; a signal for guard refusals; TX5, TX10,
TX11 and recovery step 7.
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
from .writes import rotate_keys

__all__ = [
    "AdmissionRefused",
    "BodyTooLarge", "EpochFenced", "KeyProvider", "KeyRing", "KeyUnavailable", "LocalSnapshot", "RecordRefused",
    "SpoolCorrupt", "SpoolError", "SpoolFailedClosed", "SpoolFile", "SpoolFull", "SpoolLocked", "SpoolNotServing",
    "SpoolStartRefused", "SqliteTooOld", "StoreCheckpoint", "VerifyResult", "canonical_body", "chain_next", "check_sqlite_version",
    "compare_snapshot", "lp", "open_row_mac", "recompute_usage", "rotate_keys", "verify_file",
]
