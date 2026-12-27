"""PLT-028 slice 1: section 2 schema of docs/specs/gateway-audit-spool.md (revision 2.3), `tenant` and `preauth` files.

Slice 2b-6c adds `used_keys` (Q-925, option (a)) and schema version 2; a file of version 1 is refused as `corrupt`.

Slice 2b-8 adds the `late` table of `spool-late.db` (`LATE_DDL`), created by the first TX10 of a run (`late.py`).
"""
from __future__ import annotations

import sqlite3

SPOOL_TABLES = ("owner", "checkpoint", "records", "open_intents", "usage", "used_keys")

# One statement per entry: they run inside the creation transaction (executescript would commit first).
SPOOL_DDL = (
    """CREATE TABLE owner (one INTEGER PRIMARY KEY CHECK (one = 1), instance_id TEXT NOT NULL,
  stream TEXT NOT NULL CHECK (stream IN ('tenant','preauth')), epoch INTEGER NOT NULL CHECK (epoch >= 1),
  boot_id TEXT NOT NULL, schema_version INTEGER NOT NULL) STRICT""",
    """CREATE TABLE checkpoint (one INTEGER PRIMARY KEY CHECK (one = 1),
  head_seq INTEGER NOT NULL CHECK (head_seq >= 0), head_chain BLOB NOT NULL CHECK (length(head_chain) = 32),
  pruned_through INTEGER NOT NULL CHECK (pruned_through BETWEEN 0 AND head_seq),
  pruned_chain BLOB NOT NULL CHECK (length(pruned_chain) = 32),
  prune_receipt_version INTEGER NOT NULL CHECK (prune_receipt_version >= 0),
  active_key_id TEXT NOT NULL) STRICT""",
    """CREATE TABLE records (seq INTEGER PRIMARY KEY CHECK (seq >= 1),
  phase TEXT NOT NULL CHECK (phase IN ('intent','outcome','reconcile','key_rotation','aggregate')),
  audit_id TEXT CHECK (phase NOT IN ('intent','outcome','reconcile') OR audit_id IS NOT NULL),
  tenant_id TEXT NOT NULL, key_id TEXT NOT NULL,
  audit_class TEXT NOT NULL CHECK (audit_class IN ('ordinary','write_through','security','band')),
  chain BLOB NOT NULL CHECK (length(chain) = 32),
  body BLOB NOT NULL CHECK (length(body) BETWEEN 2 AND 4096),
  CHECK ((phase IN ('aggregate','key_rotation')) = (audit_class = 'band')),
  CHECK (phase NOT IN ('intent','reconcile') OR audit_class = 'write_through'),
  CHECK (audit_class <> 'security' OR phase = 'outcome')) STRICT""",
    "CREATE UNIQUE INDEX records_audit_phase ON records(audit_id, phase) WHERE phase IN ('intent','outcome')",
    "CREATE INDEX records_tenant ON records(tenant_id)",
    "CREATE INDEX records_key ON records(key_id)",
    "CREATE INDEX records_agg ON records(tenant_id) WHERE phase = 'aggregate'",
    """CREATE TABLE open_intents (audit_id TEXT PRIMARY KEY, seq INTEGER NOT NULL UNIQUE,
  tenant_id TEXT NOT NULL CHECK (tenant_id <> ''), key_id TEXT NOT NULL,
  chain BLOB NOT NULL CHECK (length(chain) = 32),
  intent_body BLOB NOT NULL CHECK (length(intent_body) BETWEEN 2 AND 4096),
  reserved_units INTEGER NOT NULL CHECK (reserved_units = 1),
  row_mac BLOB NOT NULL CHECK (length(row_mac) = 32)) STRICT""",
    "CREATE INDEX open_intents_key ON open_intents(key_id)",
    """CREATE TABLE usage (tenant_id TEXT NOT NULL,
  audit_class TEXT NOT NULL CHECK (audit_class IN ('ordinary','write_through','security','band')),
  units INTEGER NOT NULL CHECK (units > 0), PRIMARY KEY (tenant_id, audit_class)) STRICT""",
    # Q-925, option (a) (both founders 2026-12-20): every key id that was ever active in this file, so that a key id
    # stays refused for TX7 after TX5 has pruned its last row, also after a restart. Never deleted.
    "CREATE TABLE used_keys (key_id TEXT PRIMARY KEY CHECK (key_id <> '')) STRICT",
)

# Section 2, `spool-late.db` only: its one table.
LATE_DDL = """CREATE TABLE late (audit_id TEXT NOT NULL, phase TEXT NOT NULL CHECK (phase IN ('intent','outcome')),
  tenant_id TEXT NOT NULL, key_id TEXT NOT NULL, body BLOB NOT NULL CHECK (length(body) BETWEEN 2 AND 4096),
  row_mac BLOB NOT NULL CHECK (length(row_mac) = 32), PRIMARY KEY (audit_id, phase)) STRICT"""


SCHEMA_SQL = "SELECT type, name, tbl_name, sql FROM sqlite_schema"
_EXPECTED: dict | None = None


def expected_schema(ddl: tuple[str, ...] = SPOOL_DDL) -> set:
    """`sqlite_schema` of a file made from `ddl` alone (SPOOL_DDL, or the late file's), built once in memory (L7)."""
    global _EXPECTED
    if _EXPECTED is None:
        _EXPECTED = {}
    if ddl not in _EXPECTED:
        mem = sqlite3.connect(":memory:")
        try:
            for statement in ddl:
                mem.execute(statement)
            _EXPECTED[ddl] = set(mem.execute(SCHEMA_SQL))
        finally:
            mem.close()
    return _EXPECTED[ddl]
