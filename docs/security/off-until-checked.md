# Off for real customers until checked

Status: the list of [ADR-0164](../decisions/ADR-0164-risky-changes-off-until-an-outside-check.md); it counts once that record is on `main`
Owner: both founders

Seven parts of Seshna stay off for real customers and real data until a person from outside, who can judge them, has checked them and the result is on record. Demos use made-up data only.

| Part | If it is wrong | What switches it on in our code | Who must check it | Check on record |
|---|---|---|---|---|
| Sign-in | A stranger gets in, or acts as somebody else | none | outside security expert | none |
| Separation of customers | One company sees the data of another | none | outside security expert | none |
| Secrets | Passwords and keys get out | none | outside security expert | none |
| Tax | Wrong VAT on invoices and returns | A country's tax file is marked "certified" (`country-pack`), or a key that signs tax files for real companies is added (`pack-signing-key`) | outside security expert and qualified accountant | none |
| Ledger | The books are wrong | Opening balances are posted for real (`opening-balances`), or the sales price pack is marked "certified" (`sales.trading_distribution`) | outside security expert and qualified accountant | none |
| Payroll | Wrong pay or deductions | The staff and salary pack is marked "certified" (`core.hrms_skeleton`) | outside security expert and qualified accountant | none |
| E-invoicing | The tax office refuses our invoices | The Saudi e-invoice pack is marked "certified" (`compliance.zatca_sa`) | outside security expert and qualified accountant | none |

**Every switch in this table is off today.** An automatic test compares this page with the code on every change. It turns red when a switch is on and its check is not on record.

**The worst that can happen:** code reaches the product that no person has read, and it holds a fault that both models missed.

**What "none" means.** The first three parts have no switch in the code. So the test counts them as not allowed for real customers: until all three have their check on record, every other switch on this page must stay off too.

**To switch something on**, each person named in "Who must check it" gives a result, and so does the security expert for the first three parts. A result says who checked, when, what and which version, and that it passed. It counts only for the versions it names. Both founders add their yes. Then this page names the result.

**The test can be got round**
- By an administrator who merges past it, or by someone who changes the automatic steps that run it.
- By code written to go round a switch.
- By a false line. The test cannot tell whether a founder really read something, or whether an outside check was good.

**What the test cannot see**
- A setting changed by hand on a server, or a real customer let in there. Nothing in the code prevents that today.
- An ordinary invoice that a person posts. The accounting engine books it, and no switch on this page stops it.
- A change made after a check when the version number stays the same.

**Changing this page, the test or a result** needs a founder's own read, with name and date.
