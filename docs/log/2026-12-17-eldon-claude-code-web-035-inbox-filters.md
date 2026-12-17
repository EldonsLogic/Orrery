# Session log: web-035-inbox-filters

Date: 2026-12-17
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: WEB-035

## Summary
WEB-035 (screen merged in #708): added channel and status filters to the inbox list, client side on the fixtures, with a no-match message. Checked in a browser at 320, 390 and 1440 in Arabic RTL dark; English was covered by tests only. No subagents, no advisor.

## Files touched
- web/app/src/components/inbox/: filter function, two selects, CSS, tests
- web/app/messages/en.json, ar.json: inbox.filter, inbox.noMatch
- The write-control test now allows select (filters) and still bans button, input, textarea, form
- Review fixes (PR #800): positive filter tests, one always-present result status line (inbox.results, plural-safe en/ar), no select in Thread, min(100%, 256px) filter column

## Decisions
- No ADR. Filters are screen-only on fixtures; no reply or send control. Arabic copy needs a native read (RULES 32).

## Tokens or cost
Unknown or approximate, if known.

## Next step
WEB-035 stays doing: search over message text, unread state and reply (engine write, needs M1 exit) are not built. Native read of the Arabic filter strings.
