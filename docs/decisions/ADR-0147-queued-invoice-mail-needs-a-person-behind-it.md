# ADR-0147: A queued tax invoice mail is sent only with the rights of the person who queued it

Status: Proposed
Owner: partner
Approved by: pending (on the card about mail that no person sent, the partner answered "keep refusing" and Eldon answered on 2026-12-24 "keep refusing, and build automatic mail with a named person" as a later design; Eldon's agreement with this ADR as a whole is open; Tier 3 review of PR #970 and its follow-ups)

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
   runs before sending and when queueing, for the names it checks. Where the engine's own mail code reads the
   attachments, an invoice print is always refused unless our own mail context reads it, so a renamed or a new
   engine send method cannot make the invoice as the job either (it then fails and is retried). Two renames at
   once (the send method and the attachment reader) are not covered: only the pinned engine version protects
   there. A mail refused this way ends as Error and is not sent later by itself: after the fix those rows are
   sent again by hand (the engine upgrade steps, `docs/architecture/engine-version-policy.md`, step 11).
8. A ready-made print attachment of any DocType is refused (`mail_ready_print`; for an invoice
   `invoice_mail_ready_print`): no caller in our code or the engine sends one (the engine's mail form passes
   none; a notification queues parameters).
9. An Auto Repeat never mails a tax invoice: no person sends that mail. The new invoice is still made; nothing
   is rendered or queued, and the Auto Repeat's owner gets the `invoice_mail_no_sender` notice. Automatic invoice
   mail comes later, with a named person whose rights are checked at each send (Eldon's answer, 2026-12-24).

## Alternatives rejected
- Allow mail owned by Administrator: anyone who can configure an automated message could mail any invoice
  with every field; no recorded rule allows it.
- Run such mail as a named owner (as ADR-0064 does for scheduled agents): needs its own design and plan row.
- Clean ready-made HTML of private files instead of refusing it: matching everything the PDF maker loads is
  fragile, and the engine's own mail form never sends ready-made HTML.

## Consequences
- Mail that no person sent, carrying a tax invoice (for example a date-triggered notification or an Auto
  Repeat), stays refused. Both founders answered "keep refusing"; mail as Administrator is not coming later.
  Automatic mail is a later design of its own (run as a named owner, as ADR-0064 does for scheduled agents).
- Stored copies made before slice 8b are moved by a patch to their queue row, or, when no row ties them,
  detached (then readable by Administrator and the File's owner only). The File's owner keeps reading a copy;
  such copies were made before the slice 8a checks.
- Still open in ERP-025 (not closed here): prints of other DocTypes made from parameters keep upstream
  behaviour (made as the mail job), and so do files a caller renders itself before queueing (for example a
  payment request attaching its invoice's print, or a workflow action); stock and custom invoice layouts get
  only the "may read the invoice" check (decision 5). Outside this ADR but found with it (ADR-0016): every
  print-view PDF, a mailed invoice included, keeps a hidden link to the engine's own download method.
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
