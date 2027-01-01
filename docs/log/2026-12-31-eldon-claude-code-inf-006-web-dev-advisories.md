# Session log: inf-006-web-dev-advisories

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / opus-5.6
Plan IDs: INF-006

## Summary
The check `web-dependency-audit` is red on open pull requests: seven advisories, published on 30 and 31 December, name
development packages in `web/pnpm-lock.yaml`. Four locked versions move and the audit is clean again. INF-006 leaves the
`web/` lockfile to Eldon's lane; the row keeps its status.

| Package | Before | After | Published | Licence |
|---|---|---|---|---|
| ws | 8.23.1 | 8.23.4 | 2026-12-18 | MIT |
| js-yaml | 4.3.2 | 4.3.3 | 2026-12-06 | MIT |
| minimatch | 11.0.21 | 11.0.25 | 2026-12-25 | BlueOak-1.0.0 |
| @isaacs/nonrecursive-glob-match | 1.1.9 | 1.1.13 | 2026-12-25 | BlueOak-1.0.0 |

The fourth one has to move with the third: minimatch 11.0.25 asks for at least 1.1.13, and GHSA-69rp-mmxg-f33g names it
too. 1.1.15 came out on the day of this change, so the older fixed version was taken.

Advisories (all accessed 2026-12-31):
- ws, high: https://github.com/advisories/GHSA-rx28-c24h-x234, https://github.com/advisories/GHSA-w7p6-25gg-jppr (both
  fixed in 8.23.2), https://github.com/advisories/GHSA-8862-65x6-997w,
  https://github.com/advisories/GHSA-25qv-j4h4-x525 (both fixed in 8.23.4)
- js-yaml, high: https://github.com/advisories/GHSA-2xrw-5p2q-h55j (fixed in 4.3.3)
- minimatch, medium: https://github.com/advisories/GHSA-p9q2-3w37-w9wr (fixed in 11.0.25),
  https://github.com/advisories/GHSA-69rp-mmxg-f33g (fixed in 11.0.23; its dependency in 1.1.11)

## Files touched
- `web/pnpm-lock.yaml`: the four versions, nothing else. No override: every parent's range allows them.

## Tests run
- `pnpm audit --prod` and `pnpm audit --dev` (pnpm 10.34.9): no known vulnerabilities.
- `pnpm install --lockfile-only` leaves the edited lock as it is; `pnpm install --frozen-lockfile` passes.
- Licence check of the web job: OK. Both BlueOak-1.0.0 packages are covered by rows of the licence register.
- Lint, typecheck, 308 script tests (Node 20), 4212 unit tests in two parts (Node 22), build of both apps (Node 22):
  pass.
- The build with the old lock and with the new one: the 131 script, style and asset files are byte for byte the same.
  The pages carry a random build id, so they were not compared. No production package uses any of the four.
- The browser accessibility pass and the check of the shipped bundles run on GitHub.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
INF-006: open pull requests get the green check after a join with `main`, or when their audit job runs again on the merge
with it.
