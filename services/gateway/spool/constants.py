"""PLT-028 slice 1: named values of the gateway audit spool (docs/specs/gateway-audit-spool.md, revision 2.3).

Every value marked (P) in the spec that slice 1 uses lives here, so a review answer changes one line.
Values that an open question may change name that question.
"""
from __future__ import annotations

# Section 1: library. STRICT tables need SQLite 3.37 or later.
MIN_SQLITE_VERSION = (3, 37, 0)

# Section 2: the schema version written in `owner.schema_version`. 2: the `used_keys` table (Q-925, option (a)).
SCHEMA_VERSION = 2

# Section 1 (P): files. The late file holds `tenant` rows only and is written by TX10 (slice 2b-8, `late.py`).
FILE_NAMES = {"tenant": "spool-tenant.db", "preauth": "spool-preauth.db"}
LATE_FILE_NAME = "spool-late.db"
LOCK_SUFFIX = ".lock"
FAILED_MARKER_SUFFIX = ".failed"
# (P), not in the spec (Q-926): for `fail_closed` on a corrupt file. The 7.4 exit, which destroys, is for `.failed`.
CORRUPT_MARKER_SUFFIX = ".corrupt"
DESTROY_MARKER_SUFFIX = ".destroying"  # slice 7 (7.4 step 3): a destroy began; every start refuses, until it ends
# #1145 round 3 (M): what the probe and the drain ask before a count or a read says "none". `quick_check` does not
# compare an index's entries with its table (SQLite 3.50.4 counts them, 3.45.1 does not even that), so a damaged index
# page could hide rows; the start keeps `quick_check` (2.3), and so does the drain's read of the late file (shared).
INTEGRITY_CHECK = "PRAGMA integrity_check"
OWNER_DIFFERS = "owner_instance_or_stream"  # 4.4 step 2: `corrupt` only because it is the file of another writer
# Q-927 (5): what the check of every write found at the path and marks with `.corrupt`, only while the lock file at the
# path is the one this writer holds (round-1 review of #934, trap (i)). README 20 (a): `main_file_rewritten` and
# `wal_rewritten`, a file written over in place (same inode). Card 2 (Q-927 (5), item 54): a replaced main file stays
# `fenced` and is marked too, behind the same check.
MAIN_FILE_REPLACED = "main_file_replaced"
FILE_AT_PATH_REASONS = ("main_file_gone", "main_file_cut", MAIN_FILE_REPLACED, "main_file_rewritten", "wal_gone",
                        "wal_replaced", "wal_rewritten")
# README 20 (a), review finding 1 of #1180: a time at most this much later at the same size is a restore that rounded
# (measured on a file: up to 119 ns later through a float, 625 ns to the nearest microsecond, 738 ns through a float
# to microseconds, 862 ns by calculation); a move of at most this much either way is paged `file_time_set_back`, not
# stopped (P). A time that went back by more stops the writer (Eldon's answer D, comment 8235330844).
FILE_TIME_ROUNDING_NS = 1_000
MAIN_FILE_SYMLINK = "main_file_symlink"  # review L1: refused at start, without a marker
STOP_MARKER_INFIX = ".wt_stopped."  # followed by the 4.8 reason
STOP_REASONS = ("store_mismatch", "intents_missing")  # 4.8; `key_missing` has no marker
MARKER_RETRY_SECONDS = 5.0  # 6.5
# 4.4 (P): the one attempt of step 5 at start, then its retries and signals while the store has not answered. The spec
# gives step 7 no values of its own, so it uses the same ones.
STORE_START_TIMEOUT_SECONDS, STORE_RETRY_SECONDS = 2.0, 5.0
STORE_ALERT_SECONDS, STORE_PAGE_SECONDS = 60.0, 300.0
MISSING_PAGE_IDS, MISSING_PAGE_ID_CHARS = 16, 64  # (P), not in the spec: what the page of the missing list shows (4.4)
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

# Section 1 (P): record bytes. A larger body is a write failure (503 `audit_unavailable`), never truncated; an
# `ordinary` one (path R) is served and counted, and pages (Q-914 (b)).
BODY_MAX_BYTES = 4096
CHAIN_BYTES = 32
CHAIN_ZERO = bytes(CHAIN_BYTES)

# Section 1 (P), Q-634 (open: SEC-008 ratifies the derivation labels and the record shapes).
K_CHAIN_LABEL = b"seshna.spool.chain.v1"
K_MAC_LABEL = b"seshna.spool.rowmac.v1"
OPEN_ROW_MAC_TAG = "open"
LATE_ROW_MAC_TAG = "late"
SOURCE_MAC_TAG = "source"  # provisional: the spec names no key or tag for the source digest of section 3
# Q-634: the field of a `key_rotation` body naming the new key. TX7 is slice 2; recovery step 4 reads it.
KEY_ROTATION_NEW_KEY_FIELD = "new_key_id"

# Section 1 (P), Q-631 (open: the unit model). A `records` row costs 1 unit; an open row 2.
RECORD_UNITS = 1
OPEN_ROW_UNITS = 2
# `open_intents.reserved_units` (schema CHECK = 1): the outcome the open row reserves.
OPEN_ROW_RESERVED_UNITS = 1
USAGE_TOTAL = "*"

# Section 5.1 (P), Q-631 (open: the unit model and shares), for the paths W, T, X, R, G, K and S. Per stream,
# or `tenant` only for W and T, which `preauth` never has.
UNIT_BYTES = 8 * 1024
FILE_CAP_BYTES = {"tenant": 512 * 1024**2, "preauth": 64 * 1024**2}  # 5.3 per-file cap; the units derive from it
CAPACITY_UNITS = {stream: cap // UNIT_BYTES for stream, cap in FILE_CAP_BYTES.items()}  # U = 65,536; U_p = 8,192
BAND_UNITS = {"tenant": CAPACITY_UNITS["tenant"] // 100, "preauth": 256}  # B = 655; path K may use all of it
ROTATION_SLOT_UNITS = 16  # P: the last band units, for key rotation only
AGGREGATE_BAND_UNITS = {stream: band - ROTATION_SLOT_UNITS for stream, band in BAND_UNITS.items()}  # G: 639, 240
AGGREGATE_CAP = {"tenant": 8, "preauth": 64}  # A: unforwarded aggregates per tenant (or the platform)
SECURITY_RESERVE_UNITS = {"tenant": 1024, "preauth": 512}  # R_s, used only by path S (TX12), never by TX2 (Q-910)
TENANT_SHARE_UNITS = CAPACITY_UNITS["tenant"] // 5  # S_w = 13,107
WRITE_HEADROOM_UNITS = 4096  # H_w: never used by path T
INTENT_COST_UNITS = RECORD_UNITS + OPEN_ROW_UNITS  # W costs 3
WRITE_FILE_UNITS = CAPACITY_UNITS["tenant"] - BAND_UNITS["tenant"] - SECURITY_RESERVE_UNITS["tenant"]  # W: 63,857
WRITE_TENANT_UNITS = TENANT_SHARE_UNITS
READ_FILE_UNITS = WRITE_FILE_UNITS - WRITE_HEADROOM_UNITS  # T: 59,761
READ_TENANT_UNITS = TENANT_SHARE_UNITS - WRITE_HEADROOM_UNITS  # T: 9,011
WRITE_RESERVE_UNITS = CAPACITY_UNITS["tenant"] // 4  # R_wt = 16,384: never used by path R
ORDINARY_FILE_UNITS = {  # R: 47,473; 7,424. The per-tenant share S_o equals S_w
    "tenant": WRITE_FILE_UNITS - WRITE_RESERVE_UNITS,
    "preauth": CAPACITY_UNITS["preauth"] - BAND_UNITS["preauth"] - SECURITY_RESERVE_UNITS["preauth"],
}
BUFFER_RECORDS = 1024  # R: unflushed records per file, all tenants
# Q-913 (a), on recommendation, on both founders' general words of 2026-12-29 and 12-30: one tenant holds at most
# 204 of them (the 0.20 share of 5.1); the `preauth` buffer stays shared.
BUFFER_TENANT_RECORDS = BUFFER_RECORDS // 5
IN_FLIGHT_CAP = 8  # 5.4 (A8): write-through requests in flight per tenant, W and T together
# Section 3 (P): TX12 per source (4 per 60 s, burst 4) and per file (8 per second, burst 8), the source table, the page
# of unrecorded refusals, and the sources an aggregate names.
SECURITY_SOURCE_BURST, SECURITY_SOURCE_INTERVAL_NS = 4, 60 * 10**9 // 4
SECURITY_FILE_BURST, SECURITY_FILE_INTERVAL_NS = 8, 10**9 // 8
SECURITY_SOURCE_TABLE = 4096
UNRECORDED_PAGE_NS = 60 * 10**9
# Q-914 (b): an ordinary record over 4,096 bytes is served and counted, and pages at most once per file per minute (P).
TOO_LARGE_PAGE_SECONDS = 60.0
AGGREGATE_SOURCES_MAX = 16
AGGREGATE_INTERVAL_SECONDS = 60.0  # 5.2 step 5
# Section 5.3 (P): volume floors `M_hi` and `M_lo`, and how often the sizes are measured.
# Q-915: TX9, the buffer flush, has its own key. The partner's "A" (2026-12-30, PR #950 comment 8231591221) is only to
# "ordinary entries stop earlier"; the floor, its sum, its margin and the close rule are ours, (P). What the code does:
# path R keeps `M_hi`, so new records, failed sign-ins included, stop being accepted at 64 MiB as before and are only
# counted. TX9's floor holds back only the write of records already accepted: below it they wait in memory, where a
# crash loses them (spec D4). S, X, G and K go on down to `M_lo` and are refused below it.
# (P) The sum: what still has to be written once ordinary work stops must fit above `M_lo`: both files' whole buffers
# flushed on one reading (1,024 records of the largest body each, 9.5 MiB measured per file, spec 5.3), the whole
# security reserve and both bands by the unit model (1,024 + 512 + 655 + 256 = 2,447 units of 8 KiB, 19.1 MiB), and
# 5 MiB of margin: about 59.1 MiB, under `M_hi`. At 40 MiB, after a worst-case flush only about 5 MiB of that reserve
# was left. The cost: accepted records can wait in memory from about 59 MiB down, so a graceful stop is more likely to
# find full buffers, which is how README 15's worst case is reached. (P) At `close()`, once the drain has tried the
# first counts, both files flush down to `M_lo` (`CLOSE_FLUSH_FLOOR_KEY`), and the counts that came up meanwhile are
# tried once more (README 15).
FLUSH_FLOOR_KEY = "TX9"
CLOSE_FLUSH_FLOOR_KEY = "TX9_close"
LOW_FLOOR_BYTES = 16 * 1024**2  # `M_lo`
WHOLE_BUFFER_FLUSH_BYTES = 19 * 1024**2 // 2  # (P) 9.5 MiB: one file's whole buffer, measured (spec 5.3)
FLUSH_FLOOR_MARGIN_BYTES = 5 * 1024**2
LAST_RESERVE_UNITS = sum(SECURITY_RESERVE_UNITS.values()) + sum(BAND_UNITS.values())  # 2,447
VOLUME_FLOOR_BYTES = ({path: 64 * 1024**2 for path in "WTR"}
                      | {FLUSH_FLOOR_KEY: LOW_FLOOR_BYTES + 2 * WHOLE_BUFFER_FLUSH_BYTES
                                          + LAST_RESERVE_UNITS * UNIT_BYTES + FLUSH_FLOOR_MARGIN_BYTES}
                      | dict.fromkeys(("G", "K", "S", "X", CLOSE_FLUSH_FLOOR_KEY), LOW_FLOOR_BYTES))
GUARD_REFRESH_SECONDS = 1.0
# Sections 4.1 and 5.4 (P): TX9 batches and the graceful shutdown. The retry delay doubles (the spec gives only its ends).
FLUSH_INTERVAL_SECONDS = 0.2
FLUSH_BATCH_RECORDS = 256
# #1178 L3 (P): one `tenant` tenant holds at most 204 places (Q-913 (a)) and can never reach 256, so three quarters
# of its 204 also end the flusher's wait.
FLUSH_TENANT_RECORDS = BUFFER_TENANT_RECORDS * 3 // 4
FLUSH_RETRY_MIN_SECONDS, FLUSH_RETRY_MAX_SECONDS = 0.1, 5.0
SHUTDOWN_FLUSH_SECONDS = 30.0
# (P) #1114 N1: after the flusher's last operation the drain keeps at least 30 s less one 5 s `busy_timeout`, so one
# slow last operation alone cannot use up the drain's time (its own slow attempts still can).
SHUTDOWN_FLUSH_FLOOR_SECONDS = 25.0
# Section 4.2: a failed TX2 is retried in memory, 0.1 s to 5 s (the delay doubles, as for TX9). (P) At most 256 writes
# in flight per file, so at most 256 outcomes are kept: the number of 7.4 item 4 (one outcome per in-flight request,
# 256 per instance, ADR-0069 4), enforced at TX1 so that an outcome is never refused for room.
OUTCOME_RETRY_MIN_SECONDS, OUTCOME_RETRY_MAX_SECONDS = 0.1, 5.0
WRITES_IN_FLIGHT_CAP = 256
# Sections 4.2 and 7.4 item 4: TX10 is retried every 5 s; the late file holds at most 1,024 + 256 rows per failure
# (the whole buffer plus one outcome per write in flight). (P) At most 256 rows per transaction, as TX9.
LATE_RETRY_SECONDS = 5.0
LATE_ROWS_CAP = 1024 + 256
LATE_BATCH_ROWS = 256
# Sections 5.2 step 2 and 6.5: no confirmed report for 30 s raises `spool_unconfirmed`; a page after 300 s (P).
UNCONFIRMED_ALERT_SECONDS, UNCONFIRMED_PAGE_SECONDS = 30.0, 300.0

# Sections 6.4 (the defaults, and here also the most a caller may ask for) and 3 (M6).
READ_BATCH_RECORDS, READ_BATCH_BYTES = 500, 1024**2
WAL_TRUNCATE_RETRIES, WAL_TRUNCATE_RETRY_SECONDS = 10, 1.0
WAL_TRUNCATE_BUSY_TIMEOUT_MS = 0  # (P), Q-926 (5): not the 5 s of section 1, for which every write would wait
FAIL_REASON_MAX_BYTES = 256  # (P), not in the spec: the reason that `fail_closed` puts in the marker and the page
# Section 6.3 (provisional, D1: SEC-008 owns the receipt shape): the statuses of a receipt. Only `committed` is implied
# by a missing receipt, and only for a row that is neither `write_through` nor a write's own `security` outcome (one
# that carries `status`, Q-910 (a)).
RECEIPT_STATUSES = frozenset({"committed", "rejected", "conflict"})
RECEIPT_COMMITTED = "committed"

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
# TX1 takes only these fields from the caller (an allow list, as TX2 has). Values are JSON scalars; only
# `role_ids` may be a list, of strings. No mapping is accepted, so no nested subject or user id is written.
INTENT_FIELDS = IDENTITY_FIELDS + ROUTE_FIELDS
INTENT_LIST_FIELDS = ("role_ids",)
# Provisional (D1): the fields a caller supplies for a write-through outcome (TX2).
OUTCOME_FIELDS = ("status", "reason", "error_code", "latency_ms", "upstream_correlation")
# Provisional (D1; SEC-008 owns the per-field maximums): outcome field bounds. String caps are on the encoded JSON
# value (quotes and escapes included). TX1 reserves room for an outcome with every field at its bound, the widest
# `seq` and the longest key id, so every accepted intent can be closed with its real outcome (review M5, L1).
OUTCOME_STATUS_RANGE = (100, 599)
OUTCOME_LATENCY_MS_MAX = 2**31 - 1
OUTCOME_STRING_MAX_BYTES = {"reason": 256, "error_code": 64, "upstream_correlation": 256}
KEY_ID_MAX_BYTES = 64
INSTANCE_ID_MAX_BYTES = 64  # provisional: the spec gives no bound. A longer id can make an aggregate too large
UNKNOWN_AFTER_RESTART = "unknown_after_restart"
MISSING_AT_RECONCILE = "missing_at_reconcile"  # TX11
# Provisional (D1): a TX3 body says that it is a read, so that step 7 never takes it for the outcome of a write.
READ_OUTCOME_FIELD = "read_only"
# Q-910 (a): in a canonical body these bytes are the key `status` itself (inside a string value each quote has a
# backslash before it). TX2 always writes it; TX12 never can (its fields are an allow list without it).
WRITE_STATUS_BYTES = b'"status":'
# Widest `seq` (SQLite INTEGER maximum), for the size checks of TX1 and path R.
RECOVERY_SEQ_BOUND = 2**63 - 1

# Slice 2a. Q-634 (open): `aggregate` body fields (5.2 step 5, 4.6); counts per 5.1 path and reason. SEC-008 owns the
# shape (D1). Security (S) counts go only into the platform aggregate, `tenant_id = ''` (6.8).
AGGREGATE_WINDOW_FIELDS = ("window_start", "window_end")
AGGREGATE_COUNTS_FIELD = "counts"
ADMISSION_PATHS = ("W", "T", "X", "S", "R", "G", "K")
PLATFORM_ONLY_PATHS = ("S",)
# Section 3 (N5, A11, Q-673): the closed set `SECURITY_REFUSALS`, changed only with the spec. `cross_tenant_refused`
# is the spec's code for a token, payload or target naming a tenant other than the verified one (Q-911 (a)).
SECURITY_REFUSALS = frozenset({"caller_mismatch", "tenant_in_payload", "cross_tenant_refused", "region_policy_refused"})
# Provisional (D1): a TX12 body holds the code as `error_code`, an optional `reason` and the other tenant a token,
# payload or target names, in the body only (section 2). Identity fields only in `tenant` (verified there).
SECURITY_FIELDS = ("reason", "named_tenant_id")
# #825 item 9: in `preauth` nothing is verified, so neither identity nor role fields are taken there.
UNVERIFIED_SECURITY_FIELDS = tuple(f for f in ROUTE_FIELDS if f not in ("role_ids", "role_store_version")) \
    + SECURITY_FIELDS
# #825 M2 (provisional, D1; SEC-008 owns the bounds): TX12 caps `reason` as TX2 does (refused over it) and writes
# `named_tenant_id` and `idempotency_key`, which the requester picks, as a fixed placeholder when not well formed,
# so the security record is still written. The tenant id pattern is `metering.TENANT_ID_RE`; the placeholder cannot
# match it. Wider than ADR-0099 1.1, which the store applies: the spool takes every id the gateway takes, and narrows
# only when `metering.TENANT_ID_RE` does (README condition 19 (c)).
TENANT_ID_PATTERN = r"[A-Za-z0-9_]{1,64}"
# Fix round 1, M1 (P, Q-938; not a founder's decision): at most this many ids issued and not used yet per file (Q-925,
# option (a)). `issue_audit_id` refuses above it; nothing is dropped or forgotten.
ISSUED_UNUSED_CAP = 8192
# README condition 16 (Eldon's line-by-line of #890): the operator id of `reconcile_missing` is a staff subject, the
# `staffSubject` pattern of contracts/country-pack-common.schema.json without its end anchor; used with `re.fullmatch`.
STAFF_SUBJECT_PATTERN = r"[A-Za-z0-9][A-Za-z0-9_.:@-]{0,127}"
SECURITY_REASON_MAX_BYTES = 256
IDEMPOTENCY_KEY_MAX_BYTES = 256
MALFORMED_PLACEHOLDER = "-malformed-"

# ADR-0041 pattern: test hooks only in these environments; anything else, empty included, is production.
TEST_ENVIRONMENTS = frozenset({"dev", "development", "test"})

# File states (sections 4.4, 4.8, 7.3, 7.4). `waiting_store` is not one: such a file is `serving` (`store.py`).
STATE_STARTING = "starting"
STATE_SERVING = "serving"
STATE_KEY_MISSING = "key_missing"
STATE_FAILED_CLOSED = "failed_closed"
STATE_CORRUPT = "corrupt"
STATE_FENCED = "fenced"
STATE_CLOSED = "closed"
