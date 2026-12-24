# Session log: web-062-stream-check

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-sonnet-5-6
Plan IDs: WEB-062

## Summary
Closed the three findings of the check on #899, and the partner's note on two untested guards (ADR-0016).

- The stream's check now sees a table name or "SQL" after a line break, a tab or another control character.
- A table name is "tab" followed by a capital, so "table", "Tables", "TABLETS" and "Tabuk" pass in any text.
- After a refused reply in the demo host, the next message gets the question again and is not read as an answer.
- Tests added for: the other fields of a message beside the owner's words, an AI's changed value, the places of the owner's words in a long reply.

## Files touched
- services/operate/agui/events.py: second search with JSON escapes as spaces; table name rule
- services/studio/apphost.py: a refused reply leaves the question unshown
- services/operate/tests/agui/test_stream.py, services/studio/tests/test_apphost.py, test_apphost_free_text.py, test_apphost_origins.py

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
Review by a model other than Claude Sonnet, after #899 (WEB-062).
