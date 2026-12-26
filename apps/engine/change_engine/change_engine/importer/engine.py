"""Validate -> preview -> authenticated confirmed transactional apply."""
from __future__ import annotations

import copy
import hashlib
import hmac
import re

from .backend import ImportBackend
from .errors import ImportFailure
from .validation import (MASTER_FIELDS, MAX_BATCH_ID, OPENING_FIELDS, _part_pointer, at, bounded, business_key,
                         canonical, dataset_rows, prepare, one_part_source_digest, part_rows, prepare_parts, stage_part, text)


class OpeningImporter:
    """Server-owned orchestrator. Request data cannot select roles or a backend."""

    def __init__(self, backend: ImportBackend, *, max_rows: int = 10_000):
        if type(max_rows) is not int or not 1 <= max_rows <= 10_000:
            raise ValueError("max_rows must be between 1 and 10000")
        self.backend, self.max_rows = backend, max_rows

    def _authorize(self, source, *, required_capability: str = "opening_import"):
        """Authenticate all stages before traversing untrusted datasets or reports."""
        try:
            identity = self.backend.identity()
            if (not isinstance(source, dict) or not isinstance(identity, dict) or identity.get("human") is not True
                    or not isinstance(identity.get("user_id"), str) or not identity["user_id"]
                    or not isinstance(source.get("tenant_id"), str) or not isinstance(source.get("company"), str)
                    or identity.get("tenant_id") != source["tenant_id"]
                    or not isinstance(identity.get("companies"), (list, tuple, set, frozenset))
                    or source["company"] not in identity["companies"]
                    or not isinstance(identity.get("capabilities"), (list, tuple, set, frozenset))
                    or "opening_import" not in identity["capabilities"]
                    or required_capability not in identity["capabilities"]):
                raise ImportFailure("IMP-AUTH")
            return identity
        except Exception:
            raise ImportFailure("IMP-AUTH") from None

    def _record_failure(self, tenant: str, batch_id: str, plan_hash: str | None, code: str, user_id: str) -> None:
        if code not in {"IMP-REFERENCE", "IMP-SCHEMA", "IMP-REPORT"}:
            batch_id = batch_id if len(batch_id) <= MAX_BATCH_ID else ""  # #952 Low 3: refused, kept without it
            recorded_hash = plan_hash if isinstance(plan_hash, str) and re.fullmatch(r"[0-9a-f]{64}", plan_hash) else ""
            try:
                self.backend.record_failure(tenant, batch_id, recorded_hash, code, user_id=user_id)
            except ImportFailure as exc:
                if exc.code != "IMP-BUSY":
                    raise ImportFailure("IMP-RECOVERY") from None
                # #1024 (Eldon's addition to IMP-BUSY): the failure row waited for the same lock and nothing was
                # written; the first answer stands (the live store logs the lost row for the operator).
            except Exception:
                raise ImportFailure("IMP-RECOVERY") from None

    def _prepare(self, source, *, confirm_distinct=None, pending_plan_hash=None):
        """Build one plan using company-scoped master reads; fail closed on errors."""
        def _lookup_distinct(tenant_id, company, batch_id, digest, pending_hash):
            ids = self.backend.distinct_confirmations(tenant_id, company, batch_id, digest, pending_hash)
            if not ids:
                previous = self.backend.journal(tenant_id, batch_id)
                if (previous and previous["company"] == company
                        and previous.get("source_digest") == digest
                        and previous["status"] == "applied"
                        and previous.get("pending_plan_hash")):
                    ids = self.backend.distinct_confirmations(
                        tenant_id, company, batch_id, digest, previous["pending_plan_hash"])
            return ids

        try:
            plan, result = prepare(
                source, self.max_rows,
                lambda entity, key: self.backend.master(source["tenant_id"], source["company"], entity, key),
                lambda tenant_id, company: self.backend.company_currency(tenant_id, company),
                _lookup_distinct,
                confirm_distinct=confirm_distinct,
                pending_plan_hash=pending_plan_hash,
            )
            previous = self.backend.journal(plan["tenant_id"], plan["batch_id"])
            if (previous and previous["company"] == plan["company"]
                    and previous.get("source_digest") == plan["source_digest"]):
                result["plan_hash"] = previous["plan_hash"]
            return plan, result
        except ImportFailure:
            raise
        except (TypeError, ValueError, KeyError, ArithmeticError, RecursionError):
            raise ImportFailure("IMP-SCHEMA") from None
        except Exception:
            raise ImportFailure("IMP-WRITE") from None

    def validate(self, source: dict) -> dict:
        """Return deterministic safe errors/counts/totals without writing data."""
        return self.preview(source)

    def preview(self, source: dict) -> dict:
        """Bind rows, report, master snapshots and context to a SHA-256 plan."""
        try:
            identity = self._authorize(source)
            tenant, user_id = identity["tenant_id"], identity["user_id"]
            try:
                batch_id = text(source.get("batch_id"))
            except ImportFailure:
                batch_id = ""
            bounded(source)
            detached = copy.deepcopy(source)
            reauth = self._authorize(detached)
            try:
                detached_batch_id = text(detached.get("batch_id"))
            except ImportFailure:
                detached_batch_id = ""
            if (reauth["tenant_id"] != tenant
                    or reauth["user_id"] != user_id
                    or detached["tenant_id"] != tenant
                    or detached_batch_id != batch_id):
                raise ImportFailure("IMP-AUTH")
            _, result = self._prepare(detached)
            return result
        except ImportFailure as exc:
            # Fail at the first error: the flag means further errors may be omitted.
            payload = {"ok": False, "errors": [exc.to_dict()], "errors_truncated": True}
            if exc.name_groups is not None:
                payload["name_groups"] = exc.name_groups
                payload["plan_hash"] = exc.plan_hash
            return payload

    def confirm(self, source: dict, *, confirmed_by: str | None = None,
                owner_confirmed_distinct: list[str] | tuple[str, ...] | None = None,
                plan_hash: str | None = None) -> dict:
        """Verify and server-record owner distinct confirmation for flagged name groups."""
        identity = self._authorize(source, required_capability="opening_import_confirm")
        tenant, user_id = identity["tenant_id"], identity["user_id"]
        try:
            batch_id = text(source.get("batch_id"))
        except ImportFailure:
            batch_id = ""
        try:
            bounded(source)
            detached = copy.deepcopy(source)
            reauth = self._authorize(detached, required_capability="opening_import_confirm")
            try:
                detached_batch_id = text(detached.get("batch_id"))
            except ImportFailure:
                detached_batch_id = ""
            if (reauth["tenant_id"] != tenant
                    or reauth["user_id"] != user_id
                    or detached["tenant_id"] != tenant
                    or detached_batch_id != batch_id):
                raise ImportFailure("IMP-AUTH")
            if (confirmed_by != user_id
                    or not isinstance(owner_confirmed_distinct, (list, tuple, set, frozenset))
                    or not all(isinstance(gid, str) for gid in owner_confirmed_distinct)
                    or not isinstance(plan_hash, str)
                    or not re.fullmatch(r"[0-9a-f]{64}", plan_hash)):
                raise ImportFailure("IMP-CONFIRM")
            ids = list(owner_confirmed_distinct)
            if len(set(ids)) != len(ids):
                raise ImportFailure("IMP-CONFIRM")
            with self.backend.transaction():
                plan, result = self._prepare(detached, confirm_distinct=ids, pending_plan_hash=plan_hash)
                if plan["tenant_id"] != tenant or plan["batch_id"] != batch_id:
                    raise ImportFailure("IMP-AUTH")
                self.backend.record_distinct_confirmation(
                    tenant, plan["company"], batch_id,
                    plan["source_digest"], plan["pending_plan_hash"],
                    result["owner_confirmed_distinct"], user_id,
                )
            return result
        except Exception as exc:
            code = exc.code if isinstance(exc, ImportFailure) else "IMP-WRITE"
            self._record_failure(tenant, batch_id, plan_hash, code, user_id)
            raise ImportFailure(code, duplicate=exc.duplicate if isinstance(exc, ImportFailure) else None,
                                where=exc.where if isinstance(exc, ImportFailure) else None) from None

    def apply(self, source: dict, *, confirmed_by: str | None = None, plan_hash: str | None = None) -> dict:
        """Confirm and atomically apply an exact plan, including prior master state.

        Recompute while holding the transaction so master snapshots/reference types
        cannot change between confirmation and writing. A committed identical batch
        retry returns its original result even if those masters changed afterwards.
        """
        identity = self._authorize(source)
        tenant, user_id = identity["tenant_id"], identity["user_id"]
        try:
            batch_id = text(source.get("batch_id"))
        except ImportFailure:
            batch_id = ""
        # Detach caller-owned data and verify binding before any backend read.
        try:
            bounded(source)
            detached = copy.deepcopy(source)
            reauth = self._authorize(detached)
            try:
                detached_batch_id = text(detached.get("batch_id"))
            except ImportFailure:
                detached_batch_id = ""
            if (reauth["tenant_id"] != tenant
                    or reauth["user_id"] != user_id
                    or detached["tenant_id"] != tenant
                    or detached_batch_id != batch_id):
                raise ImportFailure("IMP-AUTH")
            retry = self._exact_retry(detached, tenant, batch_id, user_id, confirmed_by, plan_hash)
            if retry is not None:
                return retry
            initial, _ = self._prepare(detached)
            if initial["tenant_id"] != tenant or initial["batch_id"] != batch_id:
                raise ImportFailure("IMP-AUTH")
        except ImportFailure as exc:
            if exc.code == "IMP-AUTH":
                self._record_failure(tenant, batch_id, plan_hash, exc.code, user_id)
            raise
        except Exception:
            raise ImportFailure("IMP-SCHEMA") from None
        batch_id = initial["batch_id"]
        try:
            if (confirmed_by != reauth["user_id"] or not isinstance(plan_hash, str)
                    or not re.fullmatch(r"[0-9a-f]{64}", plan_hash)):
                raise ImportFailure("IMP-CONFIRM")
            with self.backend.transaction():
                previous = self.backend.journal(tenant, batch_id)
                if previous:
                    # Stored source hash separates an exact retry from altered input,
                    # while plan_hash remains bound to the original master snapshots.
                    if (previous["plan_hash"] != plan_hash or previous["company"] != detached["company"]
                            or previous.get("source_digest") != initial["source_digest"]):
                        raise ImportFailure("IMP-CONFLICT")
                    if previous["status"] != "applied":
                        raise ImportFailure("IMP-RECOVERY")
                    return {"status": "already_applied", "plan_hash": plan_hash}
                plan, preview = self._prepare(detached)
                if plan["tenant_id"] != tenant or plan["batch_id"] != batch_id:
                    raise ImportFailure("IMP-AUTH")
                if any(plan["datasets"].get(entity) for entity in OPENING_FIELDS):
                    held = self.backend.claim_parts(tenant, plan["company"])
                    if held is not None:
                        raise self._held_by_parts(tenant, plan["company"], held)
                    self.backend.claim_opening(tenant, plan["company"], batch_id)
                if self.backend.batch_id_staged(tenant, batch_id):
                    # A claim in parts holds this batch id (any company, masters-only batches too):
                    # the same refusal as any reused batch id, so nothing is said about that claim.
                    raise ImportFailure("IMP-CONFLICT")
                if not hmac.compare_digest(plan_hash, preview["plan_hash"]):
                    raise ImportFailure("IMP-CONFIRM")
                self._write(tenant, plan, plan_hash, user_id)
            return {"status": "applied", "plan_hash": plan_hash}
        except Exception as exc:
            code = exc.code if isinstance(exc, ImportFailure) else "IMP-WRITE"
            self._record_failure(tenant, batch_id, plan_hash, code, user_id)
            fields = {"duplicate": exc.duplicate, "where": exc.where} if isinstance(exc, ImportFailure) else {}
            raise ImportFailure(code, **fields) from None

    def _exact_retry(self, detached, tenant, batch_id, user_id, confirmed_by, plan_hash):
        """N2: an exact retry of a posted batch answers already_applied before the master and price checks.

        Only the same user's confirmation with the posted plan hash, company and source digest of an
        applied journal entry counts. Anything else, an error included, returns None and apply runs as before.
        """
        try:
            if (confirmed_by != user_id or not isinstance(plan_hash, str)
                    or not re.fullmatch(r"[0-9a-f]{64}", plan_hash)):
                return None
            meta, digest = one_part_source_digest(detached, self.max_rows, self.backend.company_currency)
            if (meta["tenant_id"], meta["batch_id"], meta["company"]) != (tenant, batch_id, detached["company"]):
                return None
            if not self.backend.journal(tenant, batch_id):
                return None  # nothing posted under this id: the old path, no lock taken (Eldon 9)
            # Eldon 9: read again under the store's lock, so a posting whose save is still running or then
            # fails is never answered as already applied. Never rewritten here.
            with self.backend.transaction():
                previous = self.backend.journal(tenant, batch_id)
                if (previous and previous["status"] == "applied" and previous["company"] == meta["company"]
                        and previous.get("source_digest") == digest
                        and hmac.compare_digest(previous["plan_hash"], plan_hash)):
                    return {"status": "already_applied", "plan_hash": plan_hash}
        except Exception:
            return None
        return None

    def _held_by_parts(self, tenant, company, claim):
        """Eldon 12: a claim in parts holds the company; caller holds the transaction and is of that company.

        The claim's rows stay after it posts, so only an unposted set is reported as waiting, with its
        batch id: the caller is of that company, and without the id nobody could withdraw the set.
        """
        if self.backend.opening_posted(tenant, company, claim["batch_id"]):
            return ImportFailure("IMP-OPENING-CONFLICT")
        return ImportFailure("IMP-PARTS-WAITING", where={"batch_id": claim["batch_id"]})

    def _write(self, tenant, plan, plan_hash, user_id):
        """Write masters, then details, then the journal, inside the caller's transaction."""
        batch_id = plan["batch_id"]
        begin = getattr(self.backend, "begin_batch", None)  # the live store only (operator log, equal names)
        if begin is not None:
            begin(batch_id, self._confirmed_same_names(plan))
        master_rows = {(c["entity"], c["key"]): c["after"] for c in plan["master_changes"]}
        # Master records exist before any opening detail links to them.
        order = ("Account", "Customer", "Supplier", "Item", "Warehouse", "TrialBalance", "AR", "AP", "Stock")
        for entity in order:
            # In a claim in parts the index runs over all parts, so detail keys never repeat.
            for index, row in enumerate(plan["datasets"].get(entity, [])):
                key = business_key(entity, row) if entity in MASTER_FIELDS else canonical([batch_id, index])
                written = master_rows[(entity, key)] if entity in MASTER_FIELDS else row
                self.backend.write(tenant, plan["company"], entity, key, written)
        self.backend.commit_batch(plan, plan_hash, user_id)

    def _confirmed_same_names(self, plan):
        """#952 M4 (Q-556): customer name -> business keys of the rows the owner confirmed as one group of equal
        names (DSC-019 rule `same_name`), within one file or one part. A name that also sits in another part, or
        whose group was not confirmed there, gets nothing: the owner never saw those rows side by side."""
        rows = plan["datasets"].get("Customer", [])
        if "parts" in plan:
            starts = getattr(self, "_offsets", {}).get("Customer", [])
            confirmed = {c["part"]: set(c["groups"]) for c in plan.get("part_name_confirmations", [])}
        else:
            starts, confirmed = [(1, 0)], {1: set(plan.get("owner_confirmed_distinct", []))}
        by_name = {}
        for index, row in enumerate(rows, 1):
            part = max((p for p, start in starts if start < index), default=None)
            by_name.setdefault(row.get("customer_name"), []).append((part, business_key("Customer", row)))
        groups = {}
        for name, held in by_name.items():
            parts = {part for part, _ in held}
            gid = hashlib.sha256(canonical({"entity": "Customer", "rule": "same_name", "members": [name]})
                                 .encode("utf-8")).hexdigest()  # as upstream.verify_upstream names the group
            if name and len(held) > 1 and len(parts) == 1 and gid in confirmed.get(next(iter(parts)), ()):
                groups[name] = {key for _, key in held}
        return groups

    # Q-550 (a): one opening claim in several parts. Nothing posts until every part is staged
    # and one overall check over all parts has passed; then one posting, all or nothing.

    def _begin(self, source):
        """Authenticate before reading any data; batch_id is only read for the failure log."""
        identity = self._authorize(source)
        tenant, user_id = identity["tenant_id"], identity["user_id"]
        try:
            batch_id = text(source.get("batch_id"))
        except ImportFailure:
            batch_id = ""
        return tenant, user_id, batch_id

    def _bind(self, source, tenant, user_id, batch_id, claim_only=False, capability="opening_import"):
        """Detach the caller's data and check it still names the same user and claim."""
        bounded(source)
        detached = copy.deepcopy(source)
        reauth = self._authorize(detached, required_capability=capability)
        if reauth["tenant_id"] != tenant or reauth["user_id"] != user_id or detached["tenant_id"] != tenant:
            raise ImportFailure("IMP-AUTH")
        try:
            detached_batch_id = text(detached.get("batch_id"))
        except ImportFailure as exc:
            raise at(exc, {"field": "batch_id"}) from None  # Eldon 16: as the one-file path names it
        if detached_batch_id != batch_id:
            raise ImportFailure("IMP-AUTH")
        if claim_only:
            if set(detached) != {"tenant_id", "company", "batch_id"}:
                raise ImportFailure("IMP-SCHEMA")
            text(detached["company"])
        return detached

    def _staged_plan(self, tenant, company, batch_id):
        """The overall check over all staged parts (caller holds the transaction)."""
        claim = self.backend.claim_parts(tenant, company)
        if claim is None:
            raise ImportFailure("IMP-PARTS")
        if claim["batch_id"] != batch_id:
            raise self._other_claim(tenant, company, claim)
        missing = [n for n in range(1, claim["of"] + 1) if n not in claim["parts"]]
        if missing or sorted(claim["parts"]) != list(range(1, claim["of"] + 1)):
            raise ImportFailure("IMP-PARTS", where={"missing": missing})  # Eldon 27: which parts to send
        parts = [claim["parts"][n] for n in range(1, claim["of"] + 1)]
        plan, result = prepare_parts(
            [p["source"] for p in parts], self.max_rows,
            lambda entity, key: self.backend.master(tenant, company, entity, key),
            self.backend.company_currency, confirmations=[p["confirmation"] for p in parts])
        if (plan["tenant_id"], plan["company"], plan["batch_id"]) != (tenant, company, batch_id):
            raise ImportFailure("IMP-AUTH")
        if [p["digest"] for p in parts] != plan["parts"]:
            raise ImportFailure("IMP-RECOVERY")  # a stored part no longer matches what was staged
        offsets, seen = {}, {}  # B2 item 3: where each part's rows start in the merged lists (as prepare_parts)
        for number, p in enumerate(parts, 1):
            for entity, dataset in p["source"]["datasets"].items():
                offsets.setdefault(entity, []).append((number, seen.get(entity, 0)))
                seen[entity] = seen.get(entity, 0) + len(dataset_rows(dataset))
        self._offsets = offsets
        return plan, result

    def _other_claim(self, tenant, company, claim):
        """The company's set is under another batch id: name it while it waits (caller is of that company)."""
        if self.backend.opening_posted(tenant, company, claim["batch_id"]):
            return ImportFailure("IMP-PARTS")
        return ImportFailure("IMP-PARTS-WAITING", where={"batch_id": claim["batch_id"]})

    def _failed(self, exc, tenant, batch_id, plan_hash, user_id):
        """Log the refusal like confirm and apply do, then raise only its safe code and pointers."""
        code = exc.code if isinstance(exc, ImportFailure) else "IMP-WRITE"
        self._record_failure(tenant, batch_id, plan_hash, code, user_id)
        fields = ({"duplicate": exc.duplicate, "where": exc.where, "report_counts": exc.report_counts}
                  if isinstance(exc, ImportFailure) else {})
        return ImportFailure(code, **fields)

    def stage(self, source: dict) -> dict:
        """Prevalidate one part on its own and store it under the claim. Nothing posts.

        A part with near-duplicate names is refused (IMP-REPORT) until confirm_part stores it.
        """
        tenant, user_id, batch_id = self._begin(source)
        try:
            return self._stage(self._bind(source, tenant, user_id, batch_id), tenant, user_id, batch_id)
        except Exception as exc:
            raise self._failed(exc, tenant, batch_id, None, user_id) from None

    def preview_part(self, source: dict) -> dict:
        """One part's check, its fingerprint (part_hash) and its near-duplicate groups by list, field and rows.

        No writes. The owner confirms exactly these groups with confirm_part.
        """
        try:
            tenant, user_id, batch_id = self._begin(source)
            detached = self._bind(source, tenant, user_id, batch_id)
            company = text(detached.get("company"))
            part = stage_part(detached, self.max_rows, self.backend.company_currency,
                              lambda entity, key: self.backend.master(tenant, company, entity, key))
            result = {"ok": not part["groups"], "errors": [], "part": part["number"], "of": part["of"],
                      "part_hash": part["digest"], "name_groups": part["groups"], "counts": part["counts"]}
            if part["groups"]:
                result["errors"] = [ImportFailure("IMP-REPORT", report_counts=part["report_counts"],
                                                  where={"parts": [part["number"]]}).to_dict()]
                result["errors_truncated"] = True
            return result
        except ImportFailure as exc:
            return {"ok": False, "errors": [exc.to_dict()], "errors_truncated": True}
        except (TypeError, ValueError, KeyError, ArithmeticError, RecursionError):
            return {"ok": False, "errors": [ImportFailure("IMP-SCHEMA").to_dict()], "errors_truncated": True}
        except Exception:
            return {"ok": False, "errors": [ImportFailure("IMP-WRITE").to_dict()], "errors_truncated": True}

    def confirm_part(self, source: dict, *, confirmed_by: str | None = None,
                     owner_confirmed_distinct: list[str] | tuple[str, ...] | None = None,
                     part_hash: str | None = None) -> dict:
        """The owner says the shown near-duplicate groups of this part are different records; stores the part.

        Bound to the part's fingerprint (tenant, company, claim, date, currency, part number and every row),
        to exactly its groups and to the confirming user, who needs the confirm right. Stored with the part,
        in one transaction, with who and when.
        """
        identity = self._authorize(source, required_capability="opening_import_confirm")
        tenant, user_id = identity["tenant_id"], identity["user_id"]
        try:
            batch_id = text(source.get("batch_id"))
        except ImportFailure:
            batch_id = ""
        try:
            detached = self._bind(source, tenant, user_id, batch_id, capability="opening_import_confirm")
            if (confirmed_by != user_id
                    or not isinstance(owner_confirmed_distinct, (list, tuple))
                    or not owner_confirmed_distinct
                    or not all(isinstance(gid, str) for gid in owner_confirmed_distinct)
                    or len(set(owner_confirmed_distinct)) != len(owner_confirmed_distinct)
                    or not isinstance(part_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", part_hash)):
                raise ImportFailure("IMP-CONFIRM")
            return self._stage(detached, tenant, user_id, batch_id, confirm=(sorted(owner_confirmed_distinct), part_hash))
        except Exception as exc:
            raise self._failed(exc, tenant, batch_id, part_hash, user_id) from None

    def _stage(self, detached, tenant, user_id, batch_id, confirm=None):
        """Store one checked part (and its confirmation, if any) under the claim, in one transaction."""
        with self.backend.transaction():
            part = stage_part(detached, self.max_rows, self.backend.company_currency,
                              lambda entity, key: self.backend.master(tenant, text(detached["company"]), entity, key))
            meta, number, of = part["meta"], part["number"], part["of"]
            if (meta["tenant_id"], meta["batch_id"]) != (tenant, batch_id):
                raise ImportFailure("IMP-AUTH")
            if self.backend.journal(tenant, batch_id):
                raise ImportFailure("IMP-CONFLICT")
            context = {"posting_date": meta["posting_date"], "currency": meta["currency"]}
            claim = self.backend.claim_parts(tenant, meta["company"])
            held = {}
            if claim is not None:
                if claim["batch_id"] != batch_id:
                    raise self._held_by_parts(tenant, meta["company"], claim)
                if claim["context"] != context or claim["of"] != of:
                    raise ImportFailure("IMP-CONFLICT")
                held = claim["parts"]
            if number in held and held[number]["digest"] != part["digest"]:
                raise ImportFailure("IMP-CONFLICT")  # the same part number with other content
            status = "already_staged" if number in held else "staged"
            expected = [g["id"] for g in part["groups"]]
            if confirm is not None:
                if (not expected or confirm[0] != expected
                        or not hmac.compare_digest(confirm[1], part["digest"])):
                    raise ImportFailure("IMP-CONFIRM")  # exactly the groups shown, for exactly this part
            elif expected and status == "staged":
                raise ImportFailure("IMP-REPORT", report_counts=part["report_counts"], where={"parts": [number]})
            if status == "staged":
                # Eldon 26: the claim's row limit before storing, counted under the same write lock.
                stored = sum(part_rows(p["source"]) for p in held.values())
                if stored + sum(part["counts"].values()) > self.max_rows:
                    raise ImportFailure("IMP-LIMIT")
                self.backend.stage_part(tenant, meta["company"], batch_id, context, number, of,
                                        part["digest"], detached, user_id=user_id,
                                        confirmed_groups=expected if confirm is not None else None)
        staged = sorted(set(held) | {number})
        return {"status": status, "part": number, "of": of, "staged": staged,
                "missing": [n for n in range(1, of + 1) if n not in staged], "counts": part["counts"]}

    def preview_parts(self, claim: dict) -> dict:
        """The overall check of a complete claim and its plan hash; no writes."""
        try:
            tenant, user_id, batch_id = self._begin(claim)
            detached = self._bind(claim, tenant, user_id, batch_id, claim_only=True)
            with self.backend.transaction():
                previous = self.backend.journal(tenant, batch_id)
                plan, result = self._staged_plan(tenant, detached["company"], batch_id)
                if previous and previous.get("source_digest") == plan["source_digest"]:
                    result["plan_hash"] = previous["plan_hash"]
            return result
        except ImportFailure as exc:
            return {"ok": False, "errors": [exc.to_dict()], "errors_truncated": True}
        except (TypeError, ValueError, KeyError, ArithmeticError, RecursionError):
            return {"ok": False, "errors": [ImportFailure("IMP-SCHEMA").to_dict()], "errors_truncated": True}
        except Exception:  # Eldon 27: a busy or broken store is not a wrong file
            return {"ok": False, "errors": [ImportFailure("IMP-WRITE").to_dict()], "errors_truncated": True}

    def apply_parts(self, claim: dict, *, confirmed_by: str | None = None, plan_hash: str | None = None) -> dict:
        """Post every staged part in one transaction after the overall check, or nothing."""
        tenant, user_id, batch_id = self._begin(claim)
        try:
            detached = self._bind(claim, tenant, user_id, batch_id, claim_only=True)
            company = detached["company"]
            if confirmed_by != user_id or not isinstance(plan_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", plan_hash):
                raise ImportFailure("IMP-CONFIRM")
            with self.backend.transaction():
                previous = self.backend.journal(tenant, batch_id)
                if previous:
                    if previous["plan_hash"] != plan_hash or previous["company"] != company:
                        raise ImportFailure("IMP-CONFLICT")
                    if previous["status"] != "applied":
                        raise ImportFailure("IMP-RECOVERY")
                    return {"status": "already_applied", "plan_hash": plan_hash}
                plan, preview = self._staged_plan(tenant, company, batch_id)
                if any(plan["datasets"].get(entity) for entity in OPENING_FIELDS):
                    self.backend.claim_opening(tenant, company, batch_id)
                if not hmac.compare_digest(plan_hash, preview["plan_hash"]):
                    raise ImportFailure("IMP-CONFIRM")  # any change of any part voids the approval
                try:
                    self._write(tenant, plan, plan_hash, user_id)
                except ImportFailure as exc:  # a posting refusal counts rows over all parts: give part and row
                    where = exc.where or {}
                    if where.get("rows") and "parts" not in where and where.get("list") in self._offsets:
                        raise _part_pointer(exc, self._offsets) from None
                    raise
            return {"status": "applied", "plan_hash": plan_hash}
        except Exception as exc:
            raise self._failed(exc, tenant, batch_id, plan_hash, user_id) from None

    def withdraw_parts(self, claim: dict) -> dict:
        """Drop an unposted claim in parts, recording who did it, so a corrected set can be sent."""
        tenant, user_id, batch_id = self._begin(claim)
        try:
            detached = self._bind(claim, tenant, user_id, batch_id, claim_only=True)
            with self.backend.transaction():
                if self.backend.opening_posted(tenant, detached["company"], batch_id):
                    raise ImportFailure("IMP-CONFLICT")  # this claim posted: it stays
                held = self.backend.claim_parts(tenant, detached["company"])
                if held is None:
                    raise ImportFailure("IMP-PARTS")
                if held["batch_id"] != batch_id:
                    raise self._other_claim(tenant, detached["company"], held)
                self.backend.withdraw_parts(tenant, detached["company"], batch_id, user_id)
            return {"status": "withdrawn"}
        except Exception as exc:
            raise self._failed(exc, tenant, batch_id, None, user_id) from None
