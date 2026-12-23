# ADR-0139: The local demo host may use an AI provider to read free-form interview answers

Status: Proposed
Owner: eldon
Approved by: Eldon asked for this step in chat ("Start step 2", 2026-12-21); and the partner (sayegh9), 2026-12-23, verbatim "B" (accept as written), relayed on PR #898 by the partner's coordinator, at commit f5cd5637. The registration-number wording and masking below were corrected after that, for finding M5 of the partner's review

## Context
The interview asks 34 questions one at a time. An owner describes a business in a few sentences, in Arabic or English,
and code alone cannot read that. RULES 27 sends every model call through our gateway. The gateway has a metered router
but no provider adapter and no hosted service yet, and the demo has to work on a founder's machine now.

## Decision
- `python3 -m services.studio.apphost --ai` turns the connection on. Without the flag the host behaves as before and
  makes no model call. The host stays loopback only, with made-up data only, and says so when it starts.
- Calls go through `MeteredGatewayRouter` and `GatewayMeter` (ADR-0053), with one platform and one tenant cap:
  2 US dollars per run by default, 20 at most. A call that could pass the cap is refused before it is sent. The spend is
  printed when the host stops.
- The provider adapter lives in `services/studio/demo_ai.py`. It uses `claude-opus-5-5`, low effort, a fixed reply
  shape, no tools and no automatic retry. A refusal, a cut-off reply or an error is never sent again (ADR-0053).
- The model only points at facts. Code keeps a fact when the quote is in the owner's message and the value is in the
  quote; the owner then confirms. The model is not asked for a tax or company registration number, and
  one it returns is refused: code reads those two, and the owner confirms or types them.
- Phone numbers, e-mail addresses, IBANs and numbers of 8 digits or more are masked before a message leaves the machine.
  When the message mentions registration, a licence or tax, or answers a question about one, every code of five digits
  or more is masked too, except an amount written like 75,000. Pattern matching has gaps: a registration number in
  words, with fewer than five digits, written like an amount or split up in an unusual way, or in a message with no such word can still be sent.
  Names and amounts are not masked. This is why real customer data is not allowed here.
- Sign-in is the provider's own login or key on the founder's machine. The repo and the chat never hold it.
- When the AI fails or the cap is reached, the interview goes on one question at a time.
- No screen names the provider or the model.

## Alternatives rejected
- A larger set of rules instead of a model: brittle in two languages, and each new phrase needs code.
- Letting the model run the conversation: order, completion and every number must come from code.
- Calling the provider directly: no metering, no cap, and against RULES 27.
- The provider's automatic switch to another model after a refusal: ADR-0053 rules it out, and the interview has its own
  way to continue.

## Consequences
- The demo needs a provider account with credit and an internet connection.
- This is not the production path. A hosted or customer-facing use needs the gateway service, a data processing
  agreement, the approved region routes and a security review.

## Supersedes
none
