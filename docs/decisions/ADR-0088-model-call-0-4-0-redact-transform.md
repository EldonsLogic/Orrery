# ADR-0088: Model-call 0.4.0, the `redact` transform

Status: Proposed
Owner: eldon
Approved by: partner accepted the redact design as the gateway contract ("i agree", sayegh9, PR 494 comment, 2026-12-04); Tier 3 line-by-line review by Eldon (PR 494, 2026-12-04); security review by a different model pending (RULES 42)

## Context
[ADR-0054](ADR-0054-model-call-contract.md) (Proposed) froze model-call 0.3.0 and said the `redact` transform "is not in 0.3.0; PLT-033 designs it". Q-674 (founder answer, 2026-11-26) says only a deterministic, reviewed step, never a model, may clear a personal-data (PD) tag. PLT-041 builds that step. The change touches [contracts/model-call.md](../../contracts/model-call.md) and its schema, so contracts/README.md rule 2 and RULES 19 require a record. ADR-0054 is also being edited by another open PR (PLT-042), so this is a separate ADR that extends it rather than a second in-place edit of the same file. Review: PR 494 (partner review of 2026-12-04, Medium 1).

## Decision
1. Contract version 0.4.0 of `model-call` adds `transform: "redact"` to conversation items. The schema accepts `contract_version` `0.3.0` and `0.4.0` side by side; `redact` is valid only under `0.4.0`. The schema `$id` is `urn:platform:contract:model-call:0.4.0`.
2. A `redact` item must carry `parents` (the source item) and `pd_none`, and must not carry `pd`. Its `source` ends with `redact:<profile id>`; `data_class` and `trust` are unchanged (redacting clears the PD tag only, and redacted output of untrusted content stays untrusted).
3. Tightening of 0.3.0, a deliberate break allowed while the major is 0: an item with `parents` and `pd_none` now needs `transform: redact`. A 0.3.0 request that relied on the old rule fails the schema with `invalid_request`. A contract test pins this under both versions.
4. The step is `services/operate/runtime/redact.py`: plain deterministic code, no model, no network, no randomness; it denies by default.
   - Reviewed per-tool profiles in a read-only registry (`PROFILES`); the caller never supplies a field list. Adding or widening a profile is a Tier 3 change with fixtures.
   - Typed fields only (number, bool, ISO date, internal reference, closed string set); no arrays; keys outside the profile are not kept.
   - Every number token in the raw document is scanned, including in dropped fields; anything shaped like an identifier (8 or more digits, phone, IBAN, email, Arabic-Indic and fullwidth digits) refuses the whole item.
   - The output is rebuilt from a fixed field list and re-checked by the same verifier; any refusal, parse failure or doubt leaves the item PD.
5. `pd_none` after redaction means "no direct identifier found by a reviewed deterministic step". It does not mean anonymised: a combination of kept fields can still identify a person, and values split across two kept fields are scanned per field. Legal sufficiency under KSA PDPL, UAE PDPL and Egypt Law 151/2020 is UNVERIFIED.
6. The gateway must treat a `redact` item it cannot verify as PD. The partner accepted this design as the gateway contract and adds a partner-lane plan row for the gateway's own check, including how it gets the reviewed profiles (shared file, or a copy with a parity test). Until then only the fake port in `services/operate/runtime/model_call_fake.py` enforces it.
7. Added 2026-12-24 (contract 0.6.0, PLT-046 in plan row OPR-004; Eldon's item 12 on PR 490). This replaces "values split across two kept fields are scanned per field" (item 5) for number fields, and the known limit on money totals below.
   - Each number field has reviewed bounds: lowest and highest value, and how many digits may follow the decimal point. The number fields of one item hold at most 7 digits together before their points.
   - Only the digits before the decimal point are counted, so `123456.78` passes and `10000000.00` is refused. The two decimals of a total are therefore not part of the count, and digits across a total, its decimals and another field can still add up to eight or more (`55512.34` with 5 lines). To be accepted at the line-by-line review of PR #1004.
   - An order whose total and line count need more than 7 digits together is refused and stays PD: with a line count, every total of 1,000,000 or more, and from 100,000 when the line count has two digits. The digits of an internal reference (`ord_1042`) and of a date are not counted: a usual order would never pass.
   - `source` is scanned in the step and in its check. One value shaped like the platform's audit id (`aud_` and a version 4 UUID in hex) is left out: the real ids are random, and 78 percent of 20,000 generated ones looked like an identifier. The shape narrows accidents; it does not stop a caller that builds one on purpose.
   - The scan works on a copy that leaves out every character that shows nothing or only marks another one: Unicode categories C and M, the letters and symbols that are blank, and the tatweel. It reads the Arabic comma, thousands and decimal signs as separators, and several separators in a row as one (`055 - 123 - 4567` passed before). The source text is never changed.
   - `role`, `turn`, `data_class` and `flags` must be the closed types of the contract, and a flag holds no number. `parents` are not scanned, because random ids often look like a number: the caller may pass only ids the host made.
   - An unknown refusal reason raises an error; the `assert` that checked it is dropped by `python -O`.
8. Added 2026-12-25 (contract 0.6.1, follow-ups of the two reviews of PR #1004). Where it differs, this replaces decision 7.
   - **Line count.** When the digits of the total and the line count do not fit together, the step leaves the line count out and the item passes with its total. The profile marks such a field (`spare`); any other field still refuses. Eldon, 2026-12-26, about 23:09Z, asked "Do these nine points stand as they are?", answered "Yes to all 9" ([#950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8105903731)). Point 4 of that table: "If the number of lines doesn't fit an invoice's total, the AI gets only the total." What it means: "The AI knows a little less, but it isn't blocked." Partner: open.
   - **Copied labels.** `source`, `content_id` and `parents` must have the type of the contract's schema, the profile tag of `source` included. So a `source` in Arabic script, or longer than 256 characters, refuses the step; the schema refused such a request already. `content_id` and `parents` are still not scanned for numbers. A parent or a flag that stands there twice, and an item that is its own parent, refuse the step.
   - **Scan.** Everything between two digits that is neither a letter nor a digit is a separator (before, a list: `0551:234:567` passed). Email addresses are looked for before and after the hidden characters are removed, and also with a blank beside the at sign when a domain name follows. The scan time now grows with the length of the text only: a decimal number of 60,000 digits in a tool result took 16 seconds before (measured on one laptop).

## Alternatives rejected
- Edit ADR-0054 in place: it is Proposed and fits, but PLT-042 edits it in parallel; two writers on one file cause a conflict and blur which PR decided what.
- Let a caller send its own field list: a forged list defeats the review.
- A model-assisted redactor: Q-674 forbids it; its output cannot be Tier 3 reviewed line by line.
- Keep 0.3.0 as it was: it allowed `pd_none` on a derived item with no verified step.

## Consequences
- Callers that need to send derived data without PD use `redact` under 0.4.0 with a reviewed profile; one profile exists (`order_summary.v1`).
- Known limit, decided by Eldon 2026-12-04 (PR 494 Low 4): numbers of 8 or more digits, including large money totals (such as `123456.78`) and epoch timestamps, are refused and the item stays PD until a reviewed money profile exists. The scan is not changed. (Replaced on 2026-12-24 by decision 7: only the digits before the decimal point count.)
- Needed: partner row for gateway-side `redact` verification; ADR-0054 wording about `redact` ("not in 0.3.0") is superseded by this ADR for 0.4.0 and can be updated when PLT-042 lands; security review by a different model.

## Supersedes
none (extends [ADR-0054](ADR-0054-model-call-contract.md))
