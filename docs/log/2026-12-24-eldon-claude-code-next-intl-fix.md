# Session log: next-intl-fix

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-sonnet-5-6
Plan IDs: INF-006

## Summary
The partner's follow-up on #1015: next-intl 4.17.5, the joined-script comment, one more test, and the Dependabot sentence in the security baseline. INF-006 status unchanged.

## Security
next-intl 4.17.4 is inside three moderate advisories published 2026-12-23, all fixed in 4.17.5 (read on the advisory pages, accessed 2026-12-24):
- https://github.com/amannn/next-intl/security/advisories/GHSA-j99w-3q5v-q2cw
- https://github.com/amannn/next-intl/security/advisories/GHSA-j58q-rphr-6j2w
- https://github.com/amannn/next-intl/security/advisories/GHSA-c642-j4jg-pf7h

All three need the next-intl middleware with localized pathnames. Our sites are static exports without it.

## Files touched
- web/app/package.json, web/marketing/package.json, web/pnpm-lock.yaml: next-intl 4.17.5 (pnpm 10.34.9; integrity equals the registry's; no new install script)
- web/scripts/externalize-inline-scripts.mjs and its test: what a joined run changes; two runs with the same first script get two names
- docs/security/security-baseline.md: Dependabot alerts and security updates are on (GitHub API, 2026-12-24)
- docs/legal/licence-register.md: the version

## Decisions
- Joined runs stay joined. Telling apart the scripts that depend on being separate needs a parser, more than the line or two asked for; the comment says what differs.

## Tokens or cost
Unknown.

## Next step
Review; INF-006 is the partner's to close.
