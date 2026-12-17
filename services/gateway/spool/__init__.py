"""PLT-028 slice 1: the gateway local audit spool (docs/specs/gateway-audit-spool.md, revision 2.3).

Standalone: not wired into `gateway.edge`; the PLT-024 audit sink and its refusals are unchanged.
"""
from .compare import LocalSnapshot, StoreCheckpoint, compare_snapshot
from .crypto import KeyProvider, KeyRing, KeyUnavailable, canonical_body, chain_next, lp, open_row_mac
from .recovery import VerifyResult, recompute_usage, verify_file
from .errors import (
    BodyTooLarge,
    EpochFenced,
    RecordRefused,
    SpoolCorrupt,
    SpoolError,
    SpoolFailedClosed,
    SpoolLocked,
    SpoolNotServing,
    SpoolStartRefused,
    SqliteTooOld,
    check_sqlite_version,
)
from .spool import SpoolFile

__all__ = [
    "BodyTooLarge", "EpochFenced", "KeyProvider", "KeyRing", "KeyUnavailable", "LocalSnapshot", "RecordRefused",
    "SpoolCorrupt", "SpoolError", "SpoolFailedClosed", "SpoolFile", "SpoolLocked", "SpoolNotServing",
    "SpoolStartRefused", "SqliteTooOld", "StoreCheckpoint", "VerifyResult", "canonical_body", "chain_next", "check_sqlite_version",
    "compare_snapshot", "lp", "open_row_mac", "recompute_usage", "verify_file",
]
