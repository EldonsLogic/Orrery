"""ERP-013 slice B: the importer's state on the site database, with the meaning of the offline store.

Same rows, refusal codes and idempotency as `SQLiteImportBackend` (backend.py); times come from the
database clock (UTC_TIMESTAMP). The tables are made by `ensure_tables` at install and migrate time
(live_schema.py, hooks.py), never inside an import: DDL ends a transaction. One site is one tenant (ERP-003), so the
single lock row serialises every importer transaction of the tenant, as BEGIN IMMEDIATE does offline.
Keys and ids are stored with a binary collation: the engine's case-insensitive collation never merges
two keys the importer keeps apart (Q-556).
"""
from __future__ import annotations

import hashlib
import json
from contextlib import contextmanager

from .errors import ImportFailure
from .live_schema import T
from .validation import OPENING_FIELDS, canonical

NOW = "UTC_TIMESTAMP(6)"


def key_sha(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


class LiveStateStore:
    """The ImportBackend state methods on the site database. Subclasses add identity, masters and posting."""

    _depth = 0
    _spoilt = False

    def __init__(self, frappe_module):
        self.frappe = frappe_module

    # -- SQL helpers ---------------------------------------------------------------------------------
    def _rows(self, query, values=()):
        return self.frappe.db.sql(query, values, as_dict=True)

    def _one(self, query, values=()):
        rows = self._rows(query, values)
        return rows[0] if rows else None

    def _run(self, query, values=()):
        self.frappe.db.sql(query, values)

    # -- the one transaction -------------------------------------------------------------------------
    def _refuse_unsafe_start(self):
        """Fail closed where the engine would commit or skip a check in the middle (database.py:443-445)."""
        db, flags = self.frappe.db, self.frappe.flags
        if (self._depth or getattr(db, "auto_commit_on_many_writes", False) or getattr(db, "transaction_writes", 0)
                or flags.get("in_import") or flags.get("in_test") or flags.get("in_patch")):
            raise ImportFailure("IMP-RECOVERY")

    def _no_commit_inside(self):
        """Registered as a before-commit callback: any commit while posting raises, so it never happens.

        Running pops it (CallbackManager.run), so it puts itself back and marks the transaction spoilt: an
        engine path that swallowed the raise cannot commit later, and the final commit refuses too.
        """
        if self._depth:
            self._spoilt = True
            self.frappe.db.before_commit.add(self._no_commit_inside)
            raise ImportFailure("IMP-RECOVERY")

    def _guard_intact(self):
        """Before the one commit: no commit was tried, and no engine rollback cleared the guard (and our writes)."""
        functions = getattr(self.frappe.db.before_commit, "_functions", None)
        if self._spoilt or functions is None or self._no_commit_inside not in list(functions):
            raise ImportFailure("IMP-RECOVERY")

    @contextmanager
    def transaction(self):
        """Lock, run, then the one commit; on any error the full rollback (a failed rollback: IMP-RECOVERY)."""
        db = self.frappe.db
        self._refuse_unsafe_start()
        try:
            db.rollback()  # no writes are pending (checked): only starts a fresh read view
            db.before_commit.add(self._no_commit_inside)
            self._depth, self._spoilt = 1, False
            self._run(f"SELECT name FROM `{T}lock` WHERE name='importer' FOR UPDATE")
            yield
            self._before_commit()
            self._guard_intact()
            self._depth = 0
            db.commit()
        except BaseException:
            self._depth = 0
            try:
                db.rollback()
            except Exception:
                raise ImportFailure("IMP-RECOVERY") from None
            raise
        finally:
            self._depth = 0
            self._reset()
            self._forget_engine_messages()

    def _reset(self):
        """Hook: drop whatever the subclass held for this transaction."""

    def _before_commit(self):
        """Hook for the posting checks that must pass before the commit."""

    def _forget_engine_messages(self):
        """Engine pop-up text never reaches the caller (ADR-0016)."""
        if getattr(self.frappe.local, "message_log", None) is not None:
            self.frappe.local.message_log = []

    # -- journal, claim and audit (same meaning as backend.py) ----------------------------------------
    def journal(self, tenant_id, batch_id):
        row = self._one(f"SELECT * FROM `{T}batches` WHERE tenant_id=%s AND batch_id=%s"
                        + (" FOR UPDATE" if self._depth else ""), (tenant_id, batch_id))
        if not row:
            return None
        result = {k: row[k] for k in ("tenant_id", "batch_id", "company", "plan_hash", "confirmed_by", "status",
                                      "source_digest", "distinct_confirmed_by", "pending_plan_hash")}
        result["master_changes"] = [
            {"entity": r["entity"], "key": r["business_key"], "before": json.loads(r["before_json"]),
             "after": json.loads(r["after_json"])}
            for r in self._rows(f"SELECT * FROM `{T}master_changes` WHERE tenant_id=%s AND batch_id=%s "
                                "ORDER BY entity, business_key", (tenant_id, batch_id))]
        return result

    def distinct_confirmations(self, tenant_id, company, batch_id, source_digest, pending_plan_hash):
        row = self._one(f"""SELECT group_ids_json FROM `{T}distinct_confirmations` WHERE tenant_id=%s AND company=%s
            AND batch_id=%s AND source_digest=%s AND pending_plan_hash=%s ORDER BY seq LIMIT 1""",
                        (tenant_id, company, batch_id, source_digest, pending_plan_hash))
        return json.loads(row["group_ids_json"]) if row else []

    def record_distinct_confirmation(self, tenant_id, company, batch_id, source_digest, pending_plan_hash,
                                     group_ids, user_id):
        self._run(f"""INSERT INTO `{T}distinct_confirmations` (tenant_id, company, batch_id, source_digest,
            pending_plan_hash, group_ids_json, confirmed_by, confirmed_at) VALUES (%s,%s,%s,%s,%s,%s,%s,{NOW})""",
                  (tenant_id, company, batch_id, source_digest, pending_plan_hash, canonical(sorted(group_ids)),
                   user_id))

    def _legacy_opening(self, tenant_id, company):
        """An opening posted outside the importer (or by an earlier store) also holds the company."""
        placeholders = ",".join(["%s"] * len(OPENING_FIELDS))
        ours = self._one(f"SELECT 1 AS x FROM `{T}records` WHERE tenant_id=%s AND company=%s AND entity IN "
                         f"({placeholders}) LIMIT 1", (tenant_id, company, *OPENING_FIELDS))
        engine = self._one("SELECT 1 AS x FROM `tabGL Entry` WHERE company=%s AND is_opening='Yes' "
                           "AND is_cancelled=0 LIMIT 1", (company,))
        return bool(ours or engine)

    def claim_opening(self, tenant_id, company, batch_id):
        staging = self._one(f"SELECT batch_id FROM `{T}claims` WHERE tenant_id=%s AND company=%s FOR UPDATE",
                            (tenant_id, company))
        if self._legacy_opening(tenant_id, company) or (staging and staging["batch_id"] != batch_id):
            raise ImportFailure("IMP-OPENING-CONFLICT")
        if self._one(f"SELECT 1 AS x FROM `{T}openings` WHERE tenant_id=%s AND company=%s FOR UPDATE",
                     (tenant_id, company)):
            raise ImportFailure("IMP-OPENING-CONFLICT")
        self._run(f"INSERT INTO `{T}openings` VALUES (%s,%s,%s)", (tenant_id, company, batch_id))

    def _journal_rows(self, plan, plan_hash, user_id, vouchers):
        distinct_confirmed_by = None
        if plan.get("owner_confirmed_distinct"):
            row = self._one(f"""SELECT confirmed_by FROM `{T}distinct_confirmations` WHERE tenant_id=%s AND company=%s
                AND batch_id=%s AND source_digest=%s AND pending_plan_hash=%s ORDER BY seq LIMIT 1""",
                            (plan["tenant_id"], plan["company"], plan["batch_id"], plan["source_digest"],
                             plan["pending_plan_hash"]))
            distinct_confirmed_by = row["confirmed_by"] if row else None
        self._run(f"""INSERT INTO `{T}batches` (tenant_id, batch_id, company, plan_hash, confirmed_by, status,
            source_digest, distinct_confirmed_by, pending_plan_hash, vouchers_json, applied_at)
            VALUES (%s,%s,%s,%s,%s,'applied',%s,%s,%s,%s,{NOW})""",
                  (plan["tenant_id"], plan["batch_id"], plan["company"], plan_hash, user_id, plan["source_digest"],
                   distinct_confirmed_by, plan["pending_plan_hash"], canonical(vouchers)))
        for change in plan["master_changes"]:  # prior-value audit, in the same transaction as the postings
            self._run(f"INSERT INTO `{T}master_changes` VALUES (%s,%s,%s,%s,%s,%s,%s)",
                      (plan["tenant_id"], plan["batch_id"], change["entity"], key_sha(change["key"]), change["key"],
                       canonical(change["before"]), canonical(change["after"])))

    # -- Q-550 (a): parts --------------------------------------------------------------------------
    def claim_parts(self, tenant_id, company):
        claim = self._one(f"SELECT * FROM `{T}claims` WHERE tenant_id=%s AND company=%s"
                          + (" FOR UPDATE" if self._depth else ""), (tenant_id, company))
        if not claim:
            return None
        parts = {r["number"]: {"digest": r["digest"], "source": json.loads(r["source_json"]), "staged_by": r["staged_by"],
                               "confirmation": None if r["confirmed_groups_json"] is None else
                               {"groups": json.loads(r["confirmed_groups_json"]), "confirmed_by": r["confirmed_by"],
                                "confirmed_at": None if r["confirmed_at"] is None else str(r["confirmed_at"])}}
                 for r in self._rows(f"SELECT * FROM `{T}claim_parts` WHERE tenant_id=%s AND company=%s",
                                     (tenant_id, company))}
        return {"batch_id": claim["batch_id"], "context": json.loads(claim["context_json"]),
                "of": claim["part_count"], "parts": parts}

    def stage_part(self, tenant_id, company, batch_id, context, number, of, digest, source, *, user_id,
                   confirmed_groups=None):
        posted = self._one(f"SELECT 1 AS x FROM `{T}openings` WHERE tenant_id=%s AND company=%s", (tenant_id, company))
        if posted or self._legacy_opening(tenant_id, company):
            raise ImportFailure("IMP-OPENING-CONFLICT")
        if self._one(f"SELECT 1 AS x FROM `{T}claim_parts` WHERE tenant_id=%s AND company=%s AND number=%s",
                     (tenant_id, company, number)):
            raise ImportFailure("IMP-CONFLICT")
        claim = self._one(f"SELECT batch_id FROM `{T}claims` WHERE tenant_id=%s AND company=%s", (tenant_id, company))
        if claim is None:
            if self.batch_id_staged(tenant_id, batch_id):
                raise ImportFailure("IMP-CONFLICT")
            self._run(f"INSERT INTO `{T}claims` VALUES (%s,%s,%s,%s,%s)",
                      (tenant_id, company, batch_id, canonical(context), of))
        confirmed = confirmed_groups is not None
        self._run(f"""INSERT INTO `{T}claim_parts` (tenant_id, company, number, digest, source_json, staged_by,
            confirmed_groups_json, confirmed_by, confirmed_at)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s, {NOW if confirmed else 'NULL'})""",
                  (tenant_id, company, number, digest, canonical(source), user_id,
                   canonical(sorted(confirmed_groups)) if confirmed else None, user_id if confirmed else None))

    def withdraw_parts(self, tenant_id, company, batch_id, user_id):
        digests = [r["digest"] for r in self._rows(
            f"SELECT digest FROM `{T}claim_parts` WHERE tenant_id=%s AND company=%s ORDER BY number", (tenant_id, company))]
        self._run(f"""INSERT INTO `{T}claim_withdrawals` (tenant_id, company, batch_id, digests_json, user_id, withdrawn_at)
            VALUES (%s,%s,%s,%s,%s,{NOW})""", (tenant_id, company, batch_id, canonical(digests), user_id))
        self._run(f"DELETE FROM `{T}claim_parts` WHERE tenant_id=%s AND company=%s", (tenant_id, company))
        self._run(f"DELETE FROM `{T}claims` WHERE tenant_id=%s AND company=%s AND batch_id=%s",
                  (tenant_id, company, batch_id))

    def batch_id_staged(self, tenant_id, batch_id):
        return self._one(f"SELECT 1 AS x FROM `{T}claims` WHERE tenant_id=%s AND batch_id=%s",
                         (tenant_id, batch_id)) is not None

    def opening_posted(self, tenant_id, company, batch_id):
        return self._one(f"SELECT 1 AS x FROM `{T}openings` WHERE tenant_id=%s AND company=%s AND batch_id=%s",
                         (tenant_id, company, batch_id)) is not None

    def record_failure(self, tenant_id, batch_id, plan_hash, code, *, user_id):
        """After the rollback, in a transaction of its own, like the offline store."""
        with self.transaction():
            self._run(f"""INSERT INTO `{T}failures` (tenant_id, batch_id, plan_hash, code, user_id, failed_at)
                VALUES (%s,%s,%s,%s,%s,{NOW})""", (tenant_id, batch_id, plan_hash, code, user_id))

    def failures(self, tenant_id):
        return self._rows(f"SELECT tenant_id, batch_id, plan_hash, code, user_id FROM `{T}failures` "
                          "WHERE tenant_id=%s ORDER BY seq", (tenant_id,))
