"""PLT-028 slice 1: named values of the gateway audit spool (docs/specs/gateway-audit-spool.md, revision 2.3).

Every value marked (P) in the spec that slice 1 uses lives here, so a review answer changes one line.
Values that an open question may change name that question.
"""
from __future__ import annotations

# Section 1: library. STRICT tables need SQLite 3.37 or later.
MIN_SQLITE_VERSION = (3, 37, 0)

# Section 2: the schema version written in `owner.schema_version`.
SCHEMA_VERSION = 1

# Section 1 (P): files. Slice 1 builds `tenant` and `preauth`; the late file is slice 2 (TX10).
FILE_NAMES = {"tenant": "spool-tenant.db", "preauth": "spool-preauth.db"}
LATE_FILE_NAME = "spool-late.db"
LOCK_SUFFIX = ".lock"
FAILED_MARKER_SUFFIX = ".failed"
STREAMS = frozenset(FILE_NAMES)

# Section 1 (P): pragmas set on every open, each read back. Value set, value expected on read-back.
PRAGMAS = (
    ("journal_mode", "WAL", "wal"),
    ("synchronous", "FULL", 2),
    ("fullfsync", "ON", 1),
    ("checkpoint_fullfsync", "ON", 1),
    ("foreign_keys", "ON", 1),
    ("secure_delete", "ON", 1),
    ("cell_size_check", "ON", 1),
    ("trusted_schema", "OFF", 0),
    ("busy_timeout", "5000", 5000),
    ("journal_size_limit", "67108864", 67108864),
    ("wal_autocheckpoint", "1000", 1000),
)

# Section 1 (P): record bytes. A larger body is a write failure (503 `audit_unavailable`), never truncated.
BODY_MAX_BYTES = 4096
CHAIN_BYTES = 32
CHAIN_ZERO = bytes(CHAIN_BYTES)

# Section 1 (P), Q-634 (open: SEC-008 ratifies the derivation labels and the record shapes).
K_CHAIN_LABEL = b"seshna.spool.chain.v1"
K_MAC_LABEL = b"seshna.spool.rowmac.v1"
OPEN_ROW_MAC_TAG = "open"
# Q-634: the field of a `key_rotation` body naming the new key. TX7 is slice 2; recovery step 4 reads it.
KEY_ROTATION_NEW_KEY_FIELD = "new_key_id"

# Section 1 (P), Q-631 (open: the unit model). A `records` row costs 1 unit; an open row 2.
RECORD_UNITS = 1
OPEN_ROW_UNITS = 2
# `open_intents.reserved_units` (schema CHECK = 1): the outcome the open row reserves.
OPEN_ROW_RESERVED_UNITS = 1
USAGE_TOTAL = "*"

# Section 1: fields the spool itself writes in every body; a caller may not set them.
SPOOL_FIELDS = ("instance_id", "stream", "seq", "key_id", "phase", "audit_id", "tenant_id", "audit_class", "ts")
# Section 1 and D2: never written. `chain` is kept out of `body` (Q-634).
FORBIDDEN_FIELDS = ("chain", "user_id", "subject", "sub")
# Provisional (D1, SEC-008 owns the record shape): identity and route fields an outcome copies from its intent
# (TX2, and TX6 per section 3). `user_id` of ADR-0069 5.1 is replaced by `memberRef` and `token_id` (D2).
IDENTITY_FIELDS = ("identity", "memberRef", "token_id", "realm", "session_version", "mfa_satisfied", "auth_time")
ROUTE_FIELDS = (
    "route", "method", "param_count", "path_normalisation", "role_ids", "role_store_version",
    "idempotency_key", "request_bytes",
)
# Provisional (D1): the fields a caller supplies for a write-through outcome (TX2).
OUTCOME_FIELDS = ("status", "reason", "error_code", "latency_ms", "upstream_correlation")
UNKNOWN_AFTER_RESTART = "unknown_after_restart"

# ADR-0041 pattern: test hooks only in these environments; anything else, empty included, is production.
TEST_ENVIRONMENTS = frozenset({"dev", "development", "test"})

# File states (sections 4.4, 4.8, 7.3, 7.4). Slice 1 has no `waiting_store` transitions (steps 5 and 7).
STATE_STARTING = "starting"
STATE_SERVING = "serving"
STATE_KEY_MISSING = "key_missing"
STATE_FAILED_CLOSED = "failed_closed"
STATE_CORRUPT = "corrupt"
STATE_FENCED = "fenced"
STATE_CLOSED = "closed"
