# Session log: arabic-transcreation-industries

Date: 2026-12-02
Author: eldon
Tool and model: claude-code (Opus orchestrating, Sonnet writing)
Plan IDs: BRD-016

## Summary
Rewrote the Arabic on these pages for an Arabic reader from the meaning of the English, not translated: contracting,professional-services,retail,solution-manufacturing,trading-and-distribution,wholesale.

## Files touched
- web/marketing/content/pages/{contracting,professional-services,retail,solution-manufacturing,trading-and-distribution,wholesale}.json: "ar" blocks only.

## Decisions
- Regulatory facts, authority names, dates, URLs and the country obligations lists are byte-identical; only prose changed.

## Checks
- JSON valid; en/ar key parity identical; digits match the old Arabic; no engine names; Seshna and Sesh in Latin letters.
- web/marketing vitest passed; repo hygiene passes at commit.

## Next step
A native copywriter reads the flagged terms in the PR. Then the headline-first storytelling pass (WEB-039 to WEB-041).
