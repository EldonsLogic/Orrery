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
import os
from contextlib import contextmanager

from .errors import ImportFailure
from .live_check import hand_opening
from .live_schema import STORE_VERSIONS, T
from .validation import OPENING_FIELDS, canonical

NOW = "UTC_TIMESTAMP(6)"
LIVE_POSTING_ALLOWED = False  # slice C recorded and ADR-0039 Accepted first; a test pins it (live.py re-exports it)
BUSY = ("QueryDeadlockError", "QueryTimeoutError", "TimestampMismatchError")  # frappe/exceptions.py


def key_sha(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


class LiveStateStore:
    """The ImportBackend state methods on the site database. Subclasses add identity, masters and posting."""

    _depth = 0
    _spoilt = False
    _batch = None  # (tenant, batch_id, plan_hash) of the batch row this transaction wrote
    _opening = None  # (tenant, company, batch_id) of the opening row this transaction wrote

    def __init__(self, frappe_module, *, bench_evidence: bool = False):
        """The switch sits here, so no subclass and no direct use writes a state row while it is off (L2)."""
        self.refuse_when_off(bench_evidence)
        self.frappe = frappe_module
        self._check_store_version()

    def _check_store_version(self):
        """B2 item 8: a store of an older or unknown version is refused before any of its rows is read."""
        try:
            rows = self.frappe.db.sql(f"SELECT name, value FROM `{T}meta`", as_dict=True)
            found = {r["name"]: r["value"] for r in rows}
        except Exception:
            raise ImportFailure("IMP-RECOVERY") from None
        if found != STORE_VERSIONS:
            raise ImportFailure("IMP-RECOVERY")

    def _busy(self, exc) -> bool:
        """#967 Eldon Low 5: a lock wait, a deadlock or an edit in the same seconds (the engine's own error types)."""
        busy = tuple(getattr(self.frappe, n) for n in BUSY if isinstance(getattr(self.frappe, n, None), type))
        return bool(busy) and isinstance(exc, busy)

    @staticmethod
    def refuse_when_off(bench_evidence: bool):
        if not LIVE_POSTING_ALLOWED and not (
                bench_evidence and os.environ.get("CHANGE_ENGINE_ENV") in {"dev", "test"}):
            raise RuntimeError("live opening import is switched off until slice C and ADR-0039")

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
        engine path that swallowed the raise cannot commit later, and the final commit refuses too. The
        engine's commit empties both rollback queues before it runs this (database.py:1190-1193), so it puts
        the rollback watcher back as well. It raises every time it puts itself back: the engine's queue loop
        has no bound (utils/__init__.py:1272-1276).
        """
        if self._depth:
            self._spoilt = True
            self.frappe.db.before_commit.add(self._no_commit_inside)
            self.frappe.db.before_rollback.add(self._rolled_back_by_other)
            raise ImportFailure("IMP-RECOVERY")

    def _rolled_back_by_other(self):
        """Before-rollback watcher (M1): a full rollback by anyone else drops our lock and our rows.

        The engine's rollback has already emptied the commit queue when it runs this (database.py:1206-1210),
        so the guard goes straight back and the transaction is spoilt: no later commit, ours included, can
        persist what is left. It re-arms itself through the after-rollback queue, never the queue it runs
        from. Outside our transaction (depth 0, our own rollback) it does nothing and re-arms nothing.
        """
        if self._depth:
            self._spoilt = True
            self.frappe.db.before_commit.add(self._no_commit_inside)
            self.frappe.db.after_rollback.add(self._rearm_watch)

    def _rearm_watch(self):
        if self._depth:
            self.frappe.db.before_rollback.add(self._rolled_back_by_other)

    def _guard_intact(self):
        """Before the one commit: no commit was tried, and no engine rollback cleared the guard (and our writes)."""
        functions = getattr(self.frappe.db.before_commit, "_functions", None)
        if self._spoilt or functions is None or self._no_commit_inside not in list(functions):
            raise ImportFailure("IMP-RECOVERY")
        if self._opening is not None and not self._one(
                f"SELECT 1 AS x FROM `{T}openings` WHERE tenant_id=%s AND company=%s AND batch_id=%s",
                self._opening):
            raise ImportFailure("IMP-RECOVERY")  # rolled back on the server with no engine call (a deadlock)

    @contextmanager
    def transaction(self):
        """Lock, run, then the one commit; on any error the full rollback (a failed rollback: IMP-RECOVERY)."""
        db = self.frappe.db
        self._refuse_unsafe_start()
        saved_conf = self._hide_from_search()
        try:
            try:
                db.rollback()  # no writes are pending (checked): only starts a fresh read view
                db.before_commit.add(self._no_commit_inside)
                db.before_rollback.add(self._rolled_back_by_other)
                self._depth, self._spoilt, self._batch, self._opening = 1, False, None, None
                if not self._rows(f"SELECT name FROM `{T}lock` WHERE name='importer' FOR UPDATE"):
                    raise ImportFailure("IMP-RECOVERY")  # #952 Low 1: no lock row, no import
                yield
                self._before_commit()
                self._guard_intact()
            except BaseException as exc:
                self._depth = 0
                try:
                    db.rollback()
                except Exception:
                    raise ImportFailure("IMP-RECOVERY") from None
                if not isinstance(exc, ImportFailure) and self._busy(exc):
                    # #1024 our Low: a wait on the lock row or a locking read, rolled back whole: IMP-BUSY too.
                    raise ImportFailure("IMP-BUSY") from None
                raise
            self._depth = 0
            try:
                db.commit()
            except Exception:
                self._after_failed_commit()
            self.frappe.local.conf = saved_conf
            self._after_commit()
        finally:
            self.frappe.local.conf = saved_conf
            self._depth = 0
            self._batch = self._opening = None
            self._reset()
            self._forget_engine_messages()

    def _hide_from_search(self):
        """B2 item 5: the engine queues a global search entry in Redis on every save (global_search.py:233-277,
        416-419), and no rollback takes it back. Its own per-site switch `disable_global_search` (:239) is set on
        a copy of this request's configuration (`local.conf` is built per request, frappe/__init__.py:238) for
        the transaction only; `_after_commit` queues the entries of what was really committed."""
        local = self.frappe.local
        saved = getattr(local, "conf", None)
        if saved is None:
            raise ImportFailure("IMP-RECOVERY")
        local.conf = type(saved)({**saved, "disable_global_search": 1})
        return saved

    def _after_failed_commit(self):
        """M2: the engine raises from commit before the COMMIT (a callback) or after it (after-commit callbacks,
        database.py:1193-1199). Our own batch row, read in a new transaction, says which; never guess.

        Batch written and found with its plan: booked, so no error. Not found: truly rolled back, the error
        stands. Not readable, or a transaction without a batch row: not known (IMP-RECOVERY), never IMP-WRITE.
        """
        batch = self._batch
        try:
            self.frappe.db.rollback()
            found = self.journal(batch[0], batch[1]) if batch else None
        except Exception:
            raise ImportFailure("IMP-RECOVERY") from None
        if batch is None:
            raise ImportFailure("IMP-RECOVERY") from None
        if found is None:
            raise ImportFailure("IMP-WRITE") from None
        if found["plan_hash"] != batch[2] or found["status"] != "applied":
            raise ImportFailure("IMP-RECOVERY") from None  # else booked: transaction() goes on to _after_commit

    def _reset(self):
        """Hook: drop whatever the subclass held for this transaction."""

    def _before_commit(self):
        """Hook for the posting checks that must pass before the commit."""

    def _audit_before(self, change):
        """Hook: the prior value written to the audit (the subclass reads it from the engine document)."""
        return change["before"]

    def _audit_after(self, change):
        """Hook: the value after, written to the audit (the subclass reads what the engine document holds)."""
        return change["after"]

    def _after_commit(self):
        """Hook: work that may only follow a commit that is known to have happened (best effort, never money)."""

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

    def _legacy_opening(self, tenant_id, company, lock=False):
        """An opening of an earlier store holds the company (IMP-OPENING-CONFLICT); one entered by hand in the
        engine, a draft included, holds it with its own plain reason (IMP-OPENING-MANUAL, B2 item 6). Read only;
        with `lock` the hand-opening read locks what it read until our commit (#967, the race)."""
        placeholders = ",".join(["%s"] * len(OPENING_FIELDS))
        if self._one(f"SELECT 1 AS x FROM `{T}records` WHERE tenant_id=%s AND company=%s AND entity IN "
                     f"({placeholders}) LIMIT 1", (tenant_id, company, *OPENING_FIELDS)):
            raise ImportFailure("IMP-OPENING-CONFLICT")
        if hand_opening(self.frappe, company, lock=lock):
            raise ImportFailure("IMP-OPENING-MANUAL")

    def claim_opening(self, tenant_id, company, batch_id):
        staging = self._one(f"SELECT batch_id FROM `{T}claims` WHERE tenant_id=%s AND company=%s FOR UPDATE",
                            (tenant_id, company))
        if (staging and staging["batch_id"] != batch_id) or self._one(
                f"SELECT 1 AS x FROM `{T}openings` WHERE tenant_id=%s AND company=%s FOR UPDATE", (tenant_id, company)):
            raise ImportFailure("IMP-OPENING-CONFLICT")
        self._legacy_opening(tenant_id, company, lock=True)  # after our own opening row: ours is never "by hand"
        self._run(f"INSERT INTO `{T}openings` VALUES (%s,%s,%s)", (tenant_id, company, batch_id))
        self._opening = (tenant_id, company, batch_id)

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
        self._batch = (plan["tenant_id"], plan["batch_id"], plan_hash)
        for change in plan["master_changes"]:  # prior-value audit, in the same transaction as the postings
            self._run(f"INSERT INTO `{T}master_changes` VALUES (%s,%s,%s,%s,%s,%s,%s)",
                      (plan["tenant_id"], plan["batch_id"], change["entity"], key_sha(change["key"]), change["key"],
                       canonical(self._audit_before(change)), canonical(self._audit_after(change))))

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
        if posted:
            raise ImportFailure("IMP-OPENING-CONFLICT")
        self._legacy_opening(tenant_id, company)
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
