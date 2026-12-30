"""ERP-025 slice 7b: the spent act-as proofs of the site (ADR-0145 1.6), made at install or migration time."""

from change_engine.api.act_as_hook import NONCE_TABLE


def execute():
    """One row per accepted proof; the primary key makes a nonce usable once on every process of the site."""
    import frappe

    frappe.db.sql_ddl(f"""
        CREATE TABLE IF NOT EXISTS `{NONCE_TABLE}` (
            nonce CHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL PRIMARY KEY,
            expires_at BIGINT UNSIGNED NOT NULL,
            INDEX idx_act_as_nonce_expiry (expires_at)
        ) ENGINE=InnoDB
    """)
