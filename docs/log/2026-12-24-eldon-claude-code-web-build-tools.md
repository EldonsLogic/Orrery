# Session log: web-build-tools

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-sonnet-5-6
Plan IDs: INF-006

## Summary
The five updates of the dependency bot's PR #986 with the red `web` check fixed, the review of #1015 worked in, and the dev audit made to fail the job. INF-006 stays `doing`; the partner owns it.

Cause of the red check (#986, job `web`, step "Licence allow-list"): next 16.5.3 brings platform builds of `@next/safe-image-optimization`, and `tslib` is now reached only through optional packages. A Linux run does not install these, so each needs a `platformPackages` entry.

## Security
- next 16.5.2 fixes eight advisories that `pnpm audit` does not list yet (https://github.com/vercel/next.js/releases/tag/v16.5.2, accessed 2026-12-24). One, GHSA-v7pf-f7p7-pj9g (script injection through `<Link>` prefetch, next 16.0.0 to 16.5.1, https://github.com/vercel/next.js/security/advisories/GHSA-v7pf-f7p7-pj9g, accessed 2026-12-24), is in browser code we ship. Our CSP and our own link targets limit it today.
- `pnpm audit --prod`: no known vulnerabilities, before and after.
- `pnpm audit`: 5 before (1 critical, 3 high, 1 low), none after.

## Files touched
- web/package.json, web/app/package.json, web/marketing/package.json: exact versions; `jsdom>parse5` override; Node floor 20.19
- web/pnpm-lock.yaml: written by pnpm 10.34.9
- web/scripts/externalize-inline-scripts.mjs and its test: neighbouring moved scripts share one file
- scripts/licence_policy.json: platform entries `@next/safe-image-optimization-*` (MIT), `tslib` (0BSD)
- docs/legal/licence-register.md: versions, new transitive packages, the override
- .github/workflows/audit.yml: the dev audit fails the job
- docs/security/security-baseline.md, web/README.md: the two facts above

## Lockfile refresh
`pnpm update -r --lockfile-only --depth 20 cross-spawn minimatch`: `cross-spawn` 7.1.2 (MIT), `minimatch` 11.0.22 (BlueOak-1.0.0), `brace-expansion` 5.1.6 (MIT), `@isaacs/nonrecursive-glob-match` 1.1.10 (BlueOak-1.0.0), `@rolldown/pluginutils` 1.1.2 (MIT), `postcss` 8.5.35 (MIT) move; `source-map-js` 1.3.0 (BSD-3-Clause) is added. The override moves `parse5` to 8.1.1 (MIT) and `entities` to 9.0.0 (BSD-2-Clause).

## Decisions
- jsdom 27.0.1 was tried and left out: the licence check refuses `lru-cache` (BlueOak-1.0.0), `mdn-data` (CC0-1.0) and `@csstools/css-syntax-patches-for-csstree` (MIT-0), and widening the allow-list is a founder's call. The override gets `parse5` 8 with no new licence.

## Checks
- Licence check and inventory check: OK. `scripts/tests/test_check_licences.py`: 33 passed (at the first head).
- Externalizer test: 3 of 9 failed before the join was written; the run with the join is the `web` check on the PR.
- No new package version declares an install script; `@parcel/watcher` and `@swc/core` keep theirs blocked.

## Tokens or cost
Unknown.

## Next step
Review of #1015. Then close #986; the partner closes INF-006.
