# Session log: web-011-screens-lows

Date: 2027-01-01
Author: eldon
Tool and model: claude-code / opus-5.6 (writer W82 for the coordinator of Eldon's side)
Plan IDs: WEB-011

## Summary
The Lows of the reads of #1249 (a5cc3391) and of WEB-011 part 2 are fixed in part 2.

## Files touched
- `web/app/src/access/pages.ts`: an export needs one role that has both its tool and the right to read a record, as on the server. A record id with a slash opens as any other record; a coded slash anywhere else stays closed.
- `web/app/README.md`: the same, and the one case where the table is looser than the server.
- Tests in `pages.test.tsx` and `access.test.tsx`, also for a start page with a figure and no event.

## Decisions
- None.

## Findings
- The export answers of the table were compared with the server's own code on 20 variants of two sample plans, for every set of roles. One case is left where the table is looser: a value made, through a link, of a record type that the person may not read and that hides a field from somebody. The plan in the web app does not say what a value is made of. From the server's code the same holds for figures. The server refuses in both.

## Tests
See the pull request.

## Tokens or cost
Unknown.

## Next step
A short read by a different model, then the pull request for part 2 after #1249 is merged.

## Correction, after the read of this round
The finding above says that one case is left where the table is looser than the server. There was a second one, for the figures: a record type that no role with the chat reads (`canUseChatActions: false`), in a plan that hides any field. The table follows the server there now, see `2027-01-01-eldon-claude-code-web-011-screens-join.md`. The first case stays, and it also covers a record type that the person reads only in a role the chat may not act for.
