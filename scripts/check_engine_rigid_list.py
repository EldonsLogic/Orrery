#!/usr/bin/env python3
"""Rebuilds `engineConfigRecords` of contracts/engine-rigid-fields.json from the source of the pinned engine apps and
fails when the list and the source differ (BPL-047). Run it when a pin in infra/dev/docker/engine-pins.json moves, and
when the list or a table below changes:

    python3 scripts/check_engine_rigid_list.py              downloads the pinned commits (about 1 minute)
    python3 scripts/check_engine_rigid_list.py --source DIR  DIR/frappe, DIR/erpnext and DIR/hrms hold the source

The source is only parsed, never run. What the search finds: (1) every frappe record but PLAIN; (2) records whose save,
submit or cancel reaches a call that sends, or that changes configuration or access; (3) records that a scheduled job
reads while it sends or writes, and records that hold an expression or a template the engine evaluates; (4) records that a file shipped with the apps attaches a notification, a workflow or
another automation to; (5) row types that only listed records hold. Each record found is in the list, or in LEFT_OUT
with the reason. Each name in the list is found, or in BY_HAND with the reason.

What it cannot see: a method picked by name at run time (getattr, run_method, an unusual receiver), a send from the
browser code or a template, what a button does, and anything outside the three apps. It reads calls, not behaviour.
The two ledger lists and `switchFields` are kept by hand; it only checks that their names are in the source.
"""
from __future__ import annotations

import argparse
import ast
import io
import json
import re
import sys
import tarfile
import tempfile
import urllib.request
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
LIST = REPO / "contracts" / "engine-rigid-fields.json"
PINS = REPO / "infra" / "dev" / "docker" / "engine-pins.json"
APPS = ("frappe", "erpnext", "hrms")

# frappe records that hold plain data. Every other frappe record is the framework's own and is on the list.
PLAIN = frozenset(n.strip() for n in """Address; Color; Communication; Communication Link; Contact; Contact Email;
Contact Phone; Country; Currency; Dynamic Link; Event; Event Notifications; Event Participants; Gender; Language;
Marketing Campaign; Note; Note Seen By; Print Heading; Salutation; Tag; Tag Link; ToDo""".split(";"))

SWITCH = "its fields that switch something on are in switchFields"
INPUT = "a scheduled job reads it as data; the record that turns the job on is listed"
OWN = "a scheduled job sets its status and writes nothing else from it"
WRITTEN = "a scheduled job writes it; the record that turns the job on is listed"
# Found by the search and not on the list, with the reason. A record under SWITCH needs an entry in `switchFields`.
LEFT_OUT = {
    **dict.fromkeys(("Bank", "Bank Account", "Contact", "Customer", "Event", "Manufacturing Settings", "Project", "Supplier"), SWITCH),
    "Task": "closing a task tells the user who assigned it, and only when it is assigned",
    "Campaign": "it holds the schedule of an Email Campaign, which is listed and does the sending",
    **dict.fromkeys(("Account", "Asset Category", "Asset Category Account", "Asset Finance Book", "Bank Transaction",
                     "Communication", "Cost Center",
                     "Depreciation Schedule", "Event Participants", "Interview Feedback", "Item", "Item Reorder", "Job Applicant",
                     "Journal Entry Account", "Payment Entry Reference", "Purchase Invoice Advance", "Sales Invoice Advance",
                     "Note", "Purchase Order Item", "ToDo", "UOM", "UOM Conversion Detail", "Warehouse"), INPUT),
    **dict.fromkeys(("Delivery Note", "Packing Slip", "Payment Entry", "Purchase Invoice", "Purchase Order", "Purchase Receipt",
                     "Quotation", "Sales Invoice", "Sales Order", "Supplier Quotation"), INPUT),
    **dict.fromkeys(("Asset Maintenance Log", "Issue", "Job Opening", "Lead", "Opportunity", "Payment Schedule"), OWN),
    **dict.fromkeys(("Attendance", "Exchange Rate Revaluation", "Journal Entry", "Quality Review"), WRITTEN),
}
SETTING = "a setting that sending reads"
SCORES = "it scores suppliers, and a score can mail one"
TOOL = "a tool that writes or changes records in bulk"
MAILS = "it mails or posts for many records from its own buttons"
ACCESS = "it grants access or sets who may approve"
# On the list for a reason the search does not look for.
BY_HAND = {
    **dict.fromkeys(("Appointment Booking Settings", "Delivery Settings"), SETTING),
    **dict.fromkeys(("Supplier Scorecard Standing", "Supplier Scorecard Variable"), SCORES),
    **dict.fromkeys(("BOM Update Tool", "Bank Clearance", "Bank Reconciliation Tool", "Bulk Salary Structure Assignment",
                     "Bulk Transaction Log", "Chart of Accounts Importer", "Employee Attendance Tool", "Import Supplier Invoice",
                     "Leave Control Panel", "Opening Invoice Creation Tool", "Payment Reconciliation", "Rename Tool",
                     "Shift Assignment Tool", "Upload Attendance"), TOOL),
    **dict.fromkeys(("Delivery Trip", "SMS Center"), MAILS),
    **dict.fromkeys(("Authorization Control", "Authorization Rule", "Portal User", "Project User"), ACCESS),
    "Leave Policy": "its rows say what a daily job allocates",
    "Subscription Settings": "a setting of the daily job that makes invoices",
    "Repost Accounting Ledger Settings": "it sets which documents may be posted again",
}

SKIP = re.compile(r"/(tests?|patches|demo|commands|node_modules)/|/test_[^/]*$|/(parallel_test_runner|boilerplate)\.py$")
# Methods the engine calls by itself when a record is written.
LIFECYCLE = tuple("""autoname before_insert after_insert before_validate validate before_save on_update after_save on_change
before_submit on_submit before_cancel on_cancel before_update_after_submit on_update_after_submit on_trash after_delete
before_rename after_rename db_insert db_update""".split())
# Calls that send: mail, notices, assignments, text messages, push, and requests to an outside service.
SENDS = frozenset("""sendmail sendmail_to_system_managers send_sms _send_sms enqueue_create_notification notify_mentions
make_notification_logs notify_assignment send_notification_to_user send_notification_to_topic make_request
make_get_request make_post_request make_put_request make_patch_request make_delete_request get_request_session
urlopen""".split())
OUTSIDE = frozenset("requests googleapiclient pyyoutube plaid boto3 dropbox smtplib imaplib poplib urllib3 httpx ldap3".split())
CONFIGURES = frozenset("""make_property_setter create_custom_field create_custom_fields add_roles append_roles remove_roles
add_docshare add_user_permission add_permission update_permission_property""".split())
WRITES = frozenset("insert submit save new_doc copy_doc bulk_insert".split())
# Text that the engine evaluates: a save that checks it, and the fields that hold it.
EVALUATES = frozenset(("validate_template", "safe_eval", "safe_exec"))
CODE = frozenset(("PythonExpression", "Python", "Jinja", "JS", "Javascript"))
# Framework records that any document may get. Making one is no configuration, access or send.
EVERYDAY = frozenset(("Comment", "File", "Document Follow", "Version", "DefaultValue", "Activity Log", "Error Log", "Transaction Log"))
# Not followed: what the framework does for every record alike, and functions that wait for a listed record, a click or a failure.
STOP = ("frappe.model.", "frappe.database.", "frappe.utils.background_jobs", "frappe.desk.form.document_follow",
        "frappe.website.website_generator", "frappe.website.utils", "frappe.utils.jinja", "frappe.utils.safe_exec",
        "frappe.automation.doctype.assignment_rule.assignment_rule.",  # does nothing without an Assignment Rule
        "erpnext.stock.doctype.repost_item_valuation.repost_item_valuation.notify_error_to_stock_managers",
        "erpnext.setup.utils.get_exchange_rate",  # sends two currency codes and a date, as Currency Exchange Settings say
        "erpnext.selling.doctype.customer.customer.send_emails")  # the button of a credit limit message
# Shipped files that attach an automation to a record: which key names the record.
SHIPPED = {"Notification": "document_type", "Workflow": "document_type", "Assignment Rule": "document_type",
           "Milestone Tracker": "document_type", "Webhook": "webhook_doctype", "Auto Repeat": "reference_doctype",
           "Server Script": "reference_doctype", "Energy Point Rule": "reference_doctype", "Client Script": "dt"}
TABLE = re.compile(r"`?tab([A-Z][A-Za-z0-9 ]*?)`")


class Source:
    """The three apps as record types, functions and who calls whom."""

    def __init__(self, root: Path):
        self.types: dict[str, dict] = {}
        self.shipped: dict[str, set[str]] = defaultdict(set)
        self.funcs: dict[str, dict] = {}
        self.classes: dict[str, list] = {}
        self.imports: dict[str, dict[str, str]] = {}
        self.hooks: dict[str, dict[str, ast.AST]] = {}
        self.by_name: dict[str, set[str]] = defaultdict(set)
        for app in APPS:
            base = root / app / app
            if not base.is_dir():
                raise ValueError(f"{base} is missing")
            files = [p for p in sorted(base.rglob("*")) if p.suffix in (".json", ".py")
                     and not SKIP.search("/" + p.relative_to(base).as_posix())]
            for p in files:
                parts = p.relative_to(root / app).with_suffix("").parts
                if p.suffix == ".json":
                    self._json(p, app, ".".join(parts))
                else:
                    mod = ".".join(parts[:-1] if parts[-1] == "__init__" else parts)
                    self._module(mod, ast.parse(p.read_text(encoding="utf-8")), parts[-1] == "__init__")
        self.controllers = {k.lower(): k for k in self.classes}

    def lifecycle(self, name: str, classes: tuple = ()) -> list[str]:
        """The methods that run when this record is written, those of the given classes too."""
        own = self.controllers.get(f"{self.types[name]['path']}.{re.sub('[ -]', '', name)}".lower())
        return [m for c in (own, *classes) for hook in LIFECYCLE if (m := self.method(c, hook))]

    def _json(self, path: Path, app: str, dotted: str) -> None:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            return
        for doc in data if isinstance(data, list) else [data]:
            if not isinstance(doc, dict):
                continue
            if doc.get("doctype") == "DocType" and path.stem == path.parent.name:
                self.types[doc["name"]] = {**doc, "app": app, "path": dotted}
            target = doc.get(SHIPPED.get(str(doc.get("doctype")), ""))
            if target:
                self.shipped[target].add(f"the shipped {doc['doctype']} '{path.stem}'")

    def _module(self, mod: str, tree: ast.Module, package: bool) -> None:
        names = self.imports.setdefault(mod, {})
        for n in ast.walk(tree):
            if isinstance(n, ast.ImportFrom):
                src = n.module or ""
                if n.level:
                    base = mod.split(".")
                    src = ".".join([*base[:len(base) - n.level + package], *([n.module] if n.module else [])])
                names.update({a.asname or a.name: f"{src}.{a.name}" for a in n.names})
            elif isinstance(n, ast.Import):
                names.update({a.asname or a.name.split(".")[0]: a.name if a.asname else a.name.split(".")[0] for a in n.names})
        body = [m for n in tree.body for m in (ast.walk(n) if isinstance(n, (ast.If, ast.Try)) else [n])]
        for n in body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self._function(f"{mod}.{n.name}", n, mod, None)
            elif isinstance(n, ast.ClassDef):
                cls = f"{mod}.{n.name}"
                self.classes[cls] = [d for b in n.bases if (d := self._dotted(b, mod))]
                for m in n.body:
                    if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        self._function(f"{cls}.{m.name}", m, mod, cls)
            elif isinstance(n, ast.Assign) and mod in [f"{a}.hooks" for a in APPS] and isinstance(n.targets[0], ast.Name):
                self.hooks.setdefault(mod.split(".")[0], {})[n.targets[0].id] = n.value

    def _function(self, name: str, node: ast.AST, mod: str, cls: str | None) -> None:
        self.funcs[name] = {"node": node, "mod": mod, "cls": cls}
        self.by_name[name.rsplit(".", 1)[1]].add(name)

    def _dotted(self, node: ast.AST, mod: str) -> str | None:
        parts = []
        while isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
        if not isinstance(node, ast.Name):
            return None
        return ".".join([self.imports.get(mod, {}).get(node.id, f"{mod}.{node.id}"), *reversed(parts)])

    def resolve(self, dotted: str | None, depth: int = 0) -> str | None:
        """A dotted name as a known function or class, through re-exports."""
        if not dotted or depth > 5:
            return None
        if dotted in self.funcs or dotted in self.classes:
            return dotted
        mod, _, name = dotted.rpartition(".")
        return self.resolve(self.imports.get(mod, {}).get(name), depth + 1)

    def method(self, cls: str | None, name: str, seen: tuple = ()) -> str | None:
        if cls is None or cls in seen:
            return None
        if f"{cls}.{name}" in self.funcs:
            return f"{cls}.{name}"
        found = (self.method(self.resolve(b), name, (*seen, cls)) for b in self.classes.get(cls, []))
        return next((m for m in found if m), None)

    def facts(self, name: str) -> dict:
        """What one function does itself: what it sends, configures and writes, whom it calls, which records it names."""
        func = self.funcs[name]
        if "facts" in func:
            return func["facts"]
        out = func["facts"] = {"acts": set(), "calls": set(), "names": set(), "makes": set()}
        mod, cls = func["mod"], func["cls"]
        for n in ast.walk(func["node"]):
            if isinstance(n, ast.Constant) and isinstance(n.value, str):
                out["names"].update(t for t in (n.value, *TABLE.findall(n.value)) if t in self.types)
                if n.value.split(".")[0] in APPS and (target := self.resolve(n.value)) in self.funcs:
                    out["calls"].add(target)  # enqueue and friends take a dotted path
                    if target.rsplit(".", 1)[1] in SENDS:
                        out["acts"].add("sends")
            elif isinstance(n, ast.Dict):
                out["makes"].update(v.value for k, v in zip(n.keys, n.values) if isinstance(k, ast.Constant)
                                    and k.value == "doctype" and isinstance(v, ast.Constant) and v.value in self.types)
            elif isinstance(n, ast.Call):
                self._call(n, mod, cls, out)
        if "writes" in out["acts"]:  # a record it makes runs its own methods
            out["calls"].update(m for made in out["makes"] - EVERYDAY for m in self.lifecycle(made))
        return out

    def _call(self, n: ast.Call, mod: str, cls: str | None, out: dict) -> None:
        for arg in [*n.args, *(k.value for k in n.keywords)]:  # a function handed over, such as enqueue(func)
            own = isinstance(arg, ast.Attribute) and isinstance(arg.value, ast.Name) and arg.value.id == "self"
            target = self.method(cls, arg.attr) if own else self.resolve(self._dotted(arg, mod))
            if target in self.funcs:
                out["calls"].add(target)
            if (self._dotted(arg, mod) or "").rsplit(".", 1)[-1] in SENDS:
                out["acts"].add("sends")
        fn = n.func
        attr = fn.attr if isinstance(fn, ast.Attribute) else fn.id if isinstance(fn, ast.Name) else None
        if attr is None:
            return
        dotted = self._dotted(fn, mod) or ""
        if attr in SENDS or dotted.split(".")[0] in OUTSIDE or dotted.startswith("frappe.desk.form.assign_to.") and "add" in attr:
            out["acts"].add("sends")
        if attr in CONFIGURES or dotted == "frappe.share.add":
            out["acts"].add("configures")
        if attr in EVALUATES:
            out["acts"].add("evaluates")
        if attr in WRITES:
            out["acts"].add("writes")
        if attr == "new_doc" and n.args and isinstance(n.args[0], ast.Constant) and n.args[0].value in self.types:
            out["makes"].add(n.args[0].value)
        target = self.resolve(dotted)
        if target in self.classes:
            target = self.method(target, "__init__")
        if target:
            out["calls"].add(target)
        elif isinstance(fn, ast.Attribute):
            on = fn.value
            if isinstance(on, ast.Name) and on.id == "self":
                target = self.method(cls, attr)
            elif isinstance(on, ast.Call) and isinstance(on.func, ast.Name) and on.func.id == "super":
                target = next((m for b in self.classes.get(cls or "", []) if (m := self.method(self.resolve(b), attr))), None)
            if target:
                out["calls"].add(target)
            elif attr not in LIFECYCLE and len(self.by_name[attr]) <= 2:  # a rare name: follow it on any receiver
                out["calls"].update(m for m in self.by_name[attr] if self.funcs[m]["cls"])

    def reach(self, roots: list[str]) -> set[str]:
        """Every function that runs from these, without what STOP names."""
        seen = {r for r in roots if r in self.funcs and not r.startswith(STOP)}
        todo = list(seen)
        while todo:
            new = {c for c in self.facts(todo.pop())["calls"] if c not in seen and c in self.funcs and not c.startswith(STOP)}
            seen |= new
            todo += new
        return seen

    def hook_paths(self, app: str, key: str) -> list[tuple[list[str], list[str]]]:
        """(record names, dotted paths) for each entry of a hook that is a dict; no record names where it has none."""
        node = self.hooks.get(app, {}).get(key)
        out = []
        for k, v in zip(node.keys, node.values) if isinstance(node, ast.Dict) else []:
            names = [c.value for c in ast.walk(k) if isinstance(c, ast.Constant)] if k else []
            out.append((names, [c.value for c in ast.walk(v) if isinstance(c, ast.Constant) and isinstance(c.value, str) and "." in c.value]))
        return out


def found(src: Source, refused: set[str]) -> dict[str, set[str]]:
    """Record -> why the search takes it for one that belongs on the list."""
    out: dict[str, set[str]] = defaultdict(set)
    tools = {n for n, t in src.types.items() if t["app"] == "frappe"} & refused - EVERYDAY
    for name, kind in src.types.items():
        if kind["app"] == "frappe" and name not in PLAIN:
            out[name].add("a record of the framework")
    events, classes = defaultdict(list), defaultdict(list)
    for app in APPS:
        for names, paths in src.hook_paths(app, "doc_events"):
            for name in names:
                events[name] += [p for p in map(src.resolve, paths) if p]
        for names, paths in src.hook_paths(app, "override_doctype_class"):
            for name in names:
                classes[name] += [c for c in map(src.resolve, paths) if c]
    held = {n for n, t in src.types.items() for f in t.get("fields", []) if f.get("fieldtype") == "Code" and f.get("options") in CODE}
    for name, kind in src.types.items():
        if name in held or any(f.get("options") in held for f in kind.get("fields", []) if f.get("fieldtype") == "Table"):
            out[name].add("it holds an expression that the engine evaluates")
        for f in src.reach([*src.lifecycle(name, tuple(classes[name])), *events[name]]):
            facts = src.facts(f)
            if "evaluates" in facts["acts"] and src.funcs[f]["mod"] == kind["path"]:
                out[name].add("its save checks text that the engine evaluates")
            out[name] |= {f"its save {act}" for act in facts["acts"] & {"sends", "configures"}} | {f"its save makes {m}" for m in facts["makes"] & tools}
    for app in APPS:
        for path in sorted({p for _, paths in src.hook_paths(app, "scheduler_events") for p in paths}):
            job = src.resolve(path)
            if job is None:
                raise ValueError(f"the scheduled job {path} is not in the source")
            ran = src.reach([job])
            if any(src.facts(f)["acts"] for f in ran):
                for f in ran:
                    if src.funcs[f]["mod"] == src.funcs[job]["mod"]:
                        for name in src.facts(f)["names"]:
                            out[name].add(f"the scheduled job {path.rsplit('.', 1)[1]} reads it")
    for name, why in src.shipped.items():
        out[name] |= why
    return {n: why for n, why in out.items() if why and n in src.types}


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


def problems(src: Source, data: dict, left_out=None, by_hand=None) -> list[str]:
    """Every difference between the list and the source."""
    left_out, by_hand = LEFT_OUT if left_out is None else left_out, BY_HAND if by_hand is None else by_hand
    ledger, listed = {*data["ledgerRecords"], *data["ledgerRepostRecords"]}, set(data["engineConfigRecords"])
    refused, switches, out = ledger | listed, data["switchFields"], []
    hits = found(src, refused)
    rows = rows_of(src, refused - {n for n in listed if n not in hits and n not in by_hand})
    for name in sorted(hits.keys() - refused - left_out.keys()):
        out.append(f"{name} is missing from the list: {'; '.join(sorted(hits[name])[:3])}")
    out += [f"{n} is missing from the list: only listed records hold this row type" for n in sorted(rows - refused - left_out.keys())]
    out += [f"{n} is on the list and the search has no reason for it" for n in sorted(listed - hits.keys() - rows - by_hand.keys())]
    out += [f"{n} is on the list and not in the source" for n in sorted(refused - src.types.keys())]
    out += [f"{n} is in LEFT_OUT and also on the list, or the search does not find it" for n in sorted(left_out)
            if n in refused or n not in hits.keys() | rows]
    out += [f"{n} is in BY_HAND and not on the list, or the search finds it" for n in sorted(by_hand) if n not in listed or n in hits.keys() | rows]
    out += [f"{n} is left out for its switch fields and has none" for n, why in sorted(left_out.items()) if why == SWITCH and n not in switches]
    for name, fields in switches.items():
        has = {f.get("fieldname") for f in src.types.get(name, {}).get("fields", [])}
        out += [f"{name}.{f} is in switchFields and not in the source" for f in fields if f not in has]
    return out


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
    data = json.loads(LIST.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        if args.source is None:
            download(Path(tmp))
        src = Source(args.source or Path(tmp))
    bad = problems(src, data)
    if data.get("searchedAt") != pinned():
        bad.append(f"searchedAt in {LIST.name} differs from the pinned commits; set it after the list fits the source")
    print("\n".join(bad) or f"Engine list OK ({len(src.types)} record types, {len(data['engineConfigRecords'])} on the list)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
