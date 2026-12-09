# ADR-0084: Contract minor versions from the GOV-075 answers

Status: Proposed
Owner: eldon
Approved by: pending (the founder answers below were delegated to Claude Opus 5.5 on 2026-11-26; partner to confirm Q-302 and Q-308). Tier 3: touching `/contracts` needs Eldon's line-by-line review and a security review before acceptance.

## Context
GOV-075 answered open questions Q-180, Q-232, Q-256, Q-261, Q-262, Q-302, Q-308, Q-341, Q-372, Q-390, Q-424 and Q-612 with safe defaults. Each needs an additive contract change, and contracts/README.md rule 2 requires one ADR that links the diff. This ADR is that record (PLT-036). All changes are backward-compatible additions; consumers that ignore the new fields behave as before.

## Decision
| Contract | Version | Change | Questions |
|---|---|---|---|
| Tool API (tool-api.md) | 0.3.2 to 0.4.0 | Request fields `propose` and `tainted` (section 4.1); the Tool API itself refuses agent-class R3 and R4 calls always (ADR-0048), and agent-class R2 calls and tainted calls at R1 or above without a recorded approval (an R2 confirmation is not an approval); error codes `unauthenticated` (401), `payload_too_large` (413, `details.limit`) and `audit_unavailable` (503, retryable, only for a failed local audit volume or backlog over its cap) with the HTTP binding; chat codes referenced as catalog entries (section 7.0) | Q-232, Q-256, Q-302, Q-612, Q-261 |
| Error catalog | 0.3.0 to 0.4.0 (0.3.0 went to the eight `report_*` entries of OPR-029, merged first) | New class `chat` and nine `chat_*` entries including `chat_rate_limited` and `chat_limit_unavailable`; Arabic text stays `unreviewed` (ADR-0033) | Q-261 |
| Event stream (events.md) | 0.3.0 to 0.4.0 (0.3.0 went to the ADR-0078 messaging types, merged first) | Register `chat.message_received`, `chat.message_sent`, `chat.rate_limited`; `memory.read`, `.listed`, `.confirmed`, `.deleted`, `.erased`, `.tenant_erased`, `.write_quarantined`; the OPR-022 memory admin and purge audit types `memory.admin_listed`, `.admin_revealed`, `.admin_reveal_limited`, `.purge_halted`, `.purge_override`, `.purge_override_used` and the platform notice `memory.store_clock_missing` (Q-845, data exactly as the memory service emits it); `component_request.created`, `.approved`, `.rejected`, `.superseded`; document `data.amended_from_id` (a `rec_` surrogate id, never an engine name, ADR-0016) on `<entity>.created` | Q-262, Q-390, Q-424, Q-308, Q-845 |
| Component manifest | 0.2.0 to 0.3.0 | Optional `capabilities` (`networkHosts`, `secrets`, `filesystem`) that the SEC-010 analyser compares code against, where anything undeclared fails and an absent block declares nothing; optional `fields` on entity artifacts (their complete field set) | Q-180, Q-341 |
| Blueprint schema | 0.12.0 to 0.13.0 (0.8.0 to 0.12.0 went to BPL-055, BPL-066, BPL-081 and the BPL-066 follow-up, merged first; 0.11.0 is skipped) | Typed `money` ($defs: decimal-string `amount` plus ISO `currency`) and an optional `money` property on a guard, used for approval thresholds; untyped `value` stays valid and is read as major units of the company currency, labelled as assumed | Q-372 |

Services/operate also gets one fail-closed line: the catalog validator accepts class `chat`, and `build_error` refuses to build a Tool API domain block from a chat entry.

While the major version is 0, minor bumps may break (contracts README rule 1). None of these do.

## Alternatives rejected
- Keep chat codes in `services/operate/chat/errors.py`: two sources of customer text, against ADR-0036.
- Make `capabilities` and `fields` required now: breaks every existing manifest; revisit at 1.0.
- A separate chat error catalog file: Eldon's answer to Q-261 chose the one catalog.
- Ship the tool-api, events and schema changes as separate PRs: one decision, one record.

## Consequences
- Follow-ups need their own rows: the Tool API gateway enforcing section 4.1 (OPR-004), the sink and `chat/errors.py` reading the registry and catalog, `web/app` mapping `chat_*` (Q-261; both in OPR-022), the compiler reporting unmapped fields (Q-341), the SEC-010 analyser reading `capabilities` (Q-180), the web threshold view (Q-372).
- This PR changes `/contracts`, so it is Tier 3 itself (human line-by-line and security review, AGENTS.md). The gateway enforcement in OPR-004 is a second Tier 3 review in its own PR.
- Blueprint 0.6.0 and 0.7.0 shipped on main with BPL-053 and BPL-054 (ADR-0079), events 0.2.0 with OPR-013 (ADR-0064), and events 0.3.0 with the ADR-0078 messaging types (`message.*`, `consent.*`, `meter.message_sent`, DSC-022), so these event types take events 0.4.0, the next number neither main nor an open PR claims. Blueprint 0.8.0 and 0.9.0 stay with BPL-055 (#398, which carries BPL-066 from #412) 0.10.0 with BPL-081 (#532), as the partner settled on 2026-12-08, and 0.12.0 with the BPL-066 follow-up (#616), all merged first, so `money` takes Blueprint 0.13.0, the next number neither main nor an open PR claims; 0.11.0, first reserved for `money`, is skipped. A money guard whose currency differs from the compared amount never passes; the compiler row for Q-372 enforces that, this schema only types the value.
- The Q-261 cutover is tracked by OPR-022, so the catalog text and the runtime text are two sources only until that row is done.

## Supersedes
none
