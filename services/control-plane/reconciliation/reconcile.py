"""Scheduled reconciliation, one job per tenant, provider account and module (record-ownership.md section 6;
PLT-038). Deterministic, rigid zone (ADR-0031): it decides what is proposed for the ledger.

A job reads only. It writes its own journal, raises alerts and asks the approval port to open posting proposals.
It never writes the engine, a provider, a submission attempt or a mapping, never retries, posts or reverses.
Grace period and alert age are founder decisions (section 8 point 1), so they have no defaults here."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Callable, Iterable, Protocol

MATCHED, MISSING_IN_ENGINE, MISSING_AT_PROVIDER, MISMATCH, PENDING = (
    "matched", "missing_in_engine", "missing_at_provider", "mismatch", "pending")
UNKNOWN_OUTCOME = "unknown_outcome"  # a business operation reconcile_unknown could not decide
SETTLED = "settled"  # reconcile_unknown answered completed or not_applied
DISCREPANCIES = frozenset({MISSING_IN_ENGINE, MISSING_AT_PROVIDER, MISMATCH, UNKNOWN_OUTCOME})
_CCY = re.compile(r"^[A-Z]{3}$")


class ReconcileError(Exception):
    """The run is refused and writes nothing further (fail closed)."""


@dataclass(frozen=True)
class ProviderFact:
    tenant_id: str
    account: str
    fact_type: str      # capture, refund, payout, ...
    fact_id: str        # the provider's own id
    reference: str      # our merchant reference
    amount_minor: int
    currency: str
    succeeded: bool     # terminal success as the connector contract defines it
    observed_at: int    # provider time, seconds


@dataclass(frozen=True)
class EngineRecord:
    ref: str
    amount_minor: int
    currency: str
    created_at: int


class Journal(Protocol):
    def entries(self, tenant_id: str, account: str) -> list[dict]: ...
    def verify(self, tenant_id: str, account: str) -> int: ...  # head sequence; raises on a broken chain
    def append(self, tenant_id: str, account: str, expected_head: int, entry: dict) -> int: ...


class Approvals(Protocol):
    def propose(self, tenant_id: str, proposal_id: str, detail: dict) -> None: ...  # idempotent on proposal_id


def _money(amount: object, currency: object) -> None:
    if type(amount) is not int or not isinstance(currency, str) or not _CCY.match(currency):
        raise ReconcileError("amount must be integer minor units and currency an ISO code")


def proposal_id(tenant_id: str, account: str, fact_type: str, fact_id: str) -> str:
    """Derived, never minted per run (section 6.5 rule 1): one provider fact gives at most one proposal."""
    raw = json.dumps([tenant_id, account, fact_type, fact_id], separators=(",", ":"), ensure_ascii=False)
    return "prop_" + hashlib.sha256(raw.encode()).hexdigest()


def classify(tenant_id: str, account: str, facts: Iterable[ProviderFact], mappings: dict[str, str],
             engine: dict[str, EngineRecord], now: int, grace_seconds: int) -> list[dict]:
    """Findings for one tenant and provider account. `mappings` is reference -> engine record ref (S4)."""
    if type(grace_seconds) is not int or grace_seconds < 0:
        raise ReconcileError("grace_seconds is required and must be a non-negative integer")
    out, seen = [], set()
    for f in facts:
        if (f.tenant_id, f.account) != (tenant_id, account):
            raise ReconcileError("fact of another tenant or provider account")  # bound to one, fail closed
        _money(f.amount_minor, f.currency)
        key = f"{f.fact_type}:{f.fact_id}"
        seen.add(f.reference)
        ref = mappings.get(f.reference)
        rec = engine.get(ref) if ref is not None else None
        if ref is not None and rec is None:
            result = MISMATCH  # a mapping that points at no engine record (for example after a restore)
        elif rec is None:
            result = (MATCHED if not f.succeeded
                      else PENDING if now - f.observed_at < grace_seconds else MISSING_IN_ENGINE)
        else:
            _money(rec.amount_minor, rec.currency)
            same = f.succeeded and (rec.amount_minor, rec.currency) == (f.amount_minor, f.currency)
            result = MATCHED if same else MISMATCH
        finding = {"key": key, "result": result, "reference": f.reference, "amount_minor": f.amount_minor,
                   "currency": f.currency}
        if result == MISSING_IN_ENGINE:
            finding["proposal_id"] = proposal_id(tenant_id, account, f.fact_type, f.fact_id)
        out.append(finding)
    for reference, ref in sorted(mappings.items()):
        rec = engine.get(ref)
        if reference in seen or rec is None:
            continue
        result = PENDING if now - rec.created_at < grace_seconds else MISSING_AT_PROVIDER
        out.append({"key": f"engine:{ref}", "result": result, "reference": reference,
                    "amount_minor": rec.amount_minor, "currency": rec.currency})
    return out


def run_job(tenant_id: str, account: str, module: str, findings: list[dict], now: int, journal: Journal,
            approvals: Approvals, on_alert: Callable[[str, dict], None], max_age_seconds: int) -> int:
    """Journal each finding, open proposals, then alert on every aged discrepancy; returns the new head. A broken
    chain or a lost append stops the run with nothing further written."""
    if type(max_age_seconds) is not int or max_age_seconds < 0:
        raise ReconcileError("max_age_seconds is required and must be a non-negative integer")
    head = journal.verify(tenant_id, account)
    for f in findings:
        head = journal.append(tenant_id, account, head, {**f, "module": module, "at": now})
        if f["result"] == MISSING_IN_ENGINE:  # never an automatic posting: a human approves (ADR-0027)
            approvals.propose(tenant_id, f["proposal_id"], {"account": account, "key": f["key"],
                                                            "amount_minor": f["amount_minor"],
                                                            "currency": f["currency"]})
        elif f["result"] in (MISSING_AT_PROVIDER, MISMATCH, UNKNOWN_OUTCOME):
            on_alert(f["result"], {"tenant_id": tenant_id, "account": account, "key": f["key"]})
    for aged in aged_discrepancies(journal.entries(tenant_id, account), now, max_age_seconds):
        on_alert("aged_discrepancy", {"tenant_id": tenant_id, "account": account, **aged})
    return head


def unknown_outcome_findings(keys: Iterable[str], reconcile_unknown: Callable[[str], str]) -> list[dict]:
    """Business operations left `unknown` (contract business-operations section 7): ask `reconcile_unknown` for
    each key; one it cannot decide stays a discrepancy for a human. Never a retry and never a new key."""
    out = []
    for k in keys:
        status = reconcile_unknown(k)
        if status not in _OUTCOME_RESULT:
            raise ReconcileError("reconcile_unknown gave an unexpected status")  # fail closed, never settled
        out.append({"key": f"op:{k}", "result": _OUTCOME_RESULT[status], "status": status})
    return out


# contract business-operations section 7: completed and not_applied are settled; unknown stays a discrepancy;
# in_progress settles or turns unknown by itself (engine-side rule 4), so it is re-read next run
_OUTCOME_RESULT = {"completed": SETTLED, "not_applied": SETTLED, "unknown": UNKNOWN_OUTCOME, "in_progress": PENDING}


def aged_discrepancies(entries: list[dict], now: int, max_age_seconds: int) -> list[dict]:
    """Keys whose latest finding is still a discrepancy and whose current run of discrepancies began more than
    `max_age_seconds` ago. Read from the journal, so it survives restarts of the job."""
    if type(max_age_seconds) is not int or max_age_seconds < 0:
        raise ReconcileError("max_age_seconds is required and must be a non-negative integer")
    since: dict[str, int] = {}
    latest: dict[str, dict] = {}
    for e in entries:
        k = e["key"]
        if e["result"] in DISCREPANCIES:
            since.setdefault(k, e["at"])
        else:
            since.pop(k, None)
        latest[k] = e
    return [{"key": k, "result": latest[k]["result"], "since": t, "age": now - t}
            for k, t in sorted(since.items()) if now - t > max_age_seconds]


def run_nightly(jobs: Iterable[tuple[str, str, str, Callable[[], int]]],
                on_alert: Callable[[str, dict], None]) -> dict[tuple[str, str, str], str]:
    """Run each (tenant, account, module) job on its own: one failing never stops the others."""
    status = {}
    for tenant_id, account, module, job in jobs:
        try:
            job()
            status[(tenant_id, account, module)] = "ok"
        except Exception as exc:
            status[(tenant_id, account, module)] = "failed"
            on_alert("job_failed", {"tenant_id": tenant_id, "account": account, "module": module,
                                    "error": type(exc).__name__})
    return status
