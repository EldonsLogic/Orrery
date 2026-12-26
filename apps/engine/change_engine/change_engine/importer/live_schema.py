"""ERP-013 slice B: the importer's state tables on the site database (install and migrate hooks only).

Imports nothing from the importer, so the hooks run on an engine without the discovery package. DDL ends a
transaction (database.py:451-457), so it never runs inside an import. Keys and ids use a binary collation.
"""
from __future__ import annotations

T = "ce_import_"
# B2 item 8: the layout of these tables, and the business-key rules of backend.KEY_RULES_VERSION (copied here,
# because this module may not import the importer; a test pins the two equal). Read before any use.
SCHEMA_VERSION = "2"  # 2: records keep the engine values after our last write (#967 Eldon M2)
KEY_RULES_VERSION = "1"
STORE_VERSIONS = {"schema": SCHEMA_VERSION, "key_rules": KEY_RULES_VERSION}
_BIN = "CHARACTER SET utf8mb4 COLLATE utf8mb4_bin"
_ID = f"VARCHAR(140) {_BIN} NOT NULL"
ENGINE_JSON = "engine_json LONGTEXT NULL"  # layout 2's column: one text for the table and the step that adds it
TABLES = {
    "lock": f"name VARCHAR(20) {_BIN} NOT NULL PRIMARY KEY",
    "meta": f"name VARCHAR(20) {_BIN} NOT NULL PRIMARY KEY, value VARCHAR(40) {_BIN} NOT NULL",
    "records": f"""tenant_id {_ID}, company {_ID}, entity VARCHAR(20) {_BIN} NOT NULL, key_sha CHAR(64) NOT NULL,
        business_key LONGTEXT {_BIN} NOT NULL, docname {_ID}, row_json LONGTEXT NOT NULL, {ENGINE_JSON},
        PRIMARY KEY (tenant_id, company, entity, key_sha)""",
    "batches": f"""tenant_id {_ID}, batch_id {_ID}, company {_ID}, plan_hash CHAR(64) NOT NULL,
        confirmed_by {_ID}, status VARCHAR(20) NOT NULL, source_digest CHAR(64) NULL,
        distinct_confirmed_by VARCHAR(140) NULL, pending_plan_hash CHAR(64) NULL, vouchers_json LONGTEXT NULL,
        applied_at DATETIME(6) NOT NULL, PRIMARY KEY (tenant_id, batch_id)""",
    "openings": f"tenant_id {_ID}, company {_ID}, batch_id {_ID}, PRIMARY KEY (tenant_id, company)",
    "master_changes": f"""tenant_id {_ID}, batch_id {_ID}, entity VARCHAR(20) {_BIN} NOT NULL, key_sha CHAR(64) NOT NULL,
        business_key LONGTEXT {_BIN} NOT NULL, before_json LONGTEXT NOT NULL, after_json LONGTEXT NOT NULL,
        PRIMARY KEY (tenant_id, batch_id, entity, key_sha)""",
    "distinct_confirmations": f"""seq BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY, tenant_id {_ID}, company {_ID},
        batch_id {_ID}, source_digest CHAR(64) NOT NULL, pending_plan_hash CHAR(64) NOT NULL,
        group_ids_json LONGTEXT NOT NULL, confirmed_by {_ID}, confirmed_at DATETIME(6) NOT NULL""",
    "claims": f"""tenant_id {_ID}, company {_ID}, batch_id {_ID}, context_json LONGTEXT NOT NULL,
        part_count INT NOT NULL, PRIMARY KEY (tenant_id, company), UNIQUE KEY (tenant_id, batch_id)""",
    "claim_parts": f"""tenant_id {_ID}, company {_ID}, number INT NOT NULL, digest CHAR(64) NOT NULL,
        source_json LONGTEXT NOT NULL, staged_by VARCHAR(140) NULL, confirmed_groups_json LONGTEXT NULL,
        confirmed_by VARCHAR(140) NULL, confirmed_at DATETIME(6) NULL, PRIMARY KEY (tenant_id, company, number)""",
    "claim_withdrawals": f"""seq BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY, tenant_id {_ID}, company {_ID},
        batch_id {_ID}, digests_json LONGTEXT NOT NULL, user_id {_ID}, withdrawn_at DATETIME(6) NOT NULL""",
    "failures": f"""seq BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY, tenant_id {_ID}, batch_id VARCHAR(140) {_BIN} NOT NULL,
        plan_hash VARCHAR(64) NOT NULL, code VARCHAR(40) NOT NULL, user_id {_ID}, failed_at DATETIME(6) NOT NULL""",
}


LAYOUT_1 = {"schema": "1", "key_rules": KEY_RULES_VERSION}  # #1024 item 10: the one older layout brought forward


def ensure_tables():
    """Create the state tables and the lock row, and bring a store of layout 1 to layout 2 (install and migrate hooks
    only; never during an import).

    #1024 item 10: layout 2 only adds `records.engine_json`, the last column (the insert is positional); an unstamped
    store differs from layout 1 only by the meta table. The step: (1) behind the lock row, read the stamp: only an
    empty unstamped store or exactly `LAYOUT_1` goes on; (2) add the column if it is missing. DDL commits first
    (database.py:451-457), so the lock row cannot span it; the ALTER itself waits for any transaction that uses the
    table. (3) Behind the lock row again, re-read the stamp and the column, stamp last, commit. A failure after the
    ALTER leaves stamp 1, which is still refused; the next run finishes the step. A layout-1 row has no `engine_json`,
    so it is refused when used (IMP-RECORD-CHANGED, live.py). An unstamped store with rows, or any other version,
    stays refused.
    """
    import frappe

    db = frappe.db
    for name, columns in TABLES.items():
        db.sql_ddl(f"CREATE TABLE IF NOT EXISTS `{T}{name}` ({columns}) ENGINE=InnoDB")
    db.sql(f"INSERT IGNORE INTO `{T}lock` (name) VALUES ('importer')")
    db.commit()
    step = _step(db)
    if step is None:
        db.rollback()  # #1024 fix-check Low: never leave the lock row held for the caller (an import would wait)
        return
    if not _has_engine_json(db):  # IF NOT EXISTS (MariaDB): a second migrate in the same seconds finds it made
        db.sql_ddl(f"ALTER TABLE `{T}records` ADD COLUMN IF NOT EXISTS {ENGINE_JSON}")
    if _step(db) != step or not _has_engine_json(db):
        db.rollback()  # changed meanwhile: the next run decides again
        return
    if step == "empty":
        for name, value in STORE_VERSIONS.items():
            db.sql(f"INSERT INTO `{T}meta` (name, value) VALUES (%s, %s)", (name, value))
    else:
        db.sql(f"UPDATE `{T}meta` SET value=%s WHERE name='schema' AND value=%s", (SCHEMA_VERSION, LAYOUT_1["schema"]))
    db.commit()  # install/migrate hook, outside any import transaction


def _step(db):
    """Behind the lock row (held until the caller's commit or rollback): "empty", "layout1" or None (nothing to do)."""
    db.sql(f"SELECT name FROM `{T}lock` WHERE name='importer' FOR UPDATE")
    found = {r[0]: r[1] for r in db.sql(f"SELECT name, value FROM `{T}meta`") or ()}
    if found == LAYOUT_1:
        return "layout1"
    used = any(db.sql(f"SELECT 1 FROM `{T}{name}` LIMIT 1") for name in TABLES if name not in {"lock", "meta"})
    return "empty" if not found and not used else None


def _has_engine_json(db) -> bool:
    return bool(db.sql(f"SHOW COLUMNS FROM `{T}records` LIKE 'engine_json'"))
