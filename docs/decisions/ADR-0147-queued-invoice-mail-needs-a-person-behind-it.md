# ADR-0147: A queued tax invoice mail is sent only with the rights of the person who queued it

Status: Proposed
Owner: partner
Approved by: pending (the partner answered "keep refusing" on the card about mail that no person sent; Eldon's answers on that card and on this ADR are open; Tier 3 review of PR #970 and its follow-up)

## Context
ERP-025 slice 8a (PR #965) made the bilingual tax invoice read every record with the signed-in user's rights.
Slice 8b (PR #970) carries that into queued email: the engine makes a mail's print attachment only when the
mail job sends it, and that job runs as Administrator. The review of #970 (round 1) found that this adds an
authorisation rule that no ADR records: who counts as the sender of a queued invoice mail, and which senders
are refused. ADR-0039 maps our roles to engine permissions; its fail-closed rules (Decision item 7) say there is "no
fallback to any administrator, system or guest-with-rights role".

## Decision
1. A queued mail that carries a Sales Invoice print attachment is made, PDF step included, with the rights of
   the mail's owner (the user who queued it), never with the rights of the job that sends it.
2. The owner must be a person: an enabled user who is not Administrator and not Guest. A mail owned by
   Administrator, by Guest, by a disabled user or by no user (deleted) is refused: nothing is sent, the queue
   row ends as Error with a stable code (`invoice_mail_no_sender` or `invoice_mail_sender_not_active`), it is
   not retried, and a notice is written for the owner, or for the System Managers when the owner is no active
   person.
3. A print attachment that arrives ready-made (HTML given by the caller) is refused
   (`invoice_mail_ready_print`); it is never cleaned. A layout that the engine renders with another PDF
   maker, or with its layout builder, is refused too (`invoice_mail_format_not_supported`).
4. Slice 8a exempts Administrator when the print view itself is opened, and slice 8b does not. The reason:
   in 8a, Administrator is a person signed in at a screen, and the engine's own rule lets that account read
   every field. In 8b, Administrator as a mail's owner almost always means no person at all: the scheduler,
   a date-triggered notification, a server script. Letting such a mail through would let anyone who can set
   up a notification or a script mail any invoice in full: an administrator fallback, which ADR-0039's
   fail-closed rules forbid.
5. The checks: our bilingual layout runs the slice 8a checks (every record and card, and hidden fields); a
   stock or other layout gets the check that the sender may read the invoice itself, not the card and
   hidden-field checks.
6. A person who sends from a request is checked at once, when the mail is queued, so the refusal reaches
   them; that check renders the print without logging it and without saving anything. A mail queued by a
   background job or an automated message is checked when it is sent.
7. While the engine's mail code that this design mirrors has changed (a checked method is gone), every
   queued mail with a tax invoice is refused (`invoice_mail_engine_changed`); other mail goes on. The check
   runs before sending, when queueing, and where the engine's own mail code reads the attachments, so a
   renamed engine method cannot make the invoice as the job either (it then fails and is retried).

## Alternatives rejected
- Allow mail owned by Administrator: anyone who can configure an automated message could mail any invoice
  with every field; no recorded rule allows it.
- Run such mail as a named owner (as ADR-0064 does for scheduled agents): needs its own design and plan row.
- Clean ready-made HTML of private files instead of refusing it: matching everything the PDF maker loads is
  fragile, and the engine's own mail form never sends ready-made HTML.

## Consequences
- Mail that no person sent, carrying a tax invoice (for example a date-triggered notification), stays refused.
  The partner answered the card "keep refusing" (built); Eldon's answer is open (the other options: allow as
  Administrator, or run as a named owner, which needs a design row). Nothing else breaks while it waits.
- Still open in ERP-025 (not closed here): Auto Repeat renders invoices before queueing, as Administrator;
  ready-made `html` attachments of other DocTypes keep upstream behaviour; stored copies made before this
  change keep their place on the email record.
- The stored invoice copy now sits on the queue row: it no longer shows on the invoice's email record, and
  when old queue rows are cleared by a raw delete the file stays. While the queue row exists the file is
  readable by System Managers and by its owner (for a mail sent at once that is the sender, who may open
  their own print); once the row is gone, only by Administrator and its owner.
- Who can read the refusal notice: without an active owner it goes to the System Managers, and without
  any System Manager to Administrator. In the product today nobody can read it: the engine screen that
  shows it is closed, and ADR-0039 (Proposed) gives normal users no right on it. "Never lost silently"
  holds only inside the engine (the queue row ends as Error with the code) until the first product route
  that mails an invoice brings our own notice.

## Supersedes
none
