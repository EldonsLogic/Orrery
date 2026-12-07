# Session log: opr-026-personal-data-ai

Date: 2026-12-07
Author: eldon
Tool and model: claude-code (Sonnet implementation; Opus advisor before the approach and before done)
Plan IDs: OPR-026

## Summary
OPR-026 built: personal data is filtered and masked before every agent model call, and Egyptian tenant data never reaches a model until an approval is recorded (ADR-0076 items 8 and 11).

## Files touched
- services/operate/privacy/policy.py: reviewed data (excluded field and document classes, gated markets, empty approval list).
- services/operate/privacy/fields.py: `filter_result` on tool results from the generated `field_access` and output schema; payroll and identity documents withheld; fail closed.
- services/operate/privacy/mask.py: one-way masking of e-mail, phone, IBAN and 8+ digit runs (Arabic-Indic digits included); ISO dates kept.
- services/operate/privacy/gate.py: `PrivacyModelPort` (market check and masking of user turn, steps, observations, data items; `pd` flag).
- services/operate/runtime/loop.py, runtime/agui_adapter.py, chat/runner.py: wiring (`market_for` resolver; no resolver means assistant off).
- services/operate/tests/privacy/: 55 tests, including a loop canary that planted salary, ID, bank, hidden and undeclared values never reach the model, and that an Egyptian run makes no model call.
- Existing adapter and chat tests, and evals/tests/test_e2e_rehearsal.py (one line): pass `market_for`, since the gate fails closed without it.
- services/operate/README.md: section on the privacy gate. docs/PLAN.md: OPR-026 done.

## Decisions
- Hidden fields use the intersection of the caller's roles (a field hidden by any role is dropped), matching agent calls in agent-least-privilege 3.2. OPR-025 may argue for union on search display through a contract change.
- No opt-in for excluded classes in this version (no trusted source for one); no reversible tokenisation (forgery and log risks; masking is one-way). Advisor recommendation, Opus.
- Market comes from a host resolver keyed on the verified tenant id; unknown or missing refuses. Egypt approval is a reviewed constant in `privacy/policy.py`, empty until LEG-003 answers. Defence in depth only; the gateway region policy (partner) and Tool API field stripping (OPR-004) stay the controls.
- Masking does not clear the `pd` tag (model-call contract section 3).

## Opus final review
- Defect fixed: tools with no entity (`report.run`, `approval.list_mine`) passed free-form rows through, so a payroll report could send salary and ID columns. Now a key-only filter drops salary, identity and bank keys and `columns` entries at any depth; too deep or non-JSON is withheld. Tests added.
- Low fixed: tool results are masked before `wrap_data` truncates them, so an identifier cut at the boundary cannot slip through. Test added.
- Lows noted, not changed: scheduled agents (`runtime/schedule.py`) and factory drafting call a model port without this gate (no host yet; README says a host must wrap them); a metric grouped by an employee field can show per-person pay (metric governance); the data-item hash is of the masked text.

## Tokens or cost
Unknown.

## Next step
- Host wiring of `market_for` to the tenant record when the host is built; until then the assistant is off for every tenant through the adapter.
- OPR-025 search uses `privacy.fields.filter_result`.
- A user-facing message for a market refusal (today a generic error) needs an i18n key.
