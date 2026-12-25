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

**Every switch in this table is off.** An automatic test compares this page with the code on every change, and stops the change if a switch is on without its check on record.

**What "none" means.** For the first three parts there is no switch in the code. The test counts them as not allowed for real customers: until all three have their check on record, every other switch on this page must stay off too.

**To switch a part on**, each person named in "Who must check it" gives a result. It goes into this folder as `outside-check-<part>-<number>.md`, with who, role, date, what was checked, at which version of the code, "passed", and the yes of both founders. Then this page names that file.

**What the test cannot see**
- A setting changed by hand on a server, or a real customer let in there. No switch in the code prevents that today.
- An ordinary invoice that a person posts: the accounting engine books it, and no switch on this page stops it.
- Whether a check was good, or whether the person exists. It only sees that a complete record is there.
- A small change made after a check. A new version needs a new check, and people have to notice.

**Changing this page, the test or a result** needs a founder's own read, with name and date.
