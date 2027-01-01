#!/usr/bin/env python3
"""Rebuilds `engineConfigRecords` of contracts/engine-rigid-fields.json from the source of the pinned engine apps and
fails when the list and the source differ (BPL-047). Run it when a pin in infra/dev/docker/engine-pins.json moves, and
when the list or a table below changes:

    python3 scripts/check_engine_rigid_list.py              downloads the pinned commits (about 2 minutes)
    python3 scripts/check_engine_rigid_list.py --source DIR  DIR/frappe, DIR/erpnext and DIR/hrms hold the source

The source is only parsed, never run. What belongs on the list: (1) every frappe record but PLAIN; (2) records whose save,
submit, cancel or deletion reaches a call that sends, changes configuration or access, writes a record found here (by any of these
rules, the whole record or one field of it), or cannot be followed; (3) records that a scheduled job names in its own file while it sends or writes, or in any file on the way to such a
call; (4) records that hold an expression or a template the engine evaluates, in a field made for code or in any text field that a call
in the source evaluates (scripts/engine_rigid_text.py), and the records that hold such a row; (5) records that a file shipped with the apps
attaches a notification, a workflow or another automation to; (6) row types that only listed records hold. A record found by (3),
(5) or (6) is in the list or in LEFT_OUT with the reason. A name in the list is found, or in BY_HAND with the reason.

The rules are applied again and again until a whole pass adds no name, and the list itself is never read for that, so one run
reports every name that is missing. What the search cannot follow puts the record on the list. Its limits and its exceptions stand in
scripts/engine_rigid_exceptions.py; an exception fails here when it no longer matches the source. The two ledger lists are
kept by hand; it only checks that their names are in the source. `switchFields` has its own search, scripts/check_engine_field_list.py.
"""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
import tarfile
import tempfile
import urllib.request
from collections import defaultdict
from pathlib import Path

import engine_rigid_exceptions
from engine_allowed_names import LIST as ALLOWED, problems as allowed_problems
from engine_rigid_source import APPS, ROWS, Source, deep, paths_of
from engine_rigid_text import TEXTS, Evaluated
from engine_rigid_walk import Reach, Walk

REPO = Path(__file__).resolve().parents[1]
LIST = REPO / "contracts" / "engine-rigid-fields.json"
PINS = REPO / "infra" / "dev" / "docker" / "engine-pins.json"

# frappe records that hold plain data. Every other frappe record is the framework's own and is on the list.
PLAIN = frozenset(n.strip() for n in """Address; Color; Communication; Communication Link; Contact; Contact Email;
Contact Phone; Country; Currency; Dynamic Link; Event; Event Notifications; Event Participants; Gender; Language;
Marketing Campaign; Note; Note Seen By; Print Heading; Salutation; Tag; Tag Link; ToDo""".split(";"))

SWITCH = "its fields that switch something on are in switchFields"
INPUT = "a scheduled job reads it as data; the record that turns the job on is listed"
OWN = "a scheduled job sets its status and writes nothing else from it"
WRITTEN = "a scheduled job writes it; the record that turns the job on is listed"


def names(text: str) -> list[str]:
    return [" ".join(n.split()) for n in text.split(";")]


# Found by a scheduled job, a shipped file or a row type and not on the list, with the reason. What a record's own save, submit,
# cancel or deletion does is never covered here. A record under SWITCH needs an entry in `switchFields`.
LEFT_OUT = {
    **dict.fromkeys(names("""Bank; Bank Account; Contact; Customer; Event; Manufacturing Settings; Project; Supplier"""), SWITCH),
    **dict.fromkeys(names("""Account; Accounting Period; Address; Asset Category; Asset Category Account; Asset Finance Book;
    BOM; Bank Transaction; Batch; Brand; Budget; Budget Account; Closed Document; Closing Stock Balance;
    Communication; Cost Center; Coupon Code; Currency; Delivery Note; Delivery Note Item; Depreciation Schedule; Dynamic
    Link; Event Participants; Item; Item Group; Item Reorder; Job Applicant; Job Card;
    Note; POS Invoice; POS Invoice Item; Packed Item; Packing Slip; Packing Slip Item; Payment Entry; Payment Entry
    Reference; Price List; Product Bundle; Project Template; Prospect; Purchase Invoice; Purchase Invoice Advance;
    Purchase Invoice Item; Purchase Order; Purchase Order Item; Purchase Receipt; Purchase Receipt Item; Purchase Receipt
    Item Supplied; Purchase Taxes and Charges; Purchase Taxes and Charges Template; Quotation; Quotation Item; Sales
    Invoice; Sales Invoice Advance; Sales Invoice Item; Sales Order; Sales Order Item; Sales Partner; Sales Taxes and
    Charges; Sales Team; Serial No; Serial and Batch Bundle; Serial and Batch Entry; Shipping Rule; Staffing Plan;
    Staffing Plan Detail; Stock Entry; Stock Entry Detail; Stock Reconciliation; Stock Reconciliation Item; Subcontracting
    Order; Subcontracting Receipt; Subcontracting Receipt Item; Subcontracting Receipt Supplied Item; Supplier Quotation;
    Supplier Quotation Item; Tag; Task Depends On; Task Type; ToDo; UOM; UOM Conversion Detail; Warehouse; Work Order"""), INPUT),
    **dict.fromkeys(names("""Contract; Issue; Job Opening; Lead; Opportunity; Payment Schedule; Task"""), OWN),
    **dict.fromkeys(names("""Attendance; Exchange Rate Revaluation; Job Requisition; Quality Review"""), WRITTEN),
    "Campaign": "it holds the schedule of an Email Campaign, which is listed and does the sending",
}
SETTING = "a setting that sending reads"
SCORES = "it scores suppliers, and a score can mail one"
TOOL = "a tool that writes or changes records in bulk"
MAILS = "it mails or posts for many records from its own buttons"
ACCESS = "it grants access or sets who may approve"
# On the list for a reason the search does not look for.
BY_HAND = {
    "Delivery Settings": SETTING,
    "Supplier Scorecard Standing": SCORES,
    **dict.fromkeys(("BOM Update Tool", "Bank Clearance", "Bank Reconciliation Tool", "Bulk Salary Structure Assignment",
                     "Bulk Transaction Log", "Employee Attendance Tool", "Import Supplier Invoice", "Leave Control Panel",
                     "Opening Invoice Creation Tool", "Payment Reconciliation", "Rename Tool",
                     "Shift Assignment Tool", "Upload Attendance"), TOOL),
    "Delivery Trip": MAILS,
    **dict.fromkeys(("Authorization Control", "Authorization Rule", "Portal User"), ACCESS),
    "Leave Policy": "its rows say what a daily job allocates",
    "Subscription Settings": "a setting of the daily job that makes invoices",
}
# Framework records that any document may get. Making one is no configuration, access or send.
EVERYDAY = frozenset(("Comment", "File", "Document Follow", "Version", "DefaultValue", "Activity Log", "Error Log", "Transaction Log"))
# Shipped files that attach an automation to a record: which key names the record.
SHIPPED = {"Notification": "document_type", "Workflow": "document_type", "Assignment Rule": "document_type",
           "Milestone Tracker": "document_type", "Webhook": "webhook_doctype", "Auto Repeat": "reference_doctype",
           "Server Script": "reference_doctype", "Energy Point Rule": "reference_doctype", "Client Script": "dt"}
# Hooks that run when the apps are installed or migrated.
INSTALL = ("before_install", "after_install", "after_app_install", "after_migrate", "setup_wizard_stages", "setup_wizard_complete")


class Exceptions:
    """The tables of scripts/engine_rigid_exceptions.py, taken apart."""

    def __init__(self, guarded: dict[str, str], not_followed: dict[str, str], opened: dict[str, str], installed: dict[str, str] | None = None,
                 data: dict[str, str] | None = None, untraced: dict[str, str] | None = None):
        self.installed = installed or {}
        self.data = frozenset(name for block in (data or {}).values() for name in names(block))
        self.untraced = dict(p.split("=") for block in (untraced or {}).values() for p in block.split())
        self.guards = [g for names in guarded for g in names.split("; ")]
        self.cuts = dict(p.partition("=")[::2] for block in (*guarded.values(), *not_followed.values()) for p in block.split())
        lines = [line.split(" | ") for block in opened.values() for line in block.strip().splitlines()]
        self.digests = {path.strip(): digest for path, _, digest in lines}
        self.open = frozenset((path.strip(), call) for path, calls, _ in lines for call in calls.split("; "))

    def problems(self, src: Source, refused: set[str], switches: dict, met: set[str], used: set[tuple], setup: set[str],
                 texts: Evaluated) -> list[str]:
        """The entries that no longer match the source, the list or the search."""
        out = []
        for guard in self.guards:
            name, _, field = guard.partition(".")
            if field not in switches.get(name, []) if field else name not in refused:
                out.append(f"exception {guard}: a mapping can set it up now, so the functions it guards count")
        out += [f"exception {n}: installing the apps sets it up; say in INSTALLED what its functions do then"
                for n in sorted(setup & {*self.guards} - self.installed.keys())]
        out += [f"exception {n}: it is in INSTALLED and no installation sets it up" for n in sorted(self.installed.keys() - setup)]
        for path, digest in (*self.cuts.items(), *self.digests.items(), *self.untraced.items()):
            if path.endswith("."):
                continue
            if path not in src.funcs:
                out.append(f"exception {path}: the function is not in the source")
            elif (now := src.digest(path)) != digest:
                out.append(f"exception {path}: the function changed, read its reason again (its digest is now {now})")
        out += [f"{path} evaluates a text that the search cannot follow back to a field; give the reason in TEXT_NOT_TRACED"
                for path in sorted(texts.lost - self.untraced.keys())]
        out += [f"exception {path}: its text is followed now" for path in sorted(self.untraced.keys() - texts.lost)]
        out += [f"exception {name}: no such field needs a reason" for name in sorted(self.data - {f"{r}.{f}" for r, f in evaluated(src, texts)})]
        out += [f"exception {path}: the search never meets it" for path in sorted(self.cuts.keys() - met)]
        return out + [f"exception {path} | {call}: no record needs it" for path, call in sorted(self.open - used)]


EXCEPTIONS = Exceptions(engine_rigid_exceptions.GUARDED, engine_rigid_exceptions.NOT_FOLLOWED, engine_rigid_exceptions.OPEN,
                        engine_rigid_exceptions.INSTALLED, engine_rigid_exceptions.TEXT_IS_DATA, engine_rigid_exceptions.TEXT_NOT_TRACED)


def evaluated(src: Source, texts: Evaluated) -> set[tuple[str, str]]:
    """(record, field) for each field whose text the engine evaluates, and for each field that is made to hold code."""
    out = {(n, f["fieldname"]) for n, t in src.types.items() for f in t.get("fields", []) if f.get("fieldtype") == "Code" and f.get("options") != "Email"}
    for record, field in texts.fields:
        for n in src.types if record is None else {record} & src.types.keys():
            if src.fields[n].get(field, {}).get("fieldtype") in TEXTS:
                out.add((n, field))
    return out


def one_pass(src: Source, walk: Walk, held: set[str], ledger: set[str], given: frozenset, exceptions: Exceptions) -> tuple[dict[str, set[str]], dict[str, set[str]], set[tuple]]:
    """(record -> why its own save puts it on the list, record -> why something else does, exceptions used by the save of a
    record that stays usable). A write to a record of `given` counts, of the whole record or of one field."""
    saved, other = defaultdict(set), defaultdict(set)
    for name, kind in src.types.items():
        if kind["app"] == "frappe" and name not in PLAIN:
            other[name].add("a record of the framework")
    writes = Reach(walk, {n: walk.lifecycle(n) for n in src.types if n not in ledger}, given, exceptions.open)
    for name, why in writes.each().items():
        saved[name] |= why
    for name, kind in src.types.items():
        if name in held or any(f.get("options") in held for f in kind.get("fields", []) if f.get("fieldtype") in ROWS):
            saved[name].add("it holds an expression that the engine evaluates")
        if any("evaluates" in walk.run(k)["acts"] and src.funcs[k[0]]["mod"] == kind["path"] for k in writes.ran.get(name, ())):
            saved[name].add("its save checks text that the engine evaluates")
    jobs = {p for app in APPS for p in paths_of(src.hooks[app].get("scheduler_events") or {}) if "." in p}
    runs = Reach(walk, {p: [walk.key(src.function(p, "the scheduled job"), None, {})] for p in jobs}, given, exceptions.open, into=True)
    runs.each()
    for path, keys in runs.ran.items():
        facts = [walk.run(k) for k in keys]
        if not any(f["acts"] or f["sets"] or f["writes"] or f["open"] for f in facts):
            continue
        own = src.funcs[src.function(path, "the scheduled job")]["mod"]
        for k, f in zip(keys, facts):
            if k in runs.hit or src.funcs[k[0]]["mod"] == own:
                for name in f["names"]:
                    other[name].add(f"the scheduled job {path.rsplit('.', 1)[1]} reads it")
    for name, why in src.attached.items():
        if name in src.types:
            other[name] |= why
    return {n: why for n, why in saved.items() if why}, {n: why for n, why in other.items() if why}, writes.used


def found(src: Source, ledger: set[str], left_out, by_hand, exceptions: Exceptions) -> tuple:
    """(saved, other, row types, functions cut, exceptions used, records that an installation writes, texts), with `saved` and `other` as in `one_pass`. Passes are repeated
    until one adds no name, whichever rule found the names before it. It starts from the source and the tables of this file and
    never reads the list, so one run reports every name that is missing. The ledger records and LEFT_OUT are no
    reason here (see the limits in scripts/engine_rigid_exceptions.py)."""
    walk, names = Walk(src, tuple(exceptions.cuts)), frozenset()
    texts = Evaluated(src, walk)
    held = {n for n, f in evaluated(src, texts) if f"{n}.{f}" not in exceptions.data}
    rows: set[str] = set()
    while True:
        saved, other, used = one_pass(src, walk, held, ledger, names - EVERYDAY, exceptions)
        new = frozenset({*saved, *(n for n in other if n not in left_out), *by_hand} & src.types.keys() | names) - ledger
        rows |= rows_of(src, {*new, *ledger})
        if (new := new | (rows - left_out.keys())) == names:
            met = set(walk.cut_met)
            return saved, other, rows, met, used, installs(src, walk), texts
        names = new


def installs(src: Source, walk: Walk) -> set[str]:
    """Records that installing or migrating the apps writes."""
    steps = {p for app in APPS for hook in INSTALL for p in paths_of(src.hooks[app].get(hook) or ())}
    runs = Reach(walk, {p: [walk.key(src.function(p, "the install step"), None, {})] for p in steps}, frozenset(), frozenset())
    return set().union(*(walk.run(k)["writes"] | walk.run(k)["sets"] for k in runs.every))


def rows_of(src: Source, refused: set[str]) -> set[str]:
    """Row types whose every holder is refused, and rows of those."""
    holders = defaultdict(set)
    for name, kind in src.types.items():
        for f in kind.get("fields", []):
            if f.get("fieldtype") in ("Table", "Table MultiSelect") and f.get("options"):
                holders[f["options"]].add(name)
    out: set[str] = set()
    while new := {n for n, held in holders.items() if n in src.types and n not in refused | out | PLAIN and held <= refused | out}:
        out |= new
    return out


def problems(src: Source, data: dict, left_out=None, by_hand=None, exceptions=None) -> list[str]:
    """Every difference between the list and the source."""
    left_out, by_hand = LEFT_OUT if left_out is None else left_out, BY_HAND if by_hand is None else by_hand
    exceptions = EXCEPTIONS if exceptions is None else exceptions
    ledger, listed = {*data["ledgerRecords"], *data["ledgerRepostRecords"]}, set(data["engineConfigRecords"])
    refused, switches, out = ledger | listed, data["switchFields"], []
    saved, other, rows, met, used, setup, texts = deep(found, src, ledger, left_out, by_hand, exceptions)
    hits = {n: saved.get(n, set()) | other.get(n, set()) for n in saved.keys() | other.keys()}
    for name in sorted(hits.keys() - refused):
        if name in saved or name not in left_out:  # a reason in LEFT_OUT never covers what the record's own save does
            out.append(f"{name} is missing from the list: {'; '.join(sorted(saved.get(name) or hits[name])[:3])}")
    out += [f"{n} is missing from the list: only listed records hold this row type" for n in sorted(rows - refused - left_out.keys())]
    out += [f"{n} is on the list and the search has no reason for it" for n in sorted(listed - hits.keys() - rows - by_hand.keys())]
    out += [f"{n} is on the list and not in the source" for n in sorted(refused - src.types.keys())]
    out += [f"{n} is in LEFT_OUT and also on the list, or the search does not find it" for n in sorted(left_out)
            if n in refused or n not in hits.keys() | rows]
    out += [f"{n} is in BY_HAND and not on the list, or the search finds it" for n in sorted(by_hand) if n not in listed or n in hits.keys() | rows]
    out += [f"{n} is left out for its switch fields and has none" for n, why in sorted(left_out.items()) if why == SWITCH and n not in switches]
    for name, fields in switches.items():
        has = src.fields.get(name, {})
        out += [f"{name}.{f} is in switchFields and not in the source" for f in fields if f not in has]
    return out + src.unknown_names() + exceptions.problems(src, refused, switches, met, used, setup, texts)


def pinned() -> dict[str, str]:
    apps = json.loads(PINS.read_text(encoding="utf-8"))["x-pins"]["apps"]
    return {app: apps[app]["commit"] for app in APPS}


def download(root: Path) -> None:
    for app, commit in pinned().items():
        if not re.fullmatch(r"[0-9a-f]{40}", commit):
            raise ValueError(f"{app} has no full commit in {PINS.name}")
        with urllib.request.urlopen(f"https://codeload.github.com/frappe/{app}/tar.gz/{commit}", timeout=120) as r:
            with tarfile.open(fileobj=io.BytesIO(r.read()), mode="r:gz") as tar:
                for m in tar:
                    path = Path(m.name)
                    if m.isfile() and path.suffix in (".py", ".json") and ".." not in path.parts and not path.is_absolute():
                        to = root.joinpath(app, *path.parts[1:])
                        to.parent.mkdir(parents=True, exist_ok=True)
                        to.write_bytes(tar.extractfile(m).read())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", type=Path, help="a folder with the source of the pinned commits; downloaded without it")
    args = ap.parse_args()
    data, allowed = (json.loads(path.read_text(encoding="utf-8")) for path in (LIST, ALLOWED))
    with tempfile.TemporaryDirectory() as tmp:
        if args.source is None:
            download(Path(tmp))
        src = Source(args.source or Path(tmp), SHIPPED)
        bad = problems(src, data) + allowed_problems(src, allowed, data, pinned())
    if data.get("searchedAt") != pinned():
        bad.append(f"searchedAt in {LIST.name} differs from the pinned commits; set it after the list fits the source")
    print("\n".join(bad) or f"Engine list OK ({len(src.types)} record types, {len(data['engineConfigRecords'])} on the list, "
                            f"{len(allowed['names'])} that a mapping may name)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
