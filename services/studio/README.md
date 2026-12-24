# services/studio

Status: draft (local founder tool, no plan row yet). Owner: unassigned (path not in `scripts/lanes.json`).

A local web app that runs the platform end to end on the code merged today, so a founder can click through it. Nothing is recorded: every request runs the real code again. State lives in memory for one server process; nothing is written to disk. Synthetic data only (the BPL-005 fixture and the DAT-002 datasets).

## Run
From the repo root (needs `pip install -r services/blueprint/requirements.txt`, Python 3.9 or later):
```
python3 -m services.studio                 # http://127.0.0.1:8765/
python3 -m services.studio --port 9000     # another port
python3 services/studio/__main__.py        # same, as a script
```
It binds `127.0.0.1` only. `--host` with any non-loopback address is refused unless `--allow-non-loopback` is also passed. `--verbose` logs request paths (never bodies). Stop with Ctrl+C.

Engine: `STUDIO_ENGINE=fake` (default) uses the in-memory fake adapter (BPL-025). `STUDIO_ENGINE=module:factory` names a zero-argument factory that returns an `AdapterHarness` ([adapter README](../blueprint/adapter/README.md), contract section 15.1), so the real adapter (BPL-012) can be plugged in later. If it cannot be imported or built, the server refuses to start. The UI badge says "In-memory engine (fake)" so nobody mistakes it for the real engine.

Tests: `python3 -m pytest services/studio -q` (or `cd services/studio && python3 -m pytest -q`). They start the server on an ephemeral loopback port. The QR and dictionary tests run `node` and are skipped if Node is not installed.

## App demo host (WEB-062)
`python3 -m services.studio.apphost` (loopback, port 8766) lets the product app run the Discovery interview and show the resulting Blueprint draft with synthetic data: `POST /v1/agent/stream` (the OPR-020 endpoint code over the interview, no model calls), `GET /v1/discovery/draft`, `GET /v1/discovery/review` (the DSC-009 owner review of that draft; the gap report is against the studio's sample component library and the price comes from the placeholder price book) and `POST /v1/discovery/decision` (approve, ask for changes or reject, each with a fresh TOTP code; ADR-0133). At start, in an interactive terminal only (a pipe, log or redirect gets no secret), the host prints a TOTP secret and otpauth URI there: add it to an authenticator app and type the first code there (not echoed). It serves nothing, chat included, until that succeeds; a failed enrolment stops it. After 12 hours idle (7 days in all) the owner session ends: restart the host and enrol again. Decisions run through the real identity and MFA services with their test-only signer, stores and box (`demo_identity.py`, local only) and the real owner-approval flow and build state machine in memory (`decide.py`), which stops at owner approved. One synthetic owner holds the bearer token printed at start (or `DEMO_TOKEN`); state is in memory. It prints the command that starts the app against it: run that in `web/app`, then open `/chat/`, answer (company name as `English / Arabic`; without a "/" the same text fills both names, fine for synthetic data only; then the country, then "I don't know" for any default) and open `/blueprint/` or `/approval/` (Owner approval in the menu). A developer tool, not the gateway: test-only identity parts, never deploy it. The Arabic strings in `apphost_labels.json` are unreviewed (ADR-0033).

Reports (WEB-006): the host also serves `GET /v1/reports` and `POST /v1/reports/run` through the real read-route and report service code (`demo_reports.py`), after its own token, owner and app-origin checks. Figures are computed from the DAT-002 Saudi dataset, whose documents are dated October 2026: pick that month on `/reports/` (other months show their own, mostly empty, figures). The two report definitions are demo data, because the draft Blueprint's reports use metrics the service does not serve yet. `NEXT_PUBLIC_SERVICES_URL` alone points `/reports/` at the host; department screens stay on sample data.

## What the UI shows
- Left, the editor: company legal and trade names (Arabic and English), component switches grouped by area with "required by" hints, entity labels, and the primary brand colour (picker and hex field).
- Compile tab: recompiles on every change (debounced). OK with step count and artifact id, or the compiler's refusals with code, JSON pointer and a plain-language hint. Steps table filterable by kind.
- Apply tab: Apply, Roll back, and Apply with a simulated failure at step N. Stage ticks, steps applied, post-conditions, plan verdict, simulated approvals, predicted versus actual export hash, and what the site now contains.
- Brand tab: the resolver's light and dark tokens applied as CSS variables to two preview boxes only; adjustments, warnings and refusals by code. A refused colour keeps the platform colour.
- Invoice tab: Saudi Arabia, UAE, Egypt, Qatar; English or Arabic (right to left, Western digits); lines and totals exactly as stored in the dataset; the Phase 1 QR payload from the real encoder, decoded, as a QR image drawn by a small local encoder (`static/qr.js`) and as copyable base64.

## API (JSON; errors are `{"ok": false, "error": {"code", "path"}}`, refusals are 409 with codes and paths)
| Method and path | Does |
|---|---|
| `GET /api/state` | Blueprint summary, components with eligibility and dependencies, engine badge, site status |
| `PUT /api/blueprint/company` | `{"legalName": {"ar","en"}, "tradeName": {"ar","en"}}` (either or both) |
| `PUT /api/blueprint/components` | `{"id", "enabled": true|false}` |
| `PUT /api/blueprint/entities/<id>/labels` | `{"ar", "en"}` |
| `PUT /api/blueprint/branding` | `{"primaryColour": "#RRGGBB"}` |
| `POST /api/compile` | real `compile_blueprint` (sandbox): artifact id and steps, or refusals |
| `POST /api/apply` | provision if needed, preview, plan, apply; optional `{"failAtStep": N}` |
| `POST /api/rollback` | real rollback of the last apply |
| `GET /api/export` | counts and names from the engine's exported configuration |
| `POST /api/theme` | `resolve_tokens` on the current branding (allow-listed keys) |
| `GET /api/invoice?market=ksa|uae|egy|qat&lang=en|ar[&invoice=INV-0001]` | dataset invoice and its QR payload |
| `POST /api/reset` | fixture Blueprint and a fresh site |

Security: loopback bind, `Host` must be loopback, `Origin` (when sent) must match, writes need `Content-Type: application/json`, 1 MB body limit, strict JSON (no duplicate keys, no NaN), CSP `default-src 'self'` (Google Fonts allowed for styles and fonts, system fonts otherwise), `nosniff`, `no-store`. No stack traces leave the process. A response that would contain the engine's name is replaced by `STUDIO-ENGINE-NAME` (ADR-0016). The client builds every element with `textContent`; a test fails if the static JS uses an HTML sink.

## Practice company (`practice/`, QA-009)
`practise(blueprint, month, approved_digest=…)` builds a plan on the in-memory stand-in and runs a made-up month ([`plan_month.py`](../datasets/README.md)) through the plan's own tool list with the real simulator: build steps by kind, checks, what was left out, the month's figures and what waits for a person. `release(blueprint, month, approved_ids, approved_digest=…)` gives the same month with exactly those items released; a payment is released only when the same list also holds its invoice's id. Code only: no AI, network, clock or file write, and nothing is kept between calls. It is no evidence about a real system, and the output, its `build` and its `month` say so (`standIn`, `realSystemBuilt`); `held` and `released` carry no mark, so a page that shows them also shows `notices.month`. A plan or month it can't use raises `PracticeError`: show `body()`, log `where`.

Both calls require `approved_digest`, the `content_digest` of the plan the owner approved, and refuse any other plan with `PRACTICE-PLAN` before anything runs. That is the only check of approval: the package can't see who approved, or whether anyone did, and does not read `meta.buildState`, which the product's approval leaves as it is. The calling server passes the digest its approval was given on, never one from the browser; one computed from the very plan it passes checks nothing by itself. The ids in `approved_ids` are tied to no month, so the server also builds the month itself (`sample_month(plan)`).

## Known limits
Open questions are numbered in [`__init__.py`](__init__.py). In short: the first apply is an initial build, which the contract does not let you roll back; later applies are incremental (against the engine-form Blueprint last applied) and roll back one revision at a time, unless a step is irreversible; the simulated failure shows the automatic undo; the apply path compiles an engine-targeted copy, so its artifact id differs from the Compile tab; compiles run as sandbox; approvals are granted automatically; the QR timestamp is the dataset's invoice date. The figures are synthetic test expectations, not tax output.
