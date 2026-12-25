# Off for real customers until checked

Status: the list of [ADR-0164](../decisions/ADR-0164-risky-changes-off-until-an-outside-check.md); it counts once that record is Accepted and on `main`
Owner: both founders

Seven parts of Seshna may not be used for real customers and real data until a person from outside, who can judge them, has checked them and the result is on record. The last four have switches in our code. The first three have none: there it is a promise, and nothing in the code stops us. Demos use made-up data only.

| Part | If it is wrong | What switches it on in our code | Who must check it | Check on record |
|---|---|---|---|---|
| Sign-in | A stranger gets in, or acts as somebody else | none | outside security expert | none |
| Separation of customers | One company sees the data of another | none | outside security expert | none |
| Secrets | Passwords and keys get out | none | outside security expert | none |
| Tax | Wrong VAT on invoices and returns | A country's tax file is marked "certified" (`country-pack`), or a key that signs tax files for real companies is added (`pack-signing-key`) | outside security expert and qualified accountant | none |
| Ledger | The books are wrong | Opening balances are posted for real (`opening-balances`), or the sales price pack is marked "certified" (`sales.trading_distribution`) | outside security expert and qualified accountant | none |
| Payroll | Wrong pay or deductions | The staff and salary pack is marked "certified" (`core.hrms_skeleton`) | outside security expert and qualified accountant | none |
| E-invoicing | The tax office refuses our invoices | The Saudi e-invoice pack is marked "certified" (`compliance.zatca_sa`) | outside security expert and qualified accountant | none |

**Every switch in this table is off today.** An automatic test compares this page with the code before and after each merge. It turns red when a switch is on without its check on record. For now, a change could switch off the step that tests it, and automatic updates of our tools are tested only after the merge. A second run that no change can touch is built; it stops a merge only after Eldon sets that on GitHub.

**The worst that can happen:** code that no person has read reaches the product, with a fault that both models missed.

**What "none" means.** The test holds back the rest instead: until the first three parts have their check on record, every switch on this page must stay off, and nothing else may be marked "certified".

**To switch something on**, each person named in "Who must check it" gives a result, and so does the security expert for the first three parts. A result says who checked, when, what and which version, and that it passed. It counts only for the versions it names. Both founders add their yes. Then this page names the result.

**The test can be got round**
- By an administrator who merges past it, or by someone who changes the automatic steps that run it.
- By code written to go round a switch.
- By a false line. Nothing proves a line that says a founder read something or said yes, or that an outside check was good.

**What an approval on GitHub proves: little.** GitHub does not ask for one before a merge. An old approval stays after an edit. Our AI agents work under both founders' accounts. So it proves neither that a person looked, nor that the last version was seen.

**What the test cannot see**
- A setting changed by hand on a server, or a real customer let in there.
- An ordinary invoice that a person posts: no switch on this page stops it.
- A change made after a check when the version number stays the same.
- Another text of ours that says less than the rule. ADR-0164 holds.

**Changing this page, the test, its second run or ADR-0164** needs the own read of both founders, with name and date. For a result or another step that runs the test, one founder is enough.

**Back to the old rule,** where a founder reads every risky change line by line: either founder's own word is enough. It counts once it stands, word for word with the time, as a comment on pull request #1095. Both sides look there before each risky merge.
