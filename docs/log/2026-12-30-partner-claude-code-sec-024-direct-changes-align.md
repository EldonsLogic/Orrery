# Session log: sec-024 direct changes, wording aligned with ADR-0184 round 4

Date: 2026-12-30
Author: partner
Tool and model: claude-code / claude-opus-5-5 (author; sub-agent of the partner's coordinator). Three passes, two advisor calls each.
Plan IDs: SEC-024

## Summary
Wording only, on ADR-0185. It brings the text in line with ADR-0184 at `89af1552` (#1185, its round 4) and closes the open points of the round 2 fix-check (2 Medium, 4 Low) and the points Eldon's side wrote on #1184 against `e4b33220`. No new rule is decided; one cost is a founder question (1.4 and Consequences). One design point that would be new (how the writer gets and checks the digest key) is written as an open point, not designed.

## Files touched
- `docs/decisions/ADR-0185-direct-changes-and-the-drift-checks-own-identity.md`:
  - 1.3: only an aborted number is skipped; a try that came too late may share its number (ADR-0184 1.2).
  - 1.4: ADR-0184 pinned at `89af1552`, which carries the three fields. The new number is taken above entries whose signature verifies. A deletion's tombstone is marked. Whether an entry counts is ADR-0184 1.3 alone, never its number. An open attempt does not stop the due `deny_pending` step.
  - 1.5: R and E are entries that count; a store signature, not a sink entry, gives the first mismatch row; the writer's own abort only where ADR-0184 2.3 allows it; deletion and first Owner ways out.
  - 1.6: a drift entry holds a number only when its signature verifies.
  - 1.7: "finds a mismatch" instead of "fails"; an unverifiable sink entry is an honest fence; an unreachable key service, sink or database refuses and retries; the mark, then the drift limit, deny meanwhile. A stolen drift identity reaches Q-661 only through a mark a restore or failover loses.
  - 1.8 and Consequences (b): both records hold the stricter rule for a lost confirmed closing or reopening; a lost unconfirmed step is an open attempt (abort, then `set_serving`).
  - 1.11, 1.12: ways out for a deletion and a first Owner; the stolen drift identity row; a step prepared before a sink outage ends as the crash row; "lost a confirmed step".
  - 2.4, 2.5: the digest key's delivery is an open point; the key service is in the "not finished" list.
  - Consequences (a): the main cases besides a hard crash (ADR-0184 section 7 default, a sink down past the time limit), with ADR-0184's end tables as the full list.
  - Needs, founder questions and Supersedes (:187 with the mark and failover, :184 digest key, :195 `bump_epoch` refused and retried when a check cannot be completed).

## Second pass (same session log, effort high)
Wording only, against the open points of the review of #1185 at `89af1552` that fall on ADR-0185 (its finding 1 and the list of places where the two records still differ).
- 1.3: a number is skipped only when every entry that carries it was aborted or came too late; `deprovision_tenant` does not move `step_seq` and its tombstone is marked.
- 1.4: "builds on" is defined once, in ADR-0184 1.2's words (the newest confirmed state); a marked entry carries the digest of the state after its step; a tombstone is compared by ADR-0184 2.2.
- 1.4, new bullet: which steps ADR-0087 already gives an audit record in the same transaction (version steps, `bump_epoch`, `set_serving`, `rebind_subject`, a refusal with its `refused` row), and for which it names none with the attempt id (`confirm_sync`, `mark_outbox`, the timed `deny_pending` step, `rekey_blind_index`, `register_roles`, an accepted `record_apply`, a writing `precheck_apply`). Not decided here: a question for both founders (Consequences), with its cost until answered.
- 1.5 and 1.11: "built on the newest confirmed state before it"; the writer confirms an open E only when the store holds it; the row reference names its row instead of "the third row"; a sink entry that does not verify closes the tenant with a security event under ADR-0184 section 5, and is no mismatch of the signed set.
- 1.7: the way out for a sink entry that does not verify; a found mismatch is recorded at once, apart from an open attempt (the look under both locks) and a check that overlaps an honest write.
- 1.8: the sentence on the stricter rule moved next to the rule it names.
- 1.9: a sink tombstone means one that counts; a confirmed one with live rows is recorded at once, an open one gets the look under both locks; both are finished, never aborted; a deletion that lands between the two reads must raise no event (ADR-0087:195); how the run knows is open.
- 1.12: the commit-then-crash row says what happens for a step without such an audit record.

## Third pass (same session log)
Wording only, against the pre-push check of this round by the reviewing model (1 Medium, 6 Low, and the text of the commit, PR and reply). No new rule is decided.
- 1.5, open E row: if, once the writer has looked under ADR-0184's locks, the store does not hold E, nothing is confirmed and it is a mismatch: no re-sign, and the tenant waits for Q-661. 1.4 (the audit-record bullet), 1.4 (the hold) and 1.11 now say the same: an open attempt the store lacks gives an honest fence only while the store is still at R.
- 1.4: ADR-0087 names none with the attempt id for the seven steps (it audits the narrowing that `register_roles` makes); Consequences: the cost is the id, plus a line where none is written yet.
- 1.5 and 1.7: a sink entry that does not verify ends with `set_serving` only when the store does not hold its attempt; otherwise Q-661 (ADR-0184 section 5).
- 1.7: a found mismatch fences at once without waiting for the other checks; only when none has found one and one cannot be completed is the step refused and retried. Supersedes :195 says so.
- 1.9: a deletion between the two reads must raise no event; how the run knows is open.
- Supersedes: a row for the reading of ADR-0087:210, narrower than its words for an open sink tombstone only (it waits for the writer's look; a confirmed one is recorded at once).
- 1.12: the rows changed since fix round 2 are named.

## Checks
- check_docs 0 errors (1 older warning in a 2026-12-07 log), check_repo_hygiene OK, scan_secrets 0 hits, check_plan_independence OK.

## Not done
- Nothing pushed by this session; the coordinator decides.
- ADR-0087 read only at the lines cited; ADR-0184 read in full at `89af1552` in the second pass.
- How a drift run sees that a check overlapped an honest deletion is not designed here (ADR-0087:195 gives the rule only).
