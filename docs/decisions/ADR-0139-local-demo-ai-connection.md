# ADR-0139: The local demo host may use an AI provider to read free-form interview answers

Status: Proposed
Owner: eldon
Approved by: Eldon asked for this step in chat ("Start step 2", 2026-12-21); and the partner (sayegh9), 2026-12-23, verbatim "B" (accept as written), relayed on PR #898 by the partner's coordinator, at commit f5cd5637. Changed after that acceptance, for the findings of the partner's review and of a second review: what the model points at and what code checks, registration and tax numbers, what is masked and its gaps, the cap as an estimate, the start-up check outside the router, provider retention, and the refusal of any company but the demo one

## Context
The interview asks 34 questions one at a time. An owner describes a business in a few sentences, in Arabic or English,
and code alone cannot read that. RULES 27 sends every model call through our gateway. The gateway has a metered router
but no provider adapter and no hosted service yet, and the demo has to work on a founder's machine now.

## Decision
- `python3 -m services.studio.apphost --ai` turns the connection on. Without the flag the host behaves as before and
  makes no model call. The host stays loopback only, with made-up data only, and says so when it starts.
- Calls go through `MeteredGatewayRouter` and `GatewayMeter` (ADR-0053), with one platform and one tenant cap:
  2 US dollars per run by default, 20 at most. A call that could pass the cap is refused before it is sent. The spend is
  printed when the host stops. Cap and spend are our own estimates, from the tokens and the provider's list price (4 US
  dollars per million tokens in, 20 out: https://platform.claude.com/docs/en/models/opus-5-5/overview, read 2026-12-23);
  the provider's bill decides.
- One call goes to the provider outside the router: at the start the host asks for the model's details, to check the
  sign-in. It holds no owner text.
- The connection refuses to start for any company but the demo one. The personal-data and region rules for model calls
  (ADR-0053) are not met here, so this path must never serve a real company.
- The provider adapter lives in `services/studio/demo_ai.py`. It uses `claude-opus-5-5`, low effort, a fixed reply
  shape, no tools and no automatic retry. A refusal, a cut-off reply or an error is never sent again (ADR-0053).
- The model only points at facts, each with a quote. Code keeps a fact when the quoted words are in the owner's message,
  and it stores them as the owner typed them. For a number, a text or the staff band, code also finds the value in those
  words (for the company name, anywhere in the message). A choice or a yes/no is refused when it contradicts what code
  reads there; when code can read nothing there, the fact rests on the owner's yes alone, and the chat marks it as a
  reading to check. Code does not check that a value answers the right question. Every fact waits for the owner's yes.
- When code finds instruction-like text in a message, only facts that code can read in it are kept.
- The model is not asked for the company registration or VAT number, and one it returns is refused. Code reads one that
  the owner sends on its own when asked, and a single 15-digit number in a message that names VAT or tax. The owner
  confirms it.
- Before a message leaves the machine, these are masked: the common shapes of phone numbers, e-mail addresses and IBANs;
  most numbers of 8 digits or more; and every unbroken code of five digits or more that does not read as an amount.
  An amount is 75,000, or a plain 75000 beside a currency (QR counts only after the number) or just after a word such
  as "above". When the message has one of the registration, licence or tax words in `free_text.py`, or answers a question
  about registration, VAT or e-invoicing, codes split by spaces, dots, dashes, slashes or underscores are masked too, and only 75,000 is an amount.
  In such a message, separate numbers with only such marks between them (2019. 3 branches) count as one, and are left
  out when they have five digits or more together.
- When a number is masked and code has not read it, the chat says a long number was left out and how to give it; when the
  AI call fails, it says instead that it cannot read the message. A masked e-mail address is not mentioned, because no
  question asks for one.
- Pattern matching has gaps. These can still be sent: a number in words or unusual characters; one with under five
  digits; one that reads as an amount; one that is split, in a message with none of those words or in another way (so
  also a short phone number such as 555 1234). Names and places are not masked. This is why real customer data is not
  allowed here.
- The provider keeps what it receives for a time. Its page says API inputs and outputs are deleted within 30 days, with
  exceptions, such as up to 2 years when its safety systems flag them
  (https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data, read 2026-12-23).
  Whether the founder's account has an agreement for a shorter time is UNVERIFIED.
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
