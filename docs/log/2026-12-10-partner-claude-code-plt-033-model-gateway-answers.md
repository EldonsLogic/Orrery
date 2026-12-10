# Session log: plt-033-model-gateway-answers

Date: 2026-12-10
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (builder sub-agent of the partner's coordinator)
Plan IDs: PLT-033

## Summary
Folded the founder answers of 2026-11-26 (Q-671 to Q-674, Q-679, Q-680) into the model gateway design and ADR-0053, aligned both with model-call 0.4.0 (which already carries Q-671, Q-672, Q-679 in 0.3.0 and Q-674 in 0.4.0), designed the pilot consent check, and listed five founder questions instead of choosing; docs only, no code.

## Files touched
Line numbers are in the working tree after this session (checkout from main `93d368a5`).
- docs/decisions/ADR-0053-model-gateway.md:8-23: dated amendment note (2026-12-10). Each answer quoted verbatim from open-questions with where it is folded; a "changed in substance, and why" list, including the fail-closed tightening for Egypt outside a pilot; the open founder questions listed; Status Proposed and the Approved-by line unchanged.
- docs/decisions/ADR-0053-model-gateway.md:26 (Context): binding contract 0.2.1 -> 0.4.0 (ADR-0054, ADR-0088).
- docs/decisions/ADR-0053-model-gateway.md:32 (Decision 4): late reply and overrun scope per Q-679 (only layers over their cap; one tenant's overrun never blocks the platform layer for others).
- docs/decisions/ADR-0053-model-gateway.md:33 (Decision 5): cache-hit metering (Q-672(c)), contract section 4 eligibility and key rules bind.
- docs/decisions/ADR-0053-model-gateway.md:35-38 (Decision 7): PD flags, `pd_not_allowed`, `redact` (Q-671, Q-674), pilot consent (Q-680), the hold outside a pilot, the open Egypt value, held fail closed until the founders answer (tighter than the pre-amendment text).
- docs/decisions/ADR-0053-model-gateway.md:40-45 (Decisions 9, 10): contract 0.4.0 interface; Q-672 identity, audit id and no-principal rejection; Q-673 durable refusals and stream routing.
- docs/decisions/ADR-0053-model-gateway.md:57-68 (Consequences): Q-680 decided; "Needed" list updated (answered items removed, new ones added).
- docs/architecture/model-gateway.md:7: binding contract 0.4.0; pointer to the ADR-0053 amendment for the quotes.
- docs/architecture/model-gateway.md:29-43 (section 2): no-principal security event, grant data-class ceiling, consent step, `output_schema`, durable security refusals.
- docs/architecture/model-gateway.md:65-68 (section 3.3): TTL floor and late reply now contract text (Q-679); overrun refuses only over-cap layers, per-tenant platform isolation.
- docs/architecture/model-gateway.md:82 (section 4): cache hits metered and audited (Q-672(c), PLT-037); "not built until the gap closes" removed.
- docs/architecture/model-gateway.md:88 (section 5): provider key or auth failures to the platform security stream (Q-673(c)).
- docs/architecture/model-gateway.md:94, 100, 103-111 (section 6): PD status read per contract 0.3.0, `pd_not_allowed`, redaction paragraph (Q-674, PLT-043), Q-680 table (consented pilot vs outside).
- docs/architecture/model-gateway.md:116-124: new section 6.1, pilot consent design.
- docs/architecture/model-gateway.md:128-141 (section 7): audit id answered (Q-672(b)), `actor_kind` from claims, durable and buffered security events (Q-673(b), (c)), no-principal event, kill-switch routing.
- docs/architecture/model-gateway.md:157 (section 8): `gateway_port.py` non-conformance with Q-672 restated with lines 64 and 65.
- docs/architecture/model-gateway.md:160, 168-178 (section 9, 9.1): interface 0.4.0; idempotency kept, grant ceiling, `actor_kind`, `output_schema`, envelope PD and `redact` rows.
- docs/architecture/model-gateway.md:181-193 (section 9.2): each 0.2.1 gap marked closed with its question and contract section; new item 11 (missing pilot consent reason, for Eldon).
- docs/architecture/model-gateway.md:199-221 (section 10): MG-001, MG-005, MG-006, MG-009, MG-014, MG-021 updated; new MG-022 (consent) and MG-023 (durable refusals).
- docs/architecture/model-gateway.md:223-236 (section 11): open items rewritten; item 8 lists five founder questions.

## Checks run
- `python3 scripts/check_docs.py` before and after: 0 errors, 1 warning both times (the same pre-existing broken link in docs/log/2026-12-07-eldon-claude-code-fix-601-round2.md, not touched here).
- `python3 scripts/check_repo_hygiene.py` before and after: OK.
- No code changed, so no test suite applies; no Python test pins these two documents (searched `scripts/` and the tests for the file names).

## Decisions
- None taken. Five founder questions are recorded in docs/architecture/model-gateway.md section 11 item 8 (not yet in docs/open-questions.md, which this session may not edit): (a) the region-policy value outside a consented pilot now that 0.3.0 carries PD, Q-680 against Q-10; (b) whether consent lets Egypt C3 or PD leave before a PDPC licence; (c) who records or withdraws consent, whether that is write-through, what the scope names; (d) whether the no-principal security event is durable; (e) whether an output-filter hit on another tenant's id is a cross-tenant refusal.
- Contract gap for Eldon: no refusal reason names a missing pilot consent (design section 9.2 item 11).

## Sources read
- docs/open-questions.md rows Q-671 to Q-674, Q-679, Q-680 (and Q-10, Q-84, Q-199 for context); contracts/model-call.md 0.4.0; ADR-0054; ADR-0088; docs/specs/gateway-audit-spool.md sections 3 and 6.8; the 2026-11-26 and 2026-11-27 logs that name these questions; PR #355 comments (read-only `gh pr view`). Eldon's Q-680 answer there begins "not option as proposed; allow in pilots with consent", which the open-questions row leaves out; it is now cited in the ADR amendment and design section 11 item 8a.

## Outside this session's paths (reported, not edited)
- docs/specs/gateway-audit-spool.md 6.8: does not record the Q-673(c) events beyond its security refusals yet (PLT-028 or SEC-008).
- services/operate/runtime/gateway_port.py:64-65 (Eldon): hard-codes `actor_kind="user"`, passes `principal.subject`, sets the run id as `correlation_id`; does not conform to Q-672 and contract 0.3.0.
- docs/decisions/ADR-0054-model-call-contract.md:33 still says PLT-033 designs `redact`; ADR-0088 superseded that for 0.4.0.
- docs/security/data-classification.md:39 ("Derived data inherits ... the PD tag") needs a note for the Q-674 `redact` exception.
- Cross-lane dependency for a later build: design section 6.1 puts the consent setting in the tenant's control-plane record, and `services/control-plane/` is Eldon's lane (scripts/lanes.json); a partner consent-check build row would need an Eldon-lane field (ADR-0025).

## Model and advisor calls
- Builder: Claude Opus 5.5. Advisor: 2 calls (before the first edit; before finishing, with the result saved).

## Tokens or cost
Unknown.

## Next step
Coordinator: add the five section 11 item 8 questions to docs/open-questions.md and put them to the founders; RULES 42 security review by a different model, then both founders line by line (Tier 3). Then PLT-043 (gateway `redact` check) and a consent-check build row once the founders answer item 8c.

## Fix round 1 (RULES 42 security review round 1, Claude Fable 5.2, head 31135a6a)
Builder: Claude Opus 5.5, sub-agent of the partner's coordinator. The review found no Blocker or High; six Medium and five Low, all addressed in this round. Line numbers in "Files touched" above and the statements at the old "Decisions" and "Next step" sections that the questions are "not yet in docs/open-questions.md" are now stale; this section supersedes them (the log is append-only).
- M1: "durable" now means committed to the local spool file (TX12) before the refusal returns, then forwarded by PLT-032; the spool's limits are carried over (over a limit the refusal is still sent, counted and paged); the shared-reserve crowding by routine region refusals is named as a known limit and put to Q-886. No refusal moved from durable to buffered. docs/architecture/model-gateway.md:43, :138, :139, MG-023 (:225); ADR-0053 Decision 10 (:44).
- M2: the body `correlation_id` stays the one audit id but is pattern-checked and never the only key of a stored row; a gateway-minted spool row key and a source key for non-human actors are spool-shape changes, put to Q-886. model-gateway.md:130, :140.
- M3: a missing or out-of-scope consent selects the "outside a consented pilot" column, so it refuses with the existing `region_policy_refused` (`data_class_not_allowed`), and an unreadable record with `policy_missing`, until a dedicated reason ships (section 9.2 item 11); the no-principal case is excepted at :43. model-gateway.md:43, :124, :197, MG-022 (:224); ADR-0053 :37.
- M4: consent read on every call, uncached (a later cache needs a stated maximum age, older treated as absent), never from token claims; withdrawal, in-flight calls and replays stated; a replay consent re-check is a contract question for Eldon. model-gateway.md:118, :119, :122, :197, MG-022.
- M5: pilot consent is not the data-classification D-2 opt-in; C3 follows D-2 in every market. model-gateway.md:105, :108, :123; ADR-0053 :37.
- M6: section 11 item 8 questions recorded as Q-880 to Q-884 (8a to 8e) in docs/open-questions.md, owner partner, 8a and 8b marked as needing both founders; cited in the design (:235) and ADR-0053 (:24, :38, :61).
- L1: new question Q-885 (8f): consent only for calls leaving the country, or every call; the region policy table decides what is in-country; a tenant without consent falls back only to in-country entries. model-gateway.md:120, :241.
- L2: a gateway built before PLT-043 counts every `redact` item as PD. model-gateway.md:103.
- L3: interims stated: the no-principal event buffered (spool 4.6); a filter hit on another tenant's id durable in the request (spool cross-tenant definition), buffered in the output; 8e widened to both sides. model-gateway.md:142, :143, :239, :240; Q-883, Q-884.
- L4: the meter bullet adds the cache-hit and late-reply events. model-gateway.md:129.
- L5: no plan row added. Recording the Q-673(c) events is a spool-spec change under PLT-028, routed by PLT-032; the consent check and the control-plane consent field have no row, put to the lane founders as Q-887 (8h); MG-023's provider-key and overrun part is marked pending. model-gateway.md:141, :233, :243, MG-023; ADR-0053 :61, :65.
- Q numbers: Q-880 to Q-887 checked unused on origin/main, every remote branch and the diffs of the 16 open PRs.
- Checks after the fixes: `python3 scripts/check_docs.py` 0 errors, 1 warning (the same older log); `python3 scripts/check_repo_hygiene.py` OK; `python3 scripts/check_lanes.py --base 426ef437` OK (it checks committed changes, so the uncommitted fixes are not yet covered by it).
- Advisor: 1 call in this round, before the first edit. The second call, before finishing, was refused as rate-limited, so the finished work had no advisor read; the builder re-checked it against the review instead.
- 2026-12-10, Claude Sonnet 5.5 (sub-agent of the partner's coordinator): folded both founders' answers to 8a to 8c (Q-880 to Q-882 now ANSWERED; PR #677 comments 7579091130 and 7579329726) into docs/open-questions.md, docs/architecture/model-gateway.md and docs/decisions/ADR-0053-model-gateway.md; Q-883 to Q-887 unchanged.
- 2026-12-10, Claude Sonnet 5.5 (sub-agent of the partner's coordinator): made the `pd_none` lines consistent with the 8b answer (Q-881): in an Egypt pilot only a verified `redact` item counts as not PD, a fixed rule with no new setting or reason code (MG-014 refuses with the existing `region_policy_refused`, `pd_not_allowed`); docs/architecture/model-gateway.md sections 6 and MG-014, ADR-0053 Decision 7.
- 2026-12-10, coordinator 125 (Claude Opus 5.5, advisor Opus 5.5): RULES 42 round-2 fix-check N1 (Medium) fixed: main now uses Q-855 and Q-856 for other questions, so this PR's eight partner questions moved from Q-855 to Q-862 to Q-863 to Q-870 (same order, plus 8) in open-questions, the gateway design, ADR-0053 and this log. PR comments written before this commit cite the old numbers. N2 and N3 (Low) left open.
- 2026-12-10, coordinator 125 (Claude Opus 5.5, advisor Opus 5.5): Eldon's PR #687 took Q-863 at the same time, so this PR's eight questions moved again, from Q-863 to Q-870 to Q-880 to Q-887 (same order, plus 17), a block clear of other open PRs. Earlier log lines and PR comments cite the old numbers.
- 2026-12-10, Claude Sonnet 5.5 (sub-agent of the partner's coordinator): Fix round 2 (Eldon's review at 6f0b01ae). (1) Design section 6 and ADR-0053 Decision 7 now say an item carrying neither `pd` nor `pd_none` counts as PD. (2) Eldon's 8d and 8e answers recorded as "Eldon 2026-12-10: durable; partner to confirm", with the interim now durable; Q-883 and Q-884 stay open. (3) Design 9.2 item 11 records Eldon's answer: a closed missing-consent reason in the next contract minor, existing reasons until then. (4) Eldon's replay answer recorded (a replay re-checks consent and is refused if it was withdrawn); no row in Q-880 to Q-887 covers it. (5) The "verified `redact`" rule is limited to conversation items, and MG-014 no longer says "verified `pd_none`". contracts/ untouched: replay consent and the missing-consent reason go to the next contract minor, partner to confirm.
- The renumber commits 581b08a9 and 6f0b01ae edited older lines of this log in place to the new question numbers, including the "Q numbers ... checked unused" line, which first named Q-855 to Q-862.
