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

Free-form answers (WEB-062, ADR-0139): add `--ai` and the owner can describe the business in their own words. The AI points at facts, code keeps only those whose quoted words are in the message, the chat lists them with the owner's words and marks each choice or yes/no that only the AI read, and none of them counts until the owner says yes. Then only the missing questions are asked, and "usual settings" fills the rest. A plain answer to the question on the screen (yes or no, one number without separators, the name of one option, "I don't know") is read by code and counts at once; "yes, not sure when" says more than "I don't know", so it never takes the usual setting. Set it up once with `pip install -r services/studio/requirements-ai.txt` and `ant auth login` (or set `ANTHROPIC_API_KEY`). It costs money: the cap is 2 US dollars per run, changed with `--ai-cap-usd` (20 at most), and the spend is printed when the host stops; both are our own estimates. Type made-up details only: names, places, amounts and some other numbers are sent as typed (ADR-0139 lists what is masked and the gaps). Most long numbers inside a sentence are left out, and the chat says so: write an amount like 75,000, and send a registration or VAT number on its own when its question is on the screen (it is kept as digits only). With a VAT number, the usual answer to "registered for VAT" is Yes, and the chat says so and how to take it back; when the two answers disagree at the end, the chat says why and asks again. "No" or "we are not registered" in place of a number leaves it empty. If the AI fails, the chat asks one question at a time: a short message is then listed and waits for a yes, a flagged one or a question is not used (a company name counts as a question only with a question mark). The company name and the country are asked until they are answered; with the AI down, another question whose answer cannot be read is left open after three tries, which the chat says. Files: `demo_ai.py` (connection, masking, cap), `talk.py` (conversation), `../discovery/interview/free_text.py` (checks). `origins.py` puts the source beside each plan line: `said` with the owner's words, `assumed`, `held` (the plan does not show what the owner said, so a person must act) or `missing`; it is sent as `origins` beside the draft and the review, with the value read from the Blueprint and the Blueprint unchanged. A question the owner does not answer gets the interview's usual setting in the draft, so reorder levels are off until the owner asks for them. Tests use fakes and need no account.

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

## Known limits
Open questions are numbered in [`__init__.py`](__init__.py). In short: the first apply is an initial build, which the contract does not let you roll back; later applies are incremental (against the engine-form Blueprint last applied) and roll back one revision at a time, unless a step is irreversible; the simulated failure shows the automatic undo; the apply path compiles an engine-targeted copy, so its artifact id differs from the Compile tab; compiles run as sandbox; approvals are granted automatically; the QR timestamp is the dataset's invoice date. The figures are synthetic test expectations, not tax output.
