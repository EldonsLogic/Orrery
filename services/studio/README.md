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
`python3 -m services.studio.apphost` (loopback, port 8766) lets the product app run the Discovery interview and show the resulting Blueprint draft with synthetic data: `POST /v1/agent/stream` (the OPR-020 endpoint code over the interview, no model calls), `GET /v1/discovery/draft`, `GET /v1/discovery/review` (the DSC-009 owner review of that draft; the gap report is against the studio's sample components and the library's report components (`coverage()` in `review.py`; a sample never covers a tax need, ADR-0174), and the price is our one planned price, below) and `POST /v1/discovery/decision` (approve, ask for changes or reject, each with a fresh TOTP code; ADR-0133). At start, in an interactive terminal only (a pipe, log or redirect gets no secret), the host prints a TOTP secret and otpauth URI there: add it to an authenticator app and type the first code there (not echoed). It serves nothing, chat included, until that succeeds; a failed enrolment stops it. After 12 hours idle (7 days in all) the owner session ends: restart the host and enrol again. Decisions run through the real identity and MFA services with their test-only signer, stores and box (`demo_identity.py`, local only) and the real owner-approval flow and build state machine in memory (`decide.py`), which stops at owner approved. One synthetic owner holds the bearer token printed at start (or `DEMO_TOKEN`); state is in memory. It prints the command that starts the app against it: run that in `web/app`, then open `/chat/`, answer (company name as `English / Arabic`; without a "/" the same text fills both names, fine for synthetic data only; then the country, then "I don't know" for any default) and open `/blueprint/` or `/approval/` (Owner approval in the menu). A developer tool, not the gateway: test-only identity parts, never deploy it. The Arabic strings in `apphost_labels.json` are unreviewed (ADR-0033).

Try your plan (WEB-062, `try_plan.py`): after the approval, `POST /v1/discovery/try` says who must approve a sales order (`{"kind": "sales_order", "amount": "80,000"}`; the kind may be left out), a discount (`{"kind": "discount", "percent": "12"}`, 0 to 100) or a purchase order (`{"kind": "purchase_order", "amount": "120,000"}`), and which rule of the plan decides it. Any other kind or key is refused, and before the approval the answer is 409 `not_approved`. It is worked out from the approved plan's own rules in exact decimals: no AI, nothing stored, nothing built. A rule it cannot read is an error, never "no approval needed". The answer brings the sources of the plan's lines (`origins`) with it, so both are of the same plan. The page is `/approval/try/`.

Typed numbers: a dot stands before the decimals, commas stand only between whole groups of three (1000.50, 1,000). A number that can be read in two ways (7,5 or 1000,50 or 50.000 or 50 000) is never guessed, also not from the AI's reading, and the AI cannot quote a part of a number: the chat says how to write it and the question comes back (`number()` in `../discovery/interview/number_words.py`, `unclear_number()` in `extract.py` beside it). An amount in words, or in digits with a word, is read as one number ("one hundred and fifty thousand", "2.5 million", «مية وخمسين ألف»): the AI's value counts only when it is the whole amount, never a part of it (50,000 out of 150,000), and a wording with two readings ("one million five hundred", "50 to 60 thousand") is asked again (`read()` in `number_words.py`). An amount with something taken away is never the full amount: «مليون إلا ربع» and "a million, less a quarter" are 750,000, "a million less 50 thousand" is asked again, and "less than 50,000" and «إلا أنا» take nothing away. ".5 million" is 500,000, and "two dozen thousand" and "fivehundred thousand" are read whole. A sum ("a million plus 50 thousand"), "a million or two" and a misspelt amount ("fifty thousnd") are asked again. A count behind the amount leaves the limit alone: "above 50 thousand 2 managers approve" is a limit of 50,000. For a limit, a short word that the code does not know right behind the number ("1.5 mil", «1.5 م») is asked again too (`unknown_unit()`). "-5", "minus 5" and "5-" are not 5. A number of more than 15 digits, also one that only "thousand" or "million" makes so long, is not rounded: it is asked again. For an order limit a percent ("100%"), a number that opens with a zero ("0551234567") and, without the AI, the number of a document ("PO 12345") are asked again too. An amount is the company's only when what stands beside it is known: the company's currency in its usual spellings, an ordinary word or nothing. A currency sign, dotted letters ("L.E."), two or three capitals or a group without a vowel ("PKR", "Rs") that is not the company's is asked again, and so is a known currency anywhere in the sentence when the company's own does not stand beside the amount. Nothing is converted (`currency.py`). Not noticed: a currency name in small letters that is not on its list ("guarani"), and with the AI a currency that only another sentence names («... المبالغ بالدولار.») when the AI does not read it as the company's currency. A figure that the AI reads in a free message counts only after the owner says yes to it. A figure typed as the answer to the question just asked counts at once. The owner sees it again on the plan page and the approval page, and "Try your plan" shows it too. The approval page shows every limit in the company's currency.

Limits: a plan holds whole numbers, because its digest refuses floats. A limit typed with a fraction becomes the whole number below it (1,000 for 1,000.50; 7 for 7.5; 0 for 0.5, so everything needs approval): never looser than what the owner said. The line stays open for a person, and the chat, the list of sources and Try your plan name both, what was said and what the plan uses. The contract's typed money (ADR-0084) holds a fraction as text: Try your plan and the plan page read it, the interview does not write it.

Planned price: `planned_price.json` holds the one amount (`base_platform_monthly`, in hundredths, the same in every country). It is before VAT and no final offer (Eldon, 24 December 2026: "Yes, before VAT"). The owner's approval is bound to a quote of exactly this, and `planned_quote()` in `review.py` writes in it that VAT is not included and has not been worked out, and that the price is planned and no final offer (`price_before_vat` and `price_planned` in `apphost_labels.json`). The codes and the status of the pricing service stay ("placeholder", "draft"): only a price book with the status `approved` drops that warning. A need of another kind of business has no price in the quote; the page names these parts and says so (`notCovered.notPriced`). To change the price, change that number and the sentence `ownerApproval.cost.planned` in `web/app/messages/en.json` and `ar.json`; tests on both sides fail while they differ.

Reports (WEB-006): the host also serves `GET /v1/reports` and `POST /v1/reports/run` through the real read-route and report service code (`demo_reports.py`), after its own token, owner and app-origin checks. Figures are computed from the DAT-002 Saudi dataset, whose documents are dated October 2026: pick that month on `/reports/` (other months show their own, mostly empty, figures). The two report definitions are demo data, because the draft Blueprint's reports use metrics the service does not serve yet. `NEXT_PUBLIC_SERVICES_URL` alone points `/reports/` at the host; department screens stay on sample data.

Kind of business (WEB-062, `sector.py`): the second question. The plan is always the trading and distribution template; for another kind of business the chat says so, and the draft and the review carry `notCovered`: the parts of `sector_needs.json` that the library does not have, each with the id of its component request (the BPL-016 pipeline: one request per company and need, filed once, in memory in `runtime.requests` and gone with the runtime; nobody works on it in the demo), and the parts of the plan this business may not need. "Something else" is asked for in the owner's own words, kept without invisible signs, addresses and long numbers: no need is made up, and a greeting or "go back" is asked again. "No, we are a factory" corrects the answer at any question but the one for the company name, without the AI, and waits for a yes when another kind was confirmed; a sentence that also speaks of VAT is left for the AI, or the question about VAT is asked again. An unanswered question gives `notCovered: {"kind": "unknown"}`, also for a conversation from before the question; a finished one keeps its plan and its approval. The same needs go into the gap report, which names them for the owner (the quote behind the page lists them without a price); "something else" and an unknown kind get one open row there, which says that a person has to look at what this business needs. VAT (ADR-0146): only the owner's own No, or a country where we found no VAT (`vat_applies` in `instantiate.py`), turns "Tax invoice" into "Invoice" and leaves out the VAT report; elsewhere "not sure" keeps both, with no VAT registration and no e-invoicing in the plan, and is listed for a person. A confirmed Yes is replaced only after the owner's yes to the change, also without the AI, where a waiting list takes only yes or no. A no beside words that do not deny it ("no, registered", "لا مانع") is no clear No and is asked again. The VAT number is asked only when the company is or may be registered (so 32/35 may be skipped), and again once a No becomes a Yes. When the country changes to one with VAT, the registration and the number are asked again.

Free-form answers (WEB-062, ADR-0139): add `--ai` and the owner can describe the business in their own words, from the first message on: only a bare greeting gets the invitation instead. The AI points at facts, code keeps only those whose quoted words are in the message, the chat lists them with the owner's words and marks each choice or yes/no that only the AI read, and none of them counts until the owner says yes. Then only the missing questions are asked, and "usual settings" fills the rest. A plain answer to the question on the screen (yes or no, one number without separators, the name of one option, "I don't know") is read by code and counts at once, and the owner sees it again on the plan page and the approval page; "yes, not sure when" says more than "I don't know", so it never takes the usual setting. Set it up once with `pip install -r services/studio/requirements-ai.txt` and `ant auth login` (or set `ANTHROPIC_API_KEY`). It costs money: the cap is 2 US dollars per run, changed with `--ai-cap-usd` (20 at most), and the spend is printed when the host stops; both are our own estimates. Type made-up details only: names, places, amounts and some other numbers are sent as typed (ADR-0139 lists what is masked and the gaps). Most long numbers inside a sentence are left out, and the chat says so: write an amount like 75,000, and send a registration number on its own when its question is on the screen (it is kept as digits only; its own name may stand in front, as in "TRN: 123456789", "C.R. 1010123456", «الرقم الضريبي: ١٢٣٤٥٦٧٨٩» or «س.ت 1010123456»; one that does not fit gets one sentence and is not sent to the AI). The VAT number is also read inside a sentence when the chat has just asked for it or the plan lacks it, unless a word beside it names another number such as a phone or a card (`vat_number_in`). An Emirates ID is taken out of every message before anything reads or stores it (`without_personal`), and the chat says so. Nothing else in that message counts as an answer, because an amount can be cut ("12,784, 1990, 1234567, 1" would leave 12): the chat asks the same question again, and after a first message or on a new thread it says that it did not read the rest. In a note on the approval page this host also hides phone numbers, e-mail addresses, IBANs and numbers of 8 digits or more, so write an amount there like 75,000 (`mask_notes` in `decide.py`; the product leaves them in). Two limits: an instruction to the assistant with a line break inside a word is not flagged, whatever kind of line break it is, and a note on the approval page that only the cleaning makes longer than 1,000 characters (rare combining marks) is refused after its one-time code is used up, so the owner asks for a new code. With a VAT number, the usual answer to "registered for VAT" is Yes, and the chat says so and how to take it back. That Yes stays when the number was given before the country and does not fit it: the number is not kept, the chat says how many digits it can store there, and it asks for the number again, also after "usual settings"; when the two answers disagree at the end, the chat says why and asks again. "No" or "we are not registered" in place of a number leaves it empty. If the AI fails, the chat asks one question at a time: a short message is then listed and waits for a yes, a flagged one or a question is not used (a company name counts as a question only with a question mark). The company name and the country are asked until they are answered; "I don't know" leaves any other question without a usual setting open at once, and with the AI down one whose answer cannot be read is left open after three tries, which the chat says. Files: `demo_ai.py` (connection, masking, cap), `talk.py` (conversation), `../discovery/interview/free_text.py` (checks). `origins.py` puts the source beside each plan line: `said` with the owner's words, `assumed`, `held` (the plan does not show what the owner said, so a person must act) or `missing`; it is sent as `origins` beside the draft and the review, with the value read from the Blueprint and the Blueprint unchanged. A question the owner does not answer gets the interview's usual setting in the draft, so reorder levels are off until the owner asks for them. Tests use fakes and need no account.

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

Two readers of the same company, each with the same `approved_digest`, or refused. `made=` hands them the parts `practice` and `records` that were worked out before, only of exactly this plan and month with exactly these approvals. Both show the whole company, so any use outside the demo first leaves out what the person's role may not see:
- `reminders.reminders(…, on=…)` drafts a payment reminder for each entered invoice past its due date, from a fixed text in both languages. `on` is a later day, at most 90 days after the month. Nothing here sends.
- `ask.ask(text, …)` finds which of the fixed questions `ask.IDS` was typed, and `ask.answer(question, …)` works out its figure, the records behind it and the page that shows it. Code finds the question. A word that none of its lists has may be a name, a place, a day or a condition: then it shows no figure but the three nearest questions, and an AI's pick only becomes the first of them. Only when it is unsure may the caller's `choose` name one id of the list; it gets the words masked, without digits, document numbers and names, and never a figure. The online demo passes one (`online_answers.py`). Where a customer or a supplier stands and a word matches neither, it says that it can't match every word; no name is looked for beside a document number. Beside a document number only that document answers, or the three buttons come: its state, or, when its money is asked for, what is still open on an entered invoice, with its total and the payments beside it. Two questions in one, also with a question mark, a line break or an Arabic «وكم» between them, are both offered. `ask.ask` and `ask.open_words` check the approved plan before they read a word. An AI's pick is an answer only when a word of the visitor is about it; otherwise the question it names is always the first button. A loan, a fee, a debt to the bank, or the bank balance beside sales, stock or VAT gets no figure, whatever the AI names.

Everyday words (at the end of `practice/sides.py`). `EVERYDAY` has whole sentences with one meaning that get a figure without a side: "which product should I order again soon", «ما الذي يحتاج توقيعي». `HINTS` are single words and pairs of words ("forgot to pay", "on my desk", «قرب يخلص») that only bring one or two questions to the front of the buttons, so a wrong one costs a tap and never shows a figure. Where two questions fit, both come first, unless money, invoices or orders are named: then a question of the other side keeps its place among the three. A question about the weather, a joke or a match (`OUTSIDE`) hears what this page answers, and no AI is asked. That list holds no word of a name in the records ("Stretch film roll"), which a test checks for every practice company. `tests/ask_other_words.py` has about 400 questions with the right answer for each; its last set was written after the words and is never used to choose them.

Whose money a figure is. Each figure stands on the customers' side (what they owe and buy), on the suppliers' side (what we owe and buy) or on neither (what waits, VAT, stock, the bank, the state of a document). A figure with a side is shown only when the whole question is a sentence of the lists in `practice/sides.py`: about a hundred forms in English and seventy in Arabic ("how much do we owe suppliers", "which customer invoices are overdue", «كم لنا عند العملاء»), with a choice of a few words in fixed places. Signs, capital letters, Arabic letter forms, greetings and polite words (`practice/manners.py`), "with VAT" and the name of the practice month make no difference. One customer of the records may stand in the forms that have a place for it. Every other question about money, invoices, bills or orders gets three buttons, with one of each side among them: "unpaid invoices", "what is our largest order", "who bought from us and has not paid", a misspelt word, or one word more than the form has. That costs one tap. An AI's pick is an answer only when its figure has no side; otherwise it is a button. To add a question, add its form to `sides.py` and its sentence to `tests/test_practice_ask_forms.py`, which wants one for every form.

The money of one document ("how much is left on INV-0003") needs no form, for the number says whose it is. Where the words say who pays ("how much do we owe on BILL-0002", «كم دفع العميل من INV-0003»), they have to be a sentence of `sides.OF_DOCUMENT` on the side of that document, or the buttons come. "When is INV-0003 due" gets the day of an open invoice.

Names. For the questions without a side a word that no list has, or an ordinary word where a customer or a supplier stands ("VAT of Best Buy", «رصيد علي»), may be somebody's name: then no figure is shown. A misspelt word may be one too, unless it is close enough to a word of the lists (`ask._surely`). Limits: a name made only of words the module has ("Total balance", "Order Bank") is read as those words. "How many customers are waiting" gets the buttons: no answer says how many. "Please", "thanks", "sir", "madam" and the other English words of `manners.END` at the end of a question are always politeness, so "what do we owe Sir" gets what we owe all suppliers, unless a word such as "to" stands before them. A question it reads wrongly within one side, or a figure without a side for a question about something else ("company invoices it is waiting on" gets what waits for approval), is still possible.

## Known limits
Open questions are numbered in [`__init__.py`](__init__.py). In short: the first apply is an initial build, which the contract does not let you roll back; later applies are incremental (against the engine-form Blueprint last applied) and roll back one revision at a time, unless a step is irreversible; the simulated failure shows the automatic undo; the apply path compiles an engine-targeted copy, so its artifact id differs from the Compile tab; compiles run as sandbox; approvals are granted automatically; the QR timestamp is the dataset's invoice date. The figures are synthetic test expectations, not tax output.

## Online judge demo (WEB-062, ADR-0141, not deployed)

`online.py` is a separate WSGI app for championship judges: one passcode, one private space per browser, saved answers and AI spending limits. Made-up data only. Build the screens with `NEXT_PUBLIC_DEMO_ONLINE=1 pnpm build` in `web/app`, set the variables listed at the top of `online.py`, then run one worker:

```bash
gunicorn --workers 1 --threads 48 --worker-class services.studio.worker.Worker --keep-alive 0 "services.studio.online:create_app()"
```

The chat page opens on the visitor's conversation so far (`GET /v1/demo/conversation`, the cookie's own space only). The latest
100 messages come back, at most 40,000 characters in all, with phone numbers and the like hidden; it is stored with the answers
and deleted with them. A message that names the engine is left out.

"Try your plan" and the planned price are those of the app demo host above. An approval outlives a restart: the space keeps a mark of the approved plan, the price and its words, keyed with `DEMO_SECRET`, so any changed answer needs a new approval.

`web/app/demo-pages.json` is the one list of pages, used by the menu and by the service: an entry opens its address and what is below it, only with `"ready": true`. Every other address leads to `/demo/`. A missing or wrong list stops the start.

The practice company of the approved plan ("Practice company" above) has three addresses, one stored answer behind them (`online_practice.py`), and one way to change it:

| Address | What it answers |
|---|---|
| `GET /v1/demo/practice` | `practise(plan, sample_month(plan), approved_digest=…)`: build steps, checks, the month, what waits; plus `approved`, the ids approved so far, `vatRegistered`, and on each waiting item `against`, the id of an invoice's order or a payment's invoice |
| `GET /v1/demo/records` | `company_records(plan, month, approved, approved_digest=…)`: the record types of the plan and their rows |
| `GET /v1/demo/figures` | `figures(plan, month, approved, approved_digest=…)`: home, reports and departments |
| `POST /v1/demo/practice/release` with `{"ids": [...], "planDigest": "..."}` | approves those items and answers `{"approved": n, "waiting": n}`, counts of all of them. Read the three addresses again for the new figures |
| `GET /v1/demo/reminders`, with `?on=YYYY-MM-DD` for a later day | `reminders(plan, month, approved, on, approved_digest=…)`: payment reminder drafts from a fixed text. An empty `on` is a day that cannot be shown. Nothing can send them |
| `POST /v1/demo/ask` with `{"text", "lang"}` or `{"question", "about"?, "lang"}` | `ask(...)` or `answer(...)` of `practice/ask.py`: the figure, the records behind it and the page that shows it |
| `GET /v1/demo/company` | the company's name on the approved plan, in both languages, for the line above the pages |
| `GET /v1/demo/tools` | `tool_rows(plan, approved_digest=…)` of `practice/tool_list.py`: every action of the approved plan, the roles that may use it and what needs an approval |
| `GET /v1/demo/accountant` | `accountant_rows(...)` of `practice/accountant.py`: what the plan sets up for the books and taxes, for the owner's accountant to read |
| `POST /v1/demo/search` with exactly `{"role", "text"}` | `find(...)` of `practice/find.py`: names in the practice company, as one role of the plan. The text is in the body, so it reaches no log |

The plan and the month are the service's own. `approved_digest` is the digest stored when the judge approved. The browser names ids and the `planDigest` of the list it shows, and nothing else. Document numbers repeat from plan to plan, so a list of another plan is refused as a whole. An id that the space's own month does not hold as waiting refuses the whole request, and one that was approved before changes nothing. All three parts are worked out together from one month and one list of approved ids, so no two pages can disagree. That takes about one second for a new plan and half a second for an approval, one at a time for all judges with three more waiting. The service starts on a new plan's company as soon as the judge has approved the plan, so the first visit usually finds it made; when that was not possible, the first visit makes it. These companies let every approval of the room go first, for at most 8 seconds, and then come one at a time: first those whose judge already asked, each group in the order of the approvals. A visit that comes too early waits when the company is about 5 seconds away; otherwise it is answered 429 `busy` with `"making": true`, and the page asks again. It is stored with the space (at most 400,000 characters, sealed for this space, plan and code version; the approved ids have a seal of their own and outlive a new code version) and deleted with it: at once with "Start again" and "Sign out", else 30 days after the last visit. A new approval of a plan starts with nothing approved. The checks it counts are checks inside the practice company, not on a real system.

| Answer | When | Body |
|---|---|---|
| 200 | the plan is approved | see above |
| 409 `not_approved` | no plan, no decision yet, sent back, or an answer changed since | `{"error": {"code", "message": {"en", "ar"}}}` |
| 409 `not_waiting` | an id of the release waits no longer, or never did, or the list belongs to another plan; nothing was approved | same shape |
| 409 `PRACTICE-DATE` | reminders for a day outside the 90 after the month | the practice package's own words, same shape |
| 409 `PRACTICE-PAYMENT` | a payment without its invoice; nothing was approved | the practice package's own words, same shape |
| 409 `PRACTICE-...` | this approved plan or its month cannot be run | the practice package's own plain text, same shape: show it as it is |
| 429 `busy` (with `Retry-After`) | nothing was done: a limit below, a full line, or another request of this space is running | same shape; the page asks again by itself every two seconds for about half a minute, with one line that says so, then offers "Try again". With `"making": true` this judge's own company is being made: ask again after the time given, until it is there |
| 429 `daily_limit` | the space's messages of the day are used up; a build and a release count as one each. A question that the AI reads counts beside a chat message, never against a build or a release | same shape |

Reminders and questions (`online_answers.py`) are worked out when they are asked, from the stored company, in a fraction of a second each, and are not stored. They have a line of their own, so an approval or a new company never waits behind them; only a question before the company exists makes it first, in the line of the builds. Approvals, of the plan and in the company, have a line of their own too, so a room that opens its companies holds up nobody who approves. One is worked out at a time, first come, first served, and up to eleven more wait for their turn, for at most 15 seconds: ten judges may press at one moment. One address has ten of the twelve at most, so it leaves some to judges elsewhere; two addresses together can still fill all twelve for a while. A decision on the plan that is incomplete or wrong in itself is refused before it takes a place; one that the flow refuses, for an old plan or a wrong code, still takes its turn. Everything an approval stands on is read on its own turn. Who waited too long, or finds the line full, reads that the demo is busy and presses again; nothing was approved. Code places the typed words. Only when it cannot, the AI picks one of our fixed questions. It gets the list and the words. Phone numbers, emails and the like are hidden in them, digits read "number", and document numbers and the names of the sample customers, suppliers and items are taken out. A misspelt name of a record, or the name of anyone else, goes to the AI as it was typed. The AI is asked before the place in the line is taken, so a slow AI holds no calculation up, and the judge can approve items meanwhile. It reads at most 20 questions of one company a day, inside the day's messages; the same words sent again within two minutes, for example after `busy`, get the pick they had (only a digest of them is kept, in memory). Without the AI, at a money limit or after the day's share, the visitor gets the three nearest questions as buttons, and with `aiLimit` the page says that the share is used up.

A question that names one customer, supplier or item never gets the company's figure. The answer says that Ask answers for the whole company, links to the page where that record stands, and offers what can be asked: the orders of that customer and what they owe. Titles and texts say whether amounts are before VAT or include it, and every answer names the last day of its month.

**How much one visitor may take at once** (`pace.py`). Every request of a signed-in visitor passes three limits. One space: 60 requests at one moment and 2 a second after that, 3 being answered. One address, which may be a room full of judges: 300 and 10 a second, 6 being answered, and four more wait up to two seconds for a place. The whole service: 12 of the 48 threads, and the last two of them are for addresses that have nobody inside, so two full rooms keep no third visitor out. Questions and lists of reminders have a share of their own on top: 20 at one moment and then one every five seconds for one space, 200 at one moment and then 3 a second for one address. In a load run, 19 judges at one address asked 153 times in their busiest minute, and this share refused none of them. Approvals, of the plan and in the company, are counted the same way in a share of their own. While a message is with the AI, the most it can cost (about 16 cents) is set aside, so one address has money for six at the same moment. A chat message that finds none left waits in line for up to 20 seconds, first come, first served, and the page shows that Seshna is working. At most eight of one address and ten in all wait. Over that, after 20 seconds, or when the money is really spent, the interview goes on at once without the AI, one question at a time. A judge who closes the page, presses stop, starts again or signs out leaves the line, and the interview stays as it was before that message. A question to the practice company does not wait: the page offers the nearest questions. A request takes its place when the whole of it has arrived. One address may have 16 of them on their way at one moment, and 8 more that sign in, so slow senders do not hold the others up. A chat message, or a question to the practice company, may wait for the AI for seconds, and an approval for its turn, so these have places of their own: one message or question and one approval per space, 24 in all, at most 10 of them for questions, and nobody who waits keeps another judge from the pages. While the AI reads a chat message, that judge's own plan and practice pages answer `busy` and ask again, so they hold no place either. The last 12 threads are for `/healthz`, the pages and signing in. The plan of a space is made once and kept in memory while its answers stay the same.

**Leaving.** "Sign out" and "Start again" work at once, also while a message or a question waits for the AI or a company is being made. "Sign out" passes no limit. What such a request brings back later is neither stored nor sent to anyone; after "Start again" the other tab reads that the demo is busy, and its next question is about the new space. The cookie is set again whenever a page opens, so it lasts as long as the stored words and "Sign out" always finds them.

Without `ANTHROPIC_API_KEY` the interview asks one question at a time. Keys and the passcode belong in the host's secret store.

### The container

`docker build -f services/studio/Dockerfile .` from the repo root builds the screens and the service into one image. It needs BuildKit, Docker's usual builder: the older one does not read `Dockerfile.dockerignore` and would take files into the image that do not belong there, so the build then stops and says so. The host builds it from the repo; no secret goes into the build. It listens on `PORT` (8080 unless the host sets it), runs without root and keeps its database at `/data/demo.sqlite`, so mount a disk at `/data` that user 10001 may write to. One instance only.

| Setting | Secret | Value |
|---|---|---|
| `DEMO_ORIGIN` | no | the exact address judges open, for example `https://demo.example.com`, without a path |
| `DEMO_PASSCODE` | yes | random, 20 characters or more: `openssl rand -hex 16`, or, easier to type, four words chosen by a program from a long word list, written with dashes; words that a person picks are easier to guess. A new one ends every session. One that is easy to guess stops the service at the start: few different characters, a piece of five that comes twice, or a run such as abcde or 54321 |
| `DEMO_SECRET` | yes | 32 random characters or more, other than the passcode, given to nobody; a new one ends every session and approval |
| `DEMO_END_DAY` | no | the day the demo ends, written `YYYY-MM-DD`. From its first moment on (UTC, the server's clock) nobody signs in and the AI is not called |
| `DEMO_IP_HEADER` | no | the header in which the host's proxy puts the visitor's address. Required on a public address. Its last entry counts and must be the visitor's address alone, without a port. If it is missing, unreadable or an inner network address, every sign-in is refused, the log says `visitor_address_unreadable` and a founder is told. Check on the real host that two networks count apart (see below), and that a header sent by the visitor changes nothing |
| `ANTHROPIC_API_KEY` | yes | a key used for this demo only, with its own monthly spending limit at the provider |
| `DEMO_ALERT_URL` | yes | an https incoming webhook that accepts `{"text": "..."}`; a founder gets one message a day per limit (AI spending today, AI spending in all, new visitors today, one address's share, no usable visitor address, a database that takes no write, a call that the AI provider refused: no credit, a wrong key, or too many calls, and a stand-in for the AI that was left on). Try it once by hand before the event |

A call that the provider refused before it read it (no credit, the spending limit of the key, a wrong key, too many calls, too long) costs our limits nothing. Every other failure keeps its worst case charged.

An error in a part shared with the product is logged by its kind, the part and the line of code; its message and the traceback, which can hold what a judge typed, are left out. What is no HTTP request at all gets the same short JSON answer as any bad request, and no answer names the server program.

`DEMO_DB`, `DEMO_STATIC` and `PORT` are set in the image. The `started` line in the log says whether AI and alerts are on, names the end day and the address header and counts the spaces the database holds. `"ai_stand_in"` in it must be `false` for judges ("The load run").

Before the service lets the first visitor in, it goes a judge's whole way once by itself, on a store in memory and with a stand-in for the AI (`rehearsal.py`): a second or two on a fast core, no cost, and nothing of it in the database. So no judge is the first to need a part that is loaded late. The line `rehearsed` says how it went. With `"ok": false` it names the step that stopped; the demo still opens, and this step will fail for judges too.

**Check the address header before the event** with `check_proxy.py` ("A proxy in front is required"): it shows that an address a visitor invents changes nothing, and, with a change to a second network, that two networks count apart. One address may open 40 spaces and use 1 US dollar of AI a day, whenever and wherever its spaces were opened; IPv6 visitors count together per /48 network.

### Steps for the person who sets up the host

Do them in this order, and write no value of a secret anywhere but in the host's secret store.

**These wait for a founder's yes:** the account at the host, the place, and what the server, the disk and the backups cost a month (before step 1); the end day (step 2); the AI key and its monthly spending limit (step 3); the demo's name on the internet (step 6); letting judges in (step 10); deleting it all (step 11). Terms of a host or a provider are accepted by a founder only. The rest needs no question.

**Stop now**, when something is wrong, in one step: set `DEMO_END_DAY` to yesterday and restart the container. From then on nobody signs in, the AI is not called, and the sign-in page says that the demo has ended. "Sign out" still deletes, and nothing is lost: with a later end day and a restart it goes on. If even the pages must not open, stop the container at the host; judges then see the host's error page. A new passcode with a restart ends every session, but whoever has the new one still comes in.

1. **Build** from the one named commit of the demo branch `web-062-online-service` that both sides have read for security, with no Blocker or High open ([ADR-0176](../../docs/decisions/ADR-0176-the-judges-demo-starts-from-one-named-commit.md)), by the host, from the repo. A build from a working folder would take untracked files with it.
2. **Settings** (the table above). `DEMO_ORIGIN` is the one address the service answers to. `DEMO_PASSCODE` is what the judges type. `DEMO_SECRET` is what every session, approval and stored practice company is sealed with; it has to be a random value of its own. `DEMO_END_DAY` is the first day on which the demo is closed. From then on every page leads to the sign-in page, which says in both languages that the demo has ended and where to write; "Sign out" still deletes, and the 30 days go on. A message that was sent before that moment is still answered. To go on longer, set a later day and restart. `DEMO_IP_HEADER` is where the limits per visitor get the visitor's address from. The start stops when one of these is missing or weak.
3. **The AI key**: `ANTHROPIC_API_KEY`, made for this demo only, in one workspace of its own at the provider, with a monthly spending limit on that workspace, so that no mistake here can cost more. Let it expire about a week after `DEMO_END_DAY`, never during the event; whoever sets a later end day looks at the key's last day too. The start asks the provider about the key once: it stops when the provider refuses the key or the model, and goes on with `ai_unchecked` in the log when the provider cannot be reached.
4. **The founder's alert**: `DEMO_ALERT_URL`, where one message a day per limit goes.
5. **The disk** at `/data`: lasting, encrypted, writable by user 10001, backups that can be read for 7 days and no longer. If the host keeps deleted backups for some days in which they can be brought back, these days count too: the days it keeps a backup and the days after that are 7 together at most. The container, the disk and the backups are in Frankfurt. The notice above the passcode promises the place and the 7 days, so check both in the host's settings. It holds the answers, the approvals and what the AI has cost so far; on a temporary disk each restart would set the spending limit back. It is a disk attached to this one container, no network share: there the lock on the file may not hold. The backups are the host's snapshots of the whole disk. No step, health check or script inside the service reads the file itself: only `online_store.py` opens it, because the system drops the lock when the same process opens and closes the file a second time.
6. **HTTPS and the proxy**, the next section: whole requests, whole replies, a cap on connections and on requests per address, and no way around it. Without it a visitor could invent the address header, and every limit per address would be gone.
7. **One instance** only, with 1 GB of memory or more, and never two at once, also not while a new version starts: one process holds the database. In the host's settings choose that the old container stops first and the new one starts after it. A second container on the same disk waits 5 seconds, writes `database is locked` in its log and stops; the first one goes on. So a new version or setting means a short break. In it an open page says that the demo could not be reached and lets the judge try again, and a newly opened page shows the host's own error page. Nobody is signed out, and answers and approvals stay. A message that was on its way may have to be sent again. Do it when no judge is at work.
8. **The health check** on `/healthz`, with a time limit of several seconds, so that a busy moment is no reason to restart, and with a start time of more than 120 seconds in which no answer is no failure: the start asks the AI provider about the key and may wait that long for it.
9. **Check it**: the load run first (below), then the settings for judges. The `rehearsed` line must say `"ok": true`. The `started` line must say `"ai": true`, `"ai_stand_in": false` and `"alert": true` and name the header and the end day. Send one message in the chat. Approve a plan, restart the container, and look: the plan is still approved, and `started` now says `"spaces": 1` or more. `0` after a restart means that the disk is not the lasting one. Then the check of the proxy and of the address header (below).
10. **Let judges in**, on a founder's word on the day. Right before it, open `https://<the demo address>/healthz` in a browser. It must show `{"ok": true}` and nothing else. If `aiStandIn` stands there too, the stand-in for the AI is still on and judges would get its answers: do step 4 of "The load run" first. Then see that the uptime monitor, which looks for the same text ("Is it up?"), is on and green.
11. **When the event ends**: the service closes by itself on `DEMO_END_DAY`. **Make no copy of the database**, also not a last one: the sign-in page promises that judges' words are deleted. Then, within a week, in this order:
    1. the AI key and the alert address;
    2. the demo's name on the internet, before its number is given back, so that it never points to somebody else's server;
    3. the container and the disk;
    4. the backups, also those that can still be brought back. Look afterwards: the list must be empty;
    5. the other secrets, the passcode among them, and what is left at the host.

### The load run

Ten judges behind one address, all at the same time, on the real host and before any judge has the link. A small rented server can be several times slower than the computer the numbers of this file come from.

**The AI is a stand-in here**, so that the run costs nothing: `stand_in_ai.py` speaks the two calls the service makes, knows only the example story and waits five seconds before each reply. It is in the same image.
1. Start a second container from the image, inside the host's private network, with the command `python -m services.studio.stand_in_ai --host 0.0.0.0 --port 9000`. It needs no setting, no disk and no public address.
2. Give the demo `ANTHROPIC_BASE_URL=http://<that container>:9000` and `ANTHROPIC_API_KEY=made-up`, and restart it. `started` must say `"ai_stand_in": true`. It is the only key the service takes with that address: with another one it does not start, so a real key never goes there.
3. On a founder's computer, from the repo root:

   ```bash
   python3 services/studio/load_check.py https://demo.example.com
   ```

   Run it three times, one right after the other. The host is good enough when all three pass.

   It asks for the passcode and does not show it. Do not type the passcode in front of the command: there it stays in the shell's history. Where nobody can type, `--passcode-file` names a file that only its owner can open (`chmod 600`).

   Before it sends anything, it asks the service (`/healthz`) whether its AI is the stand-in. If not, it stops: ten stories would go to the real AI and cost money. `--real-ai` allows that, and the end of the run says which one answered.

   It takes about two minutes. Each judge signs in, sends the example, approves the plan, opens the practice company and its pages, asks, approves an invoice and signs out, which deletes what they did. Then all ten open their approval page at one moment. It must end with `PASS`: every judge came to the end (the line `10 of 10 judges came to the end`), no page took longer than 2 seconds, no approval longer than 10, and no look at the practice company, the first one and the one after an approval, longer than 20. The waits of a page that asks a busy service again count as waiting.
4. Take the address away, set the real key, stop the second container and restart the demo. `started` must say `"ai_stand_in": false`. Until then judges would get the answers of the stand-in, which knows one story only.

**When it is left on by mistake**, three things say so: the uptime monitor, because `/healthz` answers more than `{"ok": true}`; step 10 above; and, an hour after the start, the service itself. It then stops asking the stand-in, the interview goes on one question at a time, and a founder gets a message. So a load run more than an hour after the start needs a restart first. The service can't refuse the stand-in on the public address from the start, because the load run has to go through that address.

**It does not show the money limits:** the stand-in counts one token per call. With the real AI ten judges behind one address share the dollar a day of that address (ADR-0141, item 5) and may use it up; then the interview goes on without the AI, and a founder gets the alert.

**What the host needs for ten judges at once:** one instance on a fast core. The practice companies are made one after the other, and a page that finds the service busy asks again for 30 seconds in all; after that the judge reads that the demo is busy, with "Try again". So the last of ten must have their company in less than 30 seconds. `PASS` asks for 20. **Whether a machine can do it depends on its core, and only the run on the host tells.** For comparison, the shared test machines of GitHub, held to one core, with the stand-in, on 2026-12-25, on five kinds of processor:

| Judges at once | The last one had their company after | The slowest approval of the plan |
|---|---|---|
| 10 behind one address | 5.0 to 12.7 s | 1.1 to 3.5 s |
| 10 at ten addresses | 5.0 to 14.6 s | 1.7 to 4.9 s |

The job `online-demo-image` makes these two runs on each pull request that touches the demo and writes its times into its summary. It fails when a judge does not come to the end, and never for a slow page, so the times in the table are measured and held by nothing. More than 14 chat messages at one moment from one address are too many: six are read, eight wait, and the next judge is asked one question at a time (`LINE_ADDRESS` in `pace.py`). With ten judges nobody meets that. A judge who has no company after the repeats makes the run end with `FAIL`, also with `--slow-is-fine`.

`FAIL` with `SLOW` on pages: a faster core before anything else. The service works out one thing at a time, so more cores do not help. `STOPPED` names the judge and the step at which they could not go on. One address may open 40 spaces a day, so at most three runs of ten a day from one network.

GitHub builds the same image for each pull request that touches it, starts it with the stand-in and does the same run with one judge, with three, with ten behind one address and with ten at ten addresses (`.github/workflows/online-demo-image.yml`). There a slow page is only named, because a shared runner says nothing about the host; the name of its processor stands beside the times.

### A proxy in front is required

The host's proxy must:
1. receive the whole request, headers and body, before it passes it on, with its own time limit;
2. take the whole reply from the container at once and hand it to the visitor at the visitor's speed;
3. cap open connections, per address and in all;
4. be the only way in: the container must not be reachable around it;
5. keep the browsers' connections open itself. The container answers one request per connection and then closes it, so nobody holds
   one open there; between proxy and container a new connection costs about 2 ms a file (measured on macOS over localhost).

**Why.** The container has 48 threads. `worker.py` and `--keep-alive 0` limit how long one slow visitor holds a thread: 5 seconds
for headers, 15 for a body, 30 for a reply that is not read, 2 to hang up. Connections beyond 48 wait their turn, and each may
use its full limit. So without the proxy one burst from one computer is enough, with no reconnecting, and the outage lasts about
(connections / 48) x limit. Measured without a proxy, on macOS over localhost only, when it had 16 threads:

| Connections opened once | `/healthz` answered again after |
|---|---|
| 160 with unfinished headers | about 50 s |
| 64 with a slow sign-in body | about 60 s |
| 64 that do not read a 20 MB reply | about 98 s |

With 48 threads the same sum gives about a third of these times, and 1,000 slow bodies would take about 5 minutes (not run).

**Check on the real host before the event.** On a founder's computer with Python 3.9 or later, from the repo root, with the exact
address judges open:

```bash
python3 services/studio/check_proxy.py https://demo.example.com --ip-header X-Forwarded-For
```

After `--ip-header` stands the name in `DEMO_IP_HEADER`; the `started` line in the log shows it as `ip_header`. The check does not
start without it, and its result holds for this name only: with another one it could not see that a visitor can invent an address.
It takes about two minutes, then asks you to change the network twice. It must end with `PASS`.
1. Two visitors send their request more slowly than the container allows (headers over 10 seconds, a body over 25): only a proxy
   that receives whole requests gets them an answer. A third reads a reply after 40 seconds.
2. It types up to 11 wrong passcodes, each with another invented address in every header that proxies use for one. The service must
   count them all as one visitor, so it must say "too many tries" at last. For a quarter of an hour after that, only the right
   passcode is taken from this network.
3. 160 connections of each kind are opened and held for 20 seconds, as far as the proxy's own limits allow, and `/healthz` must
   answer within 2 seconds every time.
4. It asks you to connect the computer to a second network (a phone without Wi-Fi shares its connection), and then to go back. One
   wrong passcode on the second network must not be counted with the others, and back on the first one the next must still be refused.
   A header that names one address for everybody can't be invented either, and then all judges would share one limit.

`--one-network` leaves part 4 out, for a machine where nobody can change the network. It never says `PASS`: it names what is not shown.
- `FAIL` on two networks, "one address for both": the header names something in front of the service, such as a load balancer, or
  the computer did not change its network. With "can't tell", the service was restarted in between or a quarter of an hour went by:
  run the whole check again.
- `FAIL` on a slow visitor: the proxy passes requests on as they arrive, or its own time limit is shorter than the check. Look
  in its settings for request and response buffering. Do not open the demo until the check passes.
- `FAIL` on the slow body only: first look in the log for `visitor_address_unreadable`; if it is there, fix `DEMO_IP_HEADER`.
- `FAIL` on an invented address: the proxy passes on what a visitor wrote. It must write the header itself, with one entry, the address
  of the connection and nothing else, or add that entry at the end.
- `FAIL` only on the 160, with `/healthz answered 429` or `503`, or too few connections opened: this may be the proxy's own
  cap refusing your computer. Run the check again while a second computer on another network runs the same command with
  `--watch`, which follows `/healthz` for five minutes. That one must say `PASS`. If it does, and the lines of
  the three slow visitors, the invented address and the two networks say `pass`, the demo may open.
- It cannot see three things, so check them by hand: response buffering is on in the host's settings (the demo's files are
  small enough that the reply lines pass without it); the connection cap, in the host's settings; and the container's own
  address, if it has one, tried from outside, must not answer. If the host cannot do these, use another host or put your own
  proxy in front.

### Judges who share one address

An office, a hotel or a mobile network often shows all its visitors as one address. After 100 wrong passcodes from one address
within 15 minutes, everybody there is refused, also with the right passcode, until 15 minutes after the first wrong one. It takes
somebody doing it on purpose, and the limit stays: it stops guessing. Judges who are already signed in are not affected.

**Before the event:**
- Ask the organisers whether the judges sit on one network. If they do, tell them the way around: open the demo with the phone's
  mobile data.
- Know how to restart the container. A restart clears the count; answers and approvals stay.

### Is it up?

`GET /healthz` answers `200 {"ok": true}` when the process runs and its database can be read, and anything else when not. It needs no sign-in and shows nothing about judges.
- **Host health check:** path `/healthz`.
- **Uptime monitor (any free one):** `https://<the demo address>/healthz`, every 5 minutes or faster, alert after two failures in a row, expect status 200 and the exact text `{"ok": true}`, with both brackets, message to a founder's phone or email. While the stand-in for the AI is on, the answer is `{"ok": true, "aiStandIn": true}`, so this monitor also tells when it was left on after a load run. During the load run its alert is right.
- **A second monitor** on `https://<the demo address>/demo/`, expecting status 200, notices missing screens.
