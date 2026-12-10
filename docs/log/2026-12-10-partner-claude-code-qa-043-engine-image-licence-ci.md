# Session log: qa-043-engine-image-licence-ci

Date: 2026-12-10
Author: partner
Tool and model: claude-code / Claude Sonnet 5.5 (implementation child), advisor Opus 5.5
Plan IDs: QA-043

## Summary
CI now builds the engine image, lists what is really inside it (apps, Python packages, base image) and runs the QA-028 licence check on those lists (ADR-0074 rule 7). The job is red on today's image, because most packages have no licence-register row.

## Files touched
- `.github/workflows/engine-image-licences.yml`: new job on `ubuntu-latest`, no secrets. Builds the `development` and `headless` targets and checks both. Runs on PRs that change the image or a licence input, weekly, and by hand.
- `scripts/engine_image_inventory.py`: new helper that writes `apps.txt`, `pip.json` and `layers.txt` from a built image. Any docker error or empty list fails and leaves no file behind.
- `scripts/tests/test_engine_image_inventory.py`: 12 tests with a fake `docker` that runs the real in-image code against a fixture filesystem.
- `scripts/check_engine_image_licences.py`: closes a GPL bypass (below) and updates the docstring.
- `scripts/tests/test_check_engine_image_licences.py`: one test for that fix.

## How the inventories are taken
- Apps: folders in the bench `apps/` directory plus names in `sites/apps.txt` (`apps.txt` alone does not list HRMS).
- Python packages: every `site-packages` and `dist-packages` folder in the image, so both the bench environment and the system Python.
- Layers: a built image keeps no base image names, so the Dockerfile `FROM` reference is used, and the image's layers must start with that base's layers.
- Not covered: apt and npm packages, files copied into the image, apps mounted at run time (`change_engine`).

## Tests run
- `python3 -m unittest` on `test_engine_image_inventory`, `test_check_engine_image_licences`, `test_check_licence_inventory` and `test_check_licences`: 120 pass (pytest is not installed on this machine). The new GPL test failed before the fix.
- The workflow's own `run` steps on local Docker: both images build; 3 apps, 172 (development) and 173 (headless) Python packages, 1 base image; the check exits 1. The workflow has not run on GitHub yet.

## What the real image shows
- Apps and base image pass. 162 of the 173 packages in the headless image fail; all 162 have no register row.
- Adding rows fixes most of them. Some cannot be fixed by an accurate row under today's rule: `frappe-bench`, `barcodenumber` and `Unidecode` are GPL, which is allowed only for ERPNext, HRMS, Webshop and MariaDB; `python-dateutil` declares only "Dual License", which the check cannot read. `ldap3` and `pycountry` (LGPL, free text) need a row naming `LGPL-3.0-or-later`, and `pycountry` declares LGPL 2.1.

## Fixed in the QA-028 check
Package metadata spelled `GPL`, `GPLv2` or `GPLv3` did not match the `GPL-*` pattern, so a register row could clear it. A bare `GPL` (as `Unidecode` declares) passed even with an accurate "GNU GPL v2.0" row, so filling the register would have let it through. Any id starting with `GPL` is now allowed only for ERPNext, HRMS, Webshop and MariaDB. LGPL is unchanged: a register row can still allow it.

## Decisions
- None taken. For the founders: fill the register, and decide how the GPL packages outside the four allowed names are treated (a change to rule 7 needs an ADR).

## Tokens or cost
Unknown.

## Next step
Coordinator: commit and open the PR, then ask the founders when to merge it: the new check is red until the register is filled and the GPL packages are decided, on engine PRs, licence-input PRs and the weekly run. It should not be made a required check before then.

## Fix round 1 (Eldon's review, QA-043)
Tool and model: claude-code / Claude Sonnet 5.5 (implementation sub-agent).

- Medium 1: an id is now treated as GPL when `GPL` or "General Public Licence" appears anywhere in it, ignoring case, not only at its start. `GNU-GPL-3.0`, `LicenseRef-GPL` and `LicenseRef-GPL-3.0` passed before when a register row spelled the same token. The same shared regex also closes two more cases found while probing: hyphenated or joined long names (`GNU-General-Public-License-v3.0`) and lowercase `gpl` in free text next to a permissive word (`MIT, gpl v3`). LGPL spellings still pass with their row (new test). All new cases failed before their fix.
- Low 4: every problem line is printed as one line with `::` broken up, so package metadata cannot start a CI workflow command.
- Low 6: comment beside `runs-on`: this job must never move to a self-hosted runner.
- Medium 2 and the three GPL packages: unchanged, they are founder questions. Allow list and workflow triggers not touched.
- Tests: `python3 -m unittest test_engine_image_inventory test_check_engine_image_licences`: 72 pass. `python3 scripts/check_engine_image_licences.py` on the repo: OK. Docker and the workflow were not rerun.
- Correction to "Tests run" above: the workflow has since run on GitHub (run 48419888060, head a80fcacb): red as expected, 3 apps, 172 and 173 Python packages, 1 base image.
