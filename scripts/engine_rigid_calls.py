"""What one call in the engine source does, for scripts/engine_rigid_walk.py (BPL-047): which record or function it goes to, what it
writes, sends or configures. A call it cannot resolve is kept as open."""
from __future__ import annotations

import ast
import sys

from engine_rigid_source import A, ANY, APPS, BASE, D, DATA, NONE, PLAIN_NAMES, ROWS, listed, member, paths_of, text, union

# Calls that send: mail, notices, assignments, text messages, push, and requests to an outside service.
SENDS = frozenset("""sendmail sendmail_to_system_managers send_sms _send_sms enqueue_create_notification notify_mentions
make_notification_logs notify_assignment send_notification_to_user send_notification_to_topic make_request
make_get_request make_post_request make_put_request make_patch_request make_delete_request get_request_session
urlopen""".split())
OUTSIDE = frozenset("requests googleapiclient pyyoutube plaid boto3 dropbox smtplib imaplib poplib urllib3 httpx ldap3".split())
CONFIGURES = frozenset("""make_property_setter create_custom_field create_custom_fields add_roles append_roles remove_roles
add_docshare add_user_permission add_permission update_permission_property set_default set_global_default
set_user_default set_global""".split())
EVALUATES = frozenset(("validate_template", "safe_eval", "safe_exec"))
# Libraries that compute and send nothing. Any other outside library stays open, and so does NETWORK in the standard library.
LIBRARIES = frozenset("""PIL babel barcodenumber bleach bs4 croniter cryptography cssutils dateutil holidays jinja2 markdown2
markupsafe num2words openpyxl orjson packaging pandas phonenumbers pypdf pypika pytz rapidfuzz semantic_version sqlparse
sql_metadata traceback_with_variables unidecode werkzeug zxcvbn""".split())
NETWORK = tuple("ftplib. http.client. http.server. os.system socket. socketserver. ssl. subprocess. telnetlib. urllib.request. webbrowser. xmlrpc.".split())
LOADS = frozenset("""frappe.get_doc frappe.new_doc frappe.get_cached_doc frappe.get_lazy_doc frappe.get_last_doc frappe.get_single
frappe.model.document.get_doc frappe.model.document.new_doc frappe.model.document.get_lazy_doc frappe.client.get""".split())
COPIES = frozenset(("frappe.copy_doc", "copy.deepcopy", "copy.copy"))
READS = frozenset("""frappe.get_all frappe.get_list frappe.get_value frappe.get_cached_value frappe.get_single_value frappe.get_meta
frappe.parse_json frappe.as_json frappe.get_system_settings frappe._ frappe.bold frappe.scrub frappe.unscrub frappe.get_roles
frappe.get_precision frappe.generate_hash frappe.throw frappe.msgprint frappe.has_permission frappe.format frappe.format_value
frappe.whitelist frappe.get_app_path""".split())
# Methods of the framework's record class that write the record, so that its own methods run.
WRITES = frozenset("""save insert submit cancel _save _submit _cancel delete discard queue_action db_insert db_update rename
run_post_save_methods run_before_save_methods""".split())
TEXT = frozenset("""as_dict as_json format join split strip lower upper startswith endswith precision is_new has_value_changed
get_formatted index count""".split())  # what these give back holds no code, whoever they belong to


class Call:
    """One call in a function."""

    def __init__(self, body, node: ast.Call):
        self.b, self.n, self.w, self.src = body, node, body.w, body.src
        self.name = node.func.attr if isinstance(node.func, ast.Attribute) else node.func.id if isinstance(node.func, ast.Name) else ""
        self.args = [body.value(x) for x in node.args if not isinstance(x, ast.Starred)]
        self.kwargs = {k.arg: body.value(k.value) for k in node.keywords if k.arg}
        self.spread = len(self.args) < len(node.args) or len(self.kwargs) < len(node.keywords)
        self.first = self.args[0] if self.args else self.kwargs.get("doctype", A if self.spread else D)

    def open(self) -> frozenset:
        self.b.note("open", (self.b.key[0], text(self.n.func)))
        return A

    def result(self) -> frozenset:
        fn, b = self.n.func, self.b
        for v in {v for x in (*self.args, *self.kwargs.values()) for v in x}:  # a function handed over is taken as called
            if v[0] == "fn":
                b.call(v[1], frozenset([v[2]]) if v[2] else None, None)
                if v[1].rsplit(".", 1)[1] in SENDS:
                    b.note("acts", "sends")
            elif v[0] == "own" and v[1] in WRITES:
                self.written(frozenset([v[2]]))
        if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Call) and text(fn.value.func) == "super":
            up = next((m for c in self.src.classes.get(b.cls or "", []) if (m := self.src.method(self.src.resolve(c), self.name))), None)
            return b.call(up, b.key[1], self.args, self.kwargs) if up else A
        for names, act in ((SENDS, "sends"), (CONFIGURES, "configures"), (EVALUATES, "evaluates")):
            if self.name in names:
                b.note("acts", act)
        if self.name == "delete" and isinstance(fn, ast.Attribute):  # frappe.qb.from_(table).delete()
            self.sets(frozenset(v for v in b.value(fn.value) if v[0] == "table"))
        on = b.value(fn)
        return union(*(getattr(self, f"_{v[0]}", self.of_unknown)(v) for v in on))

    def written(self, records: frozenset) -> None:
        for v in records:
            if v[0] in ("doc", "dict") and v[1]:
                self.b.note("writes", v[1])
            elif v[0] not in ("data", "str", "list", "tuple", "inst"):
                self.open()

    def sets(self, types: frozenset) -> None:
        """A field of a record is written without its own methods."""
        for v in types:
            if v[0] in ("str", "table") and v[1] in self.src.types:
                self.b.note("sets", v[1])
            else:
                self.open()

    def _fn(self, v: tuple) -> frozenset:
        path, b, first = v[1], self.b, self.first
        on = frozenset([v[2]]) if v[2] else None
        if path in LOADS:
            return frozenset(("doc", x[1] if x[0] in ("dict", "doc") or x[0] == "str" and x[1] in self.src.types else None) for x in first)
        if path in COPIES:
            return first
        if path in ("frappe.delete_doc", "frappe.delete_doc_if_exists", "frappe.model.delete_doc.delete_doc", "frappe.rename_doc",
                    "frappe.model.rename_doc.rename_doc"):
            self.written(frozenset(("doc", x[1]) if x[0] == "str" and x[1] in self.src.types else ANY for x in first))
            return D
        if path in ("frappe.set_value", "frappe.client.set_value"):
            self.written(frozenset(("doc", x[1]) if x[0] == "str" and x[1] in self.src.types else ANY for x in first))
            return D
        if path in ("frappe.enqueue", "frappe.utils.background_jobs.enqueue"):
            for x in self.args[0] if self.args else self.kwargs.get("method", A):
                job = x[1] if x[0] == "fn" else self.src.resolve(x[1]) if x[0] == "str" else None
                if job in self.src.funcs:
                    b.call(job, frozenset([x[2]]) if x[0] == "fn" and x[2] else None, None if self.spread else [], self.kwargs)
                elif x[0] != "own":
                    self.open()
            return D
        if path in ("frappe.enqueue_doc", "frappe.utils.background_jobs.enqueue_doc"):
            method = self.args[2] if len(self.args) > 2 else self.kwargs.get("method", A)
            for x in first:
                for m in method:
                    if x[0] == m[0] == "str" and x[1] in self.src.types:
                        self.runs(("doc", x[1]), m[1])
                    else:
                        self.open()
            return D
        if path in ("frappe.get_attr", "frappe.call"):
            got = [x if x[0] == "fn" else ("fn", p, None) if x[0] == "str" and (p := self.src.resolve(x[1])) in self.src.funcs else ANY
                   for x in first if x != DATA or len(first) == 1]
            if path == "frappe.get_attr":
                return frozenset(got)
            for x in got:
                b.call(x[1], None, None) if x[0] == "fn" else self.open()
            return A
        if path == "frappe.get_hooks" and first and all(x[0] == "str" for x in first):
            values = [p for app in APPS for x in first for p in paths_of(self.src.hooks[app].get(x[1]) or ())]
            return frozenset([("hook", frozenset(("str", p) for p in values if self.src.resolve(p)) or D)]) if values else NONE
        if path in READS:
            return first if path == "frappe.parse_json" and any(x[0] == "dict" for x in first) else D
        return b.call(path, on, None if self.spread else self.args, self.kwargs)

    def runs(self, doc: tuple, method: str) -> None:
        if m := self.w.method_of(doc[1], method):
            self.b.call(m, frozenset([doc]), None)
        for name in (doc[1], "*"):
            for path in self.w.events[name].get(method, ()):
                self.b.call(path, None, [frozenset([doc]), D])

    def _own(self, v: tuple) -> frozenset:
        """A method of the framework's record class."""
        method, doc = v[1], v[2]
        fields = self.src.fields[doc[1]]
        if method in WRITES:
            self.written(frozenset([doc]))
            return frozenset([doc])
        if method == "run_method":
            for x in self.first:
                self.runs(doc, x[1]) if x[0] == "str" else self.open()
            return A
        if method == "db_set":
            self.b.note("sets", doc[1])
            self.runs(doc, "on_change")
            return D
        rows = [listed(frozenset([("doc", f["options"])])) for f in fields.values() if f.get("fieldtype") in ROWS and f.get("options") in self.src.types]
        if method in ("append", "get", "getone"):
            out = NONE
            for x in self.first:
                got = union(D, *rows) if x == DATA else D if x[0] == "dict" else self.b.attribute(doc, x[1]) if x[0] == "str" else A
                out = union(out, member(got) if method != "get" else got)
            return out
        if method in ("get_doc_before_save", "load_from_db", "reload", "update", "update_if_missing"):
            return frozenset([doc])
        return union(D, *rows) if method == "get_all_children" else D

    def _class(self, v: tuple) -> frozenset:
        if v[1].endswith("._dict"):
            return self.b.as_dict(self.kwargs["doctype"]) if "doctype" in self.kwargs else self.first if any(x[0] == "dict" for x in self.first) else D
        self.b.note("makes", v[1])
        docs = self.w.types_of.get(v[1])
        made = frozenset(("doc", n) for n in docs) if docs else frozenset([("inst", v[1])])
        for m in ("__init__", "__enter__", "__exit__"):
            if (path := self.src.method(v[1], m)) and not path.startswith(BASE):
                self.b.call(path, made, self.args if m == "__init__" and not self.spread else None, self.kwargs)
        return made

    def _inst(self, v: tuple) -> frozenset:
        path = self.src.method(v[1], "__call__")
        return self.b.call(path, frozenset([v]), self.args, self.kwargs) if path else self.of_unknown(v)

    def _mod(self, v: tuple) -> frozenset:
        path, root = v[1], v[1].split(".")[0]
        method = path.rsplit(".", 1)[-1]
        if root in OUTSIDE or path.startswith("frappe.desk.form.assign_to.") and "add" in method:
            self.b.note("acts", "sends")
            return A
        if path in COPIES:
            return self.first
        if path.startswith("frappe.db.") and method in ("set_value", "set_single_value", "bulk_insert", "bulk_update", "delete", "truncate"):
            self.sets(self.first)
        if path.startswith("frappe.qb."):
            if method == "DocType":
                return frozenset(("table", x[1] if x[0] == "str" else None) for x in self.first)
            if method in ("update", "into"):
                self.sets(self.first)
            if method == "from_":
                return frozenset(x for x in self.first if x[0] == "table") or D
        if path.startswith(PLAIN_NAMES) or path in READS or root in LIBRARIES or root in sys.stdlib_module_names and not path.startswith(NETWORK):
            return D
        return self.open()

    def _builtin(self, v: tuple) -> frozenset:
        name, args = v[1], self.args
        if name == "dict":
            return self.b.as_dict(self.kwargs["doctype"]) if "doctype" in self.kwargs else self.first
        if name in ("list", "tuple", "set", "sorted", "reversed", "frozenset"):
            return self.first
        if name in ("next", "min", "max"):
            return member(self.first)
        if name == "enumerate":
            return listed(frozenset([("tuple", (D, member(self.first)))]))
        if name == "zip":
            return listed(frozenset([("tuple", tuple(map(member, args)))]))
        if name == "filter" and len(args) > 1:
            return args[1]
        if name == "getattr" and len(args) > 1:
            if all(x[0] == "str" for x in args[1]):
                return union(*(self.b.attribute(o, x[1]) for o in self.first for x in args[1]), *args[2:3])
            return D if all(x[0] in ("data", "str") for x in self.first) else A
        if name == "super":
            return self.b.key[1] or A
        if name in ("eval", "exec", "__import__", "compile"):
            return self.open()
        return A if name in ("map", "vars", "getattr", "filter", "iter") else D

    def _hook(self, v: tuple) -> frozenset:
        return frozenset([v]) | v[1]

    def _data(self, v: tuple) -> frozenset:
        return D

    _str = _list = _tuple = _dict = _table = _data

    def _inner(self, v: tuple) -> frozenset:
        return A

    def of_unknown(self, v: tuple) -> frozenset:
        """A call on something the search cannot name. A method can be any of that name, so each one is kept as possible."""
        if not isinstance(self.n.func, ast.Attribute):
            return self.open()
        if self.name in WRITES and not (self.name == "insert" and len(self.args) == 2) or self.name in ("run_method", "db_set"):
            return self.open()
        self.b.possible(text(self.n.func), self.src.by_name.get(self.name, ()))
        return D if self.name in TEXT else A
