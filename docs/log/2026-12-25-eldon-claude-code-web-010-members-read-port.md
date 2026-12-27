# Session log: web-010-members-read-port

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-010

## Summary
"Users and roles" gets its menu entry and a real reading route: an owner or admin of the company in the verified token reads its people, open invites and roles, whole or not at all. Changing a role is refused for everybody, because the role store does not exist (SEC-024).

## Files touched
- `services/control-plane/members/` and `tests/members/`: the rules, the route's status and body, the tests
- `contracts/member-routes.json`: shape, refusals, limits and a worked example; the Python and the web tests both read it
- `web/app/src/settings/users/`: the real port, off by default; the menu rule follows the server's (admin or owner)
- `web/app/src/components/settings/users/LiveUsers.tsx`: the screen on the real port, without any sample data
- `web/app/src/components/shell/SideNav.tsx`: the menu entry
- `web/app/messages/*.json`: the texts in English and Arabic (the Arabic is unreviewed, ADR-0033)

## Task trail
- Looked for a role store on main: none. ADR-0060 item 15 forbids code that writes assignments before the store's design is accepted; SEC-024 and ADR-0087 are open, and #1002, #1020 and #1046 carry the rules in front of it. So the change route refuses.
- `services/control-plane/identity/` is untouched, because those three pull requests and #1013 edit it. The list of a company's invites is therefore a reader handed in from outside.
- The record is ADR-0159; 0155 to 0158 are taken by open pull requests.
- Checked: 34 server tests and 128 web tests pass. 25 server guards and 24 web guards were taken out one at a time on a copy; each turns a test red. The first round found three server guards without a test (staff realm, the reader's own role store fault, an empty role list); they have one now.
- Looked at the real screen in a browser with the contract's example as the server: English and Arabic, light and dark, desktop and phone, and the three refusals. No sideways scrolling, no page error.
- First review (claude-sonnet-5-6) at `9f7d2ceeb`: security passed, one Medium and five Lows. All closed: long words break inside every text of the company; a hidden sign in an invite address shows as U+FFFD; a text that is cut says so; a try with a password only is logged with its person and company; tests for the empty label, the invite kind and the address limit; one limit of 1000 for the roles of a person and the places of a role in the server, the contract and the browser; the withdrawal of invites stands in the SEC-026 row and the one-or-two-people question is Q-975.
- Q-41 already says that a sole owner approves no permission change of their own. The two ways out for a company with one owner would change that or ADR-0060 item 6, so ADR-0159 leaves the point open for both founders.
- The partner's review at `a839c05e` (2026-12-26, security review PASS, one Medium, six Lows), closed by claude-opus-5-6:
  - Medium: a role that is not for the whole company, or whose scope the role store does not state, no longer opens the list (`RoleInfo.scope_type`, `is_company_owner_or_admin`; ADR-0159 item 2). The sample screen and its menu entry follow the same rule.
  - Lows 2 to 4: each space in an invite address shows as U+FFFD; a refusal that cannot be logged leaves an error line; our log names the part that could not be read.
  - Lows 5 and 6: ADR-0159 names the route's own rate limit (a proposal) and what the invite store answers; the contract lists the response header. The two gateway routes are the partner's work and have no plan row there yet.
  - Low 7: with the real port on, everybody signed in finds the menu entry.
  - Merged the head of #1095 (d801e05d) in, because both change `docs/decisions/INDEX.md`.
  - Tests: control plane 2156 passed (members 64), contracts 1362, web 124 in the folders of this screen and the menu, typecheck and lint. 15 of the new guards taken out on a copy: each turns a test red.
  - Not changed: support access and ADR-0118 still go by owner or admin without a scope.
- Still open: the partner's four answers and Q-975.

## Decisions
- [ADR-0159](../decisions/ADR-0159-who-sees-the-members-of-a-company.md) (Proposed), with four answers on Eldon's side (general word); partner pending
- Correction, 2026-12-26: the four points and Q-975 are not answered by either founder. The line above, and until today ADR-0159, Q-975 and the text of the pull request, took a general word of 2026-12-24 for an answer. The points came up on 2026-12-25, and the record of that word (`2026-12-24-eldon-claude-code-answers-on-general-word.md`) names none of them. They stand as open for both founders now, each with its recommended option; the SEC-026 row says "recommended".

## Review round 3 (2026-12-26, second read at `87f260ce` by claude-sonnet-5-6: PASS; fixes by claude-opus-5-6)
- Low closed, test first: when the invite store gives a full answer (1001) and one of them has just ended, the list is refused. Before, it could show 1000 of 1005 open invites without saying so.
- The record above corrected.

## Tokens or cost
Unknown.

## Next step
The security review with another model, then Eldon's line-by-line read. The exact list of what is open stands in the WEB-010 row.
