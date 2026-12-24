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
TABLES = {
    "lock": f"name VARCHAR(20) {_BIN} NOT NULL PRIMARY KEY",
    "meta": f"name VARCHAR(20) {_BIN} NOT NULL PRIMARY KEY, value VARCHAR(40) {_BIN} NOT NULL",
    "records": f"""tenant_id {_ID}, company {_ID}, entity VARCHAR(20) {_BIN} NOT NULL, key_sha CHAR(64) NOT NULL,
        business_key LONGTEXT {_BIN} NOT NULL, docname {_ID}, row_json LONGTEXT NOT NULL, engine_json LONGTEXT NULL,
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


def ensure_tables():
    """Create the state tables and the lock row (install and migrate hooks only; never during an import)."""
    import frappe

    for name, columns in TABLES.items():
        frappe.db.sql_ddl(f"CREATE TABLE IF NOT EXISTS `{T}{name}` ({columns}) ENGINE=InnoDB")
    frappe.db.sql(f"INSERT IGNORE INTO `{T}lock` (name) VALUES ('importer')")
    stamped = frappe.db.sql(f"SELECT 1 FROM `{T}meta` LIMIT 1")
    used = any(frappe.db.sql(f"SELECT 1 FROM `{T}{name}` LIMIT 1") for name in TABLES if name not in {"lock", "meta"})
    if not stamped and not used:
        # Only an empty store is stamped: one with rows and no versions was made by older code and stays refused.
        for name, value in STORE_VERSIONS.items():
            frappe.db.sql(f"INSERT INTO `{T}meta` (name, value) VALUES (%s, %s)", (name, value))
    frappe.db.commit()  # install/migrate hook, outside any import transaction
