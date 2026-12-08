# Session log: fix-467-advisor-e

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / sonnet-5-5
Plan IDs: OPR-021

## Summary
Advisor findings on #467: Arabic return and reversal words (إرجاع مرتجع عكس) rate as reversals; checker requires agent_required at R3 and above or with approval rules.

## Files touched
- services/operate/tests/toolapi/test_toolapi_security.py
- services/operate/toolapi/check.py
- services/operate/toolapi/classify.py
- services/operate/toolapi/policy.py

## Decisions
- None, or link to ADR / strategy decision.

## Tokens or cost
Unknown or approximate, if known.

## Next step
What the next session should pick up, with plan IDs.
