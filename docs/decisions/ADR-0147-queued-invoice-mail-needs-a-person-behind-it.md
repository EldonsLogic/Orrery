# ADR-0147: A queued tax invoice mail is sent only with the rights of the person who queued it

Status: Proposed
Owner: partner
Approved by: pending (founder answer on the "mail that no person sent" card below; Tier 3 review of PR #970)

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
   (`invoice_mail_ready_print`); it is never cleaned.
4. Slice 8a exempts Administrator when the print view itself is opened, and slice 8b does not. The reason:
   in 8a, Administrator is a person signed in at a screen, and the engine's own rule lets that account read
   every field. In 8b, Administrator as a mail's owner almost always means no person at all: the scheduler,
   a date-triggered notification, a server script. Letting such a mail through would let anyone who can set
   up a notification or a script mail any invoice in full: an administrator fallback, which ADR-0039's
   fail-closed rules forbid.

## Alternatives rejected
- Allow mail owned by Administrator: anyone who can configure an automated message could mail any invoice
  with every field; no recorded rule allows it.
- Run such mail as a named owner (as ADR-0064 does for scheduled agents): needs its own design and plan row.
- Clean ready-made HTML of private files instead of refusing it: matching everything the PDF maker loads is
  fragile, and the engine's own mail form never sends ready-made HTML.

## Consequences
- Mail that no person sent, carrying a tax invoice (for example a date-triggered notification), stays refused
  until the founders answer the open card: keep refusing (built), allow as Administrator, or run as a named
  owner (needs a design row). Nothing else breaks while it waits.
- Still open in ERP-025 (not closed here): Auto Repeat renders invoices before queueing, as Administrator;
  ready-made `html` attachments of other DocTypes keep upstream behaviour; stored copies made before this
  change keep their place on the email record.
- The stored invoice copy now sits on the queue row: it no longer shows on the invoice's email record, and
  when old queue rows are cleared by a raw delete the file stays, readable only by Administrator.

## Supersedes
none
