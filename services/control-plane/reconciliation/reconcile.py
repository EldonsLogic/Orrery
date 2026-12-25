"""Scheduled reconciliation, one job per tenant, provider account and module (record-ownership.md section 6;
PLT-038). Deterministic, rigid zone (ADR-0031): it decides what is proposed for the ledger.

A job reads only. It writes its own journal, raises alerts and asks the approval port to open posting proposals.
It never writes the engine, a provider, a submission attempt or a mapping, never retries, posts or reverses.
Grace period, clock skew and alert age are founder decisions (section 8 point 1), so they have no defaults here;
the scheduler (`scheduler.py`) holds cautious placeholder defaults in its config.

Not built here: approval-inbox items for `missing_at_provider`, `mismatch` and stuck unknowns (only alerts), a
resolution entry that lets a person close a discrepancy, and section 6.5 rule 3 (rejected proposals and expiry
rounds)."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Callable, Iterable, Protocol

MATCHED, NO_EFFECT, MISSING_IN_ENGINE, MISSING_AT_PROVIDER, MISMATCH, PENDING = (
    "matched", "no_effect", "missing_in_engine", "missing_at_provider", "mismatch", "pending")
UNKNOWN_OUTCOME = "unknown_outcome"  # a business operation reconcile_unknown could not decide
SETTLED = "settled"  # reconcile_unknown answered completed or not_applied
OPERATION = "op:"  # starts the journal key of a business operation
# What starts the journal keys that are not `fact_type:fact_id`: an operation, an engine record without a fact, a fact
# that cannot be named. No fact type may be one of them or hold a colon, so two keys are never the same by accident.
RESERVED_TYPES = frozenset({OPERATION[:-1], "engine", "invalid"})
# R-OUTBOX (`outbox_check.py`, section 4.5)
CLEAR, OUTBOX_AGED, DEAD_LETTER, SEQUENCE_GAP = "clear", "outbox_aged", "dead_letter", "sequence_gap"
DISCREPANCIES = frozenset({MISSING_IN_ENGINE, MISSING_AT_PROVIDER, MISMATCH, UNKNOWN_OUTCOME, OUTBOX_AGED,
                           DEAD_LETTER, SEQUENCE_GAP})
RESULTS = DISCREPANCIES | {MATCHED, NO_EFFECT, PENDING, SETTLED, CLEAR}
_CCY = re.compile(r"[A-Z]{3}")
# Fact types with a matching rule (section 6.2). Refunds, disputes and payouts match on their own provider id
# against their own engine entry; until those rules exist every other type is a mismatch for a human.
MATCHABLE = frozenset({"capture"})
# The submission-attempt states (section 5) under which a posting proposal opens; under every other one, and under a
# state we do not know, it is held (section 6.5 rule 3).
ATTEMPT_SETTLED = ("applied", "failed")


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
    succeeded: bool     # the provider says the operation took effect
    final: bool         # the provider state is terminal as the connector contract defines it
    observed_at: int    # provider time, seconds


@dataclass(frozen=True)
class EngineRecord:
    ref: str
    amount_minor: int
    currency: str
    created_at: int


@dataclass(frozen=True)
class JournalState:
    """What a run read from its journal, and the head it read it at; `run_job` appends only from that head."""
    head: int
    claims: dict = field(default_factory=dict)       # engine record ref -> key of the capture that matched it
    first_money: dict = field(default_factory=dict)  # fact key -> (amount_minor, currency) first journaled as final
    open_ops: dict = field(default_factory=dict)     # module -> business-operation keys not settled in the journal


class Journal(Protocol):
    def entries(self, tenant_id: str, account: str) -> list[dict]: ...
    def verify(self, tenant_id: str, account: str) -> int: ...  # head sequence; raises on a broken chain
    def append(self, tenant_id: str, account: str, expected_head: int, entry: dict) -> int: ...


class Approvals(Protocol):
    def propose(self, tenant_id: str, proposal_id: str, detail: dict) -> None: ...  # idempotent on proposal_id


def _money_ok(amount: object, currency: object) -> bool:
    return type(amount) is int and amount >= 0 and isinstance(currency, str) and bool(_CCY.fullmatch(currency))


def _nonneg_int(name: str, value: object) -> int:
    if type(value) is not int or value < 0:
        raise ReconcileError(f"{name} is required and must be a non-negative integer")
    return value


def proposal_id(tenant_id: str, account: str, fact_type: str, fact_id: str) -> str:
    """Derived, never minted per run (section 6.5 rule 1): one provider fact gives at most one proposal."""
    raw = json.dumps([tenant_id, account, fact_type, fact_id], separators=(",", ":"))  # ASCII: no encode error
    return "prop_" + hashlib.sha256(raw.encode()).hexdigest()


def read_state(journal: Journal, tenant_id: str, account: str) -> JournalState:
    """Verify the chain and read claims, first final amounts and open operations at one head."""
    head = journal.verify(tenant_id, account)
    claims, first_money, ops = {}, {}, {}
    for e in journal.entries(tenant_id, account):
        if e.get("claim") and e.get("engine_ref"):
            claims.setdefault(e["engine_ref"], e["key"])
        # an amount that is not final yet may still change at the provider (a part of it is captured, for example)
        if e.get("final") and e.get("fact_type") and _money_ok(e.get("amount_minor"), e.get("currency")):
            first_money.setdefault(e["key"], (e["amount_minor"], e["currency"]))
        if e["key"].startswith(OPERATION):
            ops[(e.get("module"), e["key"].removeprefix(OPERATION))] = e["result"]
    open_ops: dict = {}
    for (module, key), result in ops.items():
        if result != SETTLED:
            open_ops.setdefault(module, []).append(key)
    return JournalState(head, claims, first_money, open_ops)


def _fact_ok(f: ProviderFact) -> bool:
    return (_money_ok(f.amount_minor, f.currency) and type(f.succeeded) is bool and type(f.final) is bool
            and type(f.observed_at) is int and isinstance(f.reference, str))


def classify(tenant_id: str, account: str, facts: Iterable[ProviderFact], mappings: dict[str, str],
             engine: dict[str, EngineRecord], attempts: dict[str, str], now: int, grace_seconds: int,
             skew_seconds: int, state: JournalState) -> list[dict]:
    """Findings for one tenant and provider account.

    `mappings` is reference -> engine record ref (S4) and `attempts` is reference -> submission-attempt state (S5),
    both read only. The caller passes only the mappings of records inside the read window: every unclaimed mapping
    passed in with no fact becomes `missing_at_provider` after the grace period.
    An engine record is claimed for good by the one successful capture that matched it (`state.claims`); another
    capture on it is a mismatch in any later window. A fact whose amount or currency is not the one first journaled as
    final is a mismatch on every run, because an open proposal shows the first one. A bad field is a mismatch for that
    fact only, and its record gets no second finding."""
    _nonneg_int("grace_seconds", grace_seconds)
    _nonneg_int("skew_seconds", skew_seconds)
    if type(now) is not int:
        raise ReconcileError("now must be integer seconds")
    claims = dict(state.claims)
    out, covered, seen, conflicted = [], set(), {}, set()
    base = {"tenant_id": tenant_id, "account": account}
    for i, f in enumerate(facts):
        if (f.tenant_id, f.account) != (tenant_id, account):
            raise ReconcileError("fact of another tenant or provider account")  # bound to one, fail closed
        named = all(isinstance(x, str) and x for x in (f.fact_type, f.fact_id)) \
            and ":" not in f.fact_type and f.fact_type not in RESERVED_TYPES
        key = f"{f.fact_type}:{f.fact_id}" if named else f"invalid:{i}"
        if key in seen:
            if seen[key] != f:
                conflicted.add(key)  # one provider id with two contents: for a human, on every run
            continue  # the same fact on overlapping pages counts once
        seen[key] = f
        finding = {**base, "key": key}
        ok = named and _fact_ok(f)
        if ok:
            finding.update(reference=f.reference, fact_type=f.fact_type, fact_id=f.fact_id,
                           amount_minor=f.amount_minor, currency=f.currency, succeeded=f.succeeded, final=f.final)
        elif isinstance(f.reference, str) and f.reference in mappings:
            covered.add(mappings[f.reference])
        ref = mappings.get(f.reference) if ok and f.reference else None
        rec = engine.get(ref) if ref is not None else None
        claim = False
        if not ok or not f.reference or f.fact_type not in MATCHABLE or f.observed_at > now + skew_seconds:
            result = MISMATCH  # bad field or type, no reference of ours, no rule for the type, a future provider time
        elif state.first_money.get(key, (f.amount_minor, f.currency)) != (f.amount_minor, f.currency):
            result = MISMATCH  # the provider changed an amount it had already reported
        elif ref is not None and rec is None:
            result = MISMATCH  # a mapping that points at no engine record (for example after a restore)
        elif not f.final:
            # not finished at the provider: re-read next run, and for a human once the grace period is over (6.1)
            result = PENDING if now - f.observed_at < grace_seconds else MISMATCH
        elif rec is None:
            if f.reference not in attempts:
                result = MISMATCH  # a reference we never issued (section 5 rule 2), also when it was declined
            elif not f.succeeded:
                result = NO_EFFECT  # declined or failed: nothing to post, and never a `matched` for its attempt
            elif now - f.observed_at < grace_seconds:
                result = PENDING
            else:
                result = MISSING_IN_ENGINE
                finding["proposal_id"] = proposal_id(tenant_id, account, f.fact_type, f.fact_id)
                if attempts[f.reference] not in ATTEMPT_SETTLED:
                    finding["proposal_held"] = True  # no round opens while the attempt is unsettled (6.5 rule 3)
        elif not f.succeeded:
            result = MISMATCH  # a failed capture with an engine record
        elif claims.get(ref, key) != key:
            result = MISMATCH  # a second capture on one record, in this or any earlier run, or a shared mapping
        elif _money_ok(rec.amount_minor, rec.currency) and \
                (rec.amount_minor, rec.currency) == (f.amount_minor, f.currency):
            result = MATCHED
            claim = ref not in claims
            claims[ref] = key
        else:
            result = MISMATCH  # a wrong amount never claims the record
        finding["result"] = result
        if ref is not None:
            covered.add(ref)  # the fact's finding already covers this mapping
        if rec is not None:
            finding["engine_ref"] = ref
        if claim:
            finding["claim"] = True
        out.append(finding)
    for finding in out:
        if finding["key"] in conflicted:
            if finding.pop("claim", False):
                del claims[finding["engine_ref"]]
            finding.pop("proposal_id", None)
            finding.pop("proposal_held", None)
            finding["result"] = MISMATCH
    for reference, ref in sorted(mappings.items()):
        if ref in covered or ref in claims:
            continue
        covered.add(ref)
        rec = engine.get(ref)
        if rec is None or not _money_ok(rec.amount_minor, rec.currency) or type(rec.created_at) is not int:
            # a mapping to no engine record, or a record we cannot read, with no fact either: a mismatch (6.1)
            out.append({**base, "key": f"engine:{ref}", "result": MISMATCH, "reference": reference,
                        "engine_ref": ref})
            continue
        result = PENDING if now - rec.created_at < grace_seconds else MISSING_AT_PROVIDER
        out.append({**base, "key": f"engine:{ref}", "result": result, "reference": reference, "engine_ref": ref,
                    "amount_minor": rec.amount_minor, "currency": rec.currency})
    return out


def _check_finding(tenant_id: str, account: str, f: dict) -> None:
    if f.get("result") not in RESULTS:
        raise ReconcileError("finding with a result outside the known set")
    if (f.get("tenant_id"), f.get("account")) != (tenant_id, account):
        raise ReconcileError("finding of another tenant or provider account")
    if f["result"] == MISSING_IN_ENGINE and f.get("proposal_id") != proposal_id(
            tenant_id, account, f.get("fact_type"), f.get("fact_id")):
        raise ReconcileError("proposal id does not derive from this tenant, account and fact")
    if any(type(n) is not int for n in f.get("figures", {}).values()):
        raise ReconcileError("the figures of an alert are whole numbers only")


def run_job(tenant_id: str, account: str, module: str, findings: list[dict], state: JournalState, now: int,
            journal: Journal, approvals: Approvals, on_alert: Callable[[str, dict], None],
            max_age_seconds: int) -> int:
    """Journal each finding, open proposals, then alert on every aged discrepancy; returns the new head. Appends
    start from `state.head`, the head the findings were classified against, so an overlapping run that appended
    first stops this one. A broken chain, a lost append or a finding not bound to this tenant and account (or with
    an unknown result) stops the run before it writes."""
    _nonneg_int("max_age_seconds", max_age_seconds)
    for f in findings:
        _check_finding(tenant_id, account, f)
    if journal.verify(tenant_id, account) != state.head:
        raise ReconcileError("journal head moved since the findings were classified")
    head = state.head
    for f in findings:
        head = journal.append(tenant_id, account, head, {**f, "module": module, "at": now})
        detail = {"tenant_id": tenant_id, "account": account, "key": f["key"]}
        if f["result"] == MISSING_IN_ENGINE and f.get("proposal_held"):
            on_alert("proposal_held", detail)
        elif f["result"] == MISSING_IN_ENGINE:  # never an automatic posting: a human approves (ADR-0027)
            approvals.propose(tenant_id, f["proposal_id"], {"account": account, "key": f["key"],
                                                            "amount_minor": f["amount_minor"],
                                                            "currency": f["currency"]})
        elif f["result"] in DISCREPANCIES:
            on_alert(f["result"], {**f.get("figures", {}), **detail})
    own = [e for e in journal.entries(tenant_id, account) if e.get("module") == module]  # chain shared by modules
    for aged in aged_discrepancies(own, now, max_age_seconds):
        on_alert("aged_discrepancy", {"tenant_id": tenant_id, "account": account, **aged})
    return head


# contract business-operations section 7: completed and not_applied are settled; unknown stays a discrepancy;
# in_progress settles or turns unknown by itself (engine-side rule 4), so it is re-read next run
_OUTCOME_RESULT = {"completed": SETTLED, "not_applied": SETTLED, "unknown": UNKNOWN_OUTCOME, "in_progress": PENDING,
                   "not_found": UNKNOWN_OUTCOME}


def unknown_outcome_findings(tenant_id: str, account: str, module: str, keys: Iterable[str], state: JournalState,
                             reconcile_unknown: Callable[[str], str]) -> list[dict]:
    """Business operations left `unknown` (contract business-operations section 7): ask `reconcile_unknown` for
    each key; one it cannot decide stays a discrepancy for a human. Never a retry and never a new key. `keys` are the
    ones the engine lists; those this module still has open in its journal are asked too, because the engine no longer
    lists one it settled for a run that was then cut off before it journaled the answer. (One that was asked for the
    first time in such a run leaves no entry; the engine keeps its outcome under its key.) A key whose
    answer is `not_found`, unexpected or an error is a discrepancy for that key only, never settled; the other
    keys still get their findings. Only a fixed word is journaled, never the raw answer."""
    out = []
    for k in dict.fromkeys([*keys, *state.open_ops.get(module, [])]):
        try:
            status = reconcile_unknown(k)
        except Exception:
            status = "error"
        if not isinstance(status, str) or status not in _OUTCOME_RESULT and status != "error":
            status = "unexpected"
        out.append({"tenant_id": tenant_id, "account": account, "key": f"{OPERATION}{k}",
                    "result": _OUTCOME_RESULT.get(status, UNKNOWN_OUTCOME), "status": status})
    return out


def aged_discrepancies(entries: list[dict], now: int, max_age_seconds: int) -> list[dict]:
    """Keys still in discrepancy whose current run of discrepancies began more than `max_age_seconds` ago. Read
    from the journal, so it survives restarts of the job. `pending` neither starts nor ends a run; a finding that
    settles an engine record also clears that record's `engine:<ref>` key."""
    _nonneg_int("max_age_seconds", max_age_seconds)
    since: dict[str, int] = {}
    latest: dict[str, dict] = {}
    for e in entries:
        k = e["key"]
        if e["result"] in DISCREPANCIES:
            since.setdefault(k, e["at"])
            latest[k] = e
        elif e["result"] != PENDING:
            since.pop(k, None)
            if e.get("engine_ref") and e["result"] == MATCHED:
                since.pop(f"engine:{e['engine_ref']}", None)
    return [{"key": k, "result": latest[k]["result"], "since": t, "age": now - t}
            for k, t in sorted(since.items()) if now - t > max_age_seconds]
