# ADR-0139: The local demo host may use an AI provider to read free-form interview answers

Status: Proposed
Owner: eldon
Approved by: Eldon. On 2026-12-24 Eldon wrote in chat, verbatim "Merge both", in answer to the question "Merge #898 and #899 now?", which said that this also means yes to the nine rules for the demo AI (P1 to P9), to made-up data only, and to reorder levels staying off until an owner asks. The partner still has to confirm what changed after 0708d729 (parts of P1, P5, P7 and P8, listed below, and that the chat list and the plan page show the owner's whole sentence), so the status stays Proposed. What happened before: Eldon asked for this step in chat ("Start step 2", 2026-12-21). The partner (sayegh9) accepted this ADR as written at commit f5cd5637 on 2026-12-23, verbatim "B" (accept as written), relayed on PR #898 by the partner's coordinator. The text changed after that, for the findings of reviews by AI agents and of an agent's second read of the risky parts. The partner (sayegh9) accepted the new wording at commit 0708d729 on 2026-12-23, verbatim "Demo AI rules: A", relayed on PR #898 by the partner's coordinator. A was: accept the new wording with one change, that the chat must say so ("I took Yes") when the owner has confirmed a VAT number, answers "I don't know" to "registered for VAT?" and the system stores Yes. That condition is met at the commit that adds this sentence: the chat then says "I took Yes for VAT registration, because you gave a VAT number" (P8). Parts of P1, P5, P7 and P8 changed after 0708d729, so the partner's answer does not cover them: a message that is only a code is not sent, letters of any alphabet may split it, and a tax word in an e-mail address counts (P1), which questions may stay open, that a question is not an answer, that "100" is not "100+" and that "I don't know" with more than filler words beside it takes no usual setting (P5), what happens when there is no registration number (P7), how the Yes is taken back and what is asked when the number is given again (P8). The approvals posted from the partner's account at 207d9c5a and 0708d729 were code reviews by an AI agent. The lines that change a promise carry a mark in the Decision. Written by 207d9c5a: P1 (more numbers are masked), P2 (a choice or yes/no may rest on the owner's yes alone), P3 (any company but the demo one is refused), P4 (a flagged message keeps only what code can read). New after 207d9c5a: P5 (a plain answer counts at once; a short message waits for a yes when the AI fails; which questions may stay open), P6 (which plain numbers count as an amount), P7 (when a registration number is read, how it is stored, and what happens when there is none), P8 (the usual answer on VAT registration when there is a VAT number, and what is asked when the two disagree), P9 (going back to a confirmed answer). The other new lines describe the code: the cap as an estimate, the start-up check outside the router, what masking misses and provider retention

## Context
The interview asks 35 questions one at a time. An owner describes a business in a few sentences, in Arabic or English,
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
- (P3) The connection refuses to start for any company but the demo one. The personal-data and region rules for model
  calls (ADR-0053) are not met here, so this path must never serve a real company.
- The provider adapter lives in `services/studio/demo_ai.py`. It uses `claude-opus-5-5`, low effort, a fixed reply
  shape, no tools and no automatic retry. A refusal, a cut-off reply or an error is never sent again (ADR-0053).
- The model only points at facts, each with a quote. Code keeps a fact when the quoted words are in the owner's message,
  and it stores them as the owner typed them, with the rest of their sentence: the chat list and the plan page show the
  whole sentence, with "…" where something was left out. For a number, a text or the staff band, code also finds the value in those
  words (for the company name, anywhere in the message). Invisible marks are taken out of a text value. Code does not
  check that a value answers the right question. Every fact the model points at waits for the owner's yes.
- (P2) A choice or a yes/no is refused when it contradicts what code reads in the quoted words; when code can read
  nothing there, the fact rests on the owner's yes alone, and the chat marks it as a reading to check.
- (P4) When code finds instruction-like text in a message, only facts that code can read in it are kept.
- (P5) A plain answer to the question on the screen (yes or no, one number without separators, the name of one option)
  is read by code and counts at once. "I don't know", "skip" or "later" takes the usual setting at once where there is
  one, in a message of up to five words, and only with filler words such as "sorry" or "yet" beside it. A message that
  says more ("yes, not sure when", "registered, number later") never takes the usual setting: the AI reads it, or the
  question is asked again; without the flag it is asked again too. "skip?" is a question, so it takes no usual setting.
  A bare "100" is not "100+": code takes no staff band from it, and refuses an AI's "100+" for it. With the AI on, both
  go to the AI; when it finds no answer, or is down, the question is asked again. When the AI fails, a short message (up
  to eight words) that code can take as the answer waits for a yes too; after three that it cannot read, the question is
  left open, and the chat says so. One that is flagged, that is a question, or that says "I don't know" and more, is not
  used and not counted; at the company name only a question mark makes it a question, because a name may open like one
  ("May I Foods"). When the AI works and finds nothing, the question is asked again; only the registration and VAT
  numbers are left open after three such messages. The company name and the country are asked until they are answered.
- (P9) When the owner goes back to an answer that was already confirmed, the change that was waiting for a yes is
  dropped, and the chat says which answer it kept.
- (P7) The model is not asked for the company registration or VAT number, and one it returns is refused. Code reads one
  of 5 to 15 digits that the owner sends on its own while its question is on the screen, and a single unbroken
  15-digit number in a message that names VAT or tax. While a list waits for a yes, the next question is not on the screen. A number written
  with only digits, spaces, dots, dashes, slashes and underscores is stored as digits only; one with letters is stored as
  typed. The owner confirms it. When the owner answers that there is none ("no", "we are not registered"), the number is
  left empty, with a flag for a person; "not registered" at the VAT number also answers the question about VAT
  registration, and waits for a yes when that is new.
- (P8) Once the owner has confirmed a VAT number, the usual answer to "registered for VAT" is Yes. The chat says that it
  took Yes for that reason, and that "we are not registered" takes it back. When a VAT number and the answer to that
  question still disagree at the end, the chat gives the reason and asks again: for the number when the owner said No,
  and for the registration when the No was only the usual answer or when the owner gives the number once more.
- (P1) Before a message leaves the machine, these are masked: the common shapes of phone numbers, e-mail addresses and
  IBANs; most numbers of 8 digits or more; and every unbroken code of five digits or more that does not read as an
  amount. When the message, as the owner typed it, has one of the registration, licence or tax words in `free_text.py`
  (also in an e-mail address: tax@...), or comes while the next question (shown or not) is about registration, VAT or
  e-invoicing, codes split by spaces, dots, dashes, slashes or underscores are masked too, and only 75,000 is an amount.
  In such a message, separate numbers with only such marks between them (2019. 3 branches) count as one, and are left
  out when they have five digits or more together. A message that is only one code of five digits or more is not sent at
  all while such a question is next, or when letters of any alphabet split its digits (1234-CD-56, 1234-أب-56) and it is
  typed with letters, digits, dashes and slashes only. An answer of numbers glued to words (10فروع 200موظف) is held back
  the same way; with spaces between them it is sent. Typed with spaces around the letters (1234 CD 56), or with another
  mark such as brackets, quotes, #, dots, underscores or a long dash, it can still be sent.
- (P6) An amount is 75,000, or a plain 75000 on the same line as a currency beside it or a word such as "above" just
  before it. SR, LE and QR (in capitals) count after the number; SR and LE also count between such a word and the number
  ("above SR 75000"). "SR 75000" without such a word, and a number before "QR code", are masked: they may be codes.
- When a number is masked and code has not read it, the chat says a long number was left out and how to give it; when the
  AI call fails, it says instead that it cannot read longer messages. A masked e-mail address is not mentioned, because no
  question asks for one.
- Pattern matching has gaps. These can still be sent: a number in words or unusual characters; one with under five
  digits; one that reads as an amount; one that is split, in a message with none of those words or in another way (so
  also a short phone number such as 555 1234, and 1234-CD-56 inside a sentence). Names and places are not masked. This is why real customer data is not
  allowed here.
- The provider keeps what it receives for a time. Its page says API inputs and outputs are deleted within 30 days, with
  exceptions, such as up to 2 years when its safety systems flag them
  (https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data, read 2026-12-23).
  Whether the founder's account has an agreement for a shorter time is UNVERIFIED.
- Sign-in is the provider's own login or key on the founder's machine. The repo and the chat never hold it.
- When the AI fails or the cap is reached, the interview goes on one question at a time.
- No screen names the provider or the model.

Changed on 2026-12-25 (WEB-062, #1091), for the second walk through the demo; to be confirmed by both founders with that pull request:
- The first message of a chat is read like any other, unless it is only a greeting. What is found in it waits for a yes. When there is
  nothing about the business in it, it is answered like a greeting.
- (P5) "I don't know" leaves a question without a usual setting open at once; the company name and the country are still asked again.
  When the AI fails, the chat no longer calls a short answer a longer message, and a yes or a no is no company name.
- (P7) Code also reads the VAT number inside a sentence: one single run of exactly 15 digits, also with spaces, dots, dashes, slashes or
  underscores in it or "SA" in front. The word beside it has to name VAT or tax; without any such word it counts only when the chat has
  just asked for the number or the plan lacks it. It is not read when the word beside it names another number (phone, bank account, card,
  ID, order, invoice, licence). It waits for a yes, as before.
- (P7, P1) A number of 15 digits that begins with 784 has the form of an Emirates ID, which is personal. When code finds one, it
  is taken out before anything reads the message: it reaches neither the AI nor the plan, the stored conversation or a log, and the chat
  says so. Nothing else in that message is read as an answer, because an amount can be cut (of "12,784, 1990, 1234567, 1" only "12," is
  left): the chat asks the same question again, and after a first message it says that it did not read the rest. In the note of a decision on
  the plan the ID is taken out before the decision is recorded. On the demo host this also happens to what the mask of P1 finds in it (phone
  numbers, e-mail addresses, IBANs, numbers of 8 digits or more, so also an amount without separators): an option of the approval flow that
  only this host switches on (`mask_notes`, ADR-0124). A note that is longer than
  1,000 characters, as it was written or once it is cleaned and masked, is refused and nothing is recorded. When only the cleaning makes it
  too long (rare combining marks), the one-time code is used up by then, and the owner asks for a new one. A line break of any kind, or an
  invisible character, between the ID and another digit does not hide it. Code finds it in Latin, Arabic,
  Persian and full-width digits, in one piece or with any signs or spaces between the digits: any characters that Unicode counts neither
  as letters nor as numbers. A number in front that begins like an ID does not hide the one behind it.
  Because a rare line break (vertical tab, form feed, U+0085) is now kept as a line break, an instruction to the assistant with one inside a
  word is not flagged, the same as with an ordinary line break.
  With other signs than spaces, dots, dashes, slashes and underscores, or with more than three of those together, the year in it has to
  begin with 19 or 20, so that most lists of amounts stay; a list that still reads like an ID is taken out too, also when it
  starts inside an amount ("12,784; 20,000; 15,000; 30,000"). Code does not find one in words, with letters or a raised digit between
  its digits, with a digit too many or too few, two written in one piece (30 digits), one split over two messages, or one in the digits
  of another script: such a number stays in the stored conversation or the note, and what the mask of P1 leaves
  of it can reach the AI. (This point was written anew on 2026-12-26, #1093.)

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
