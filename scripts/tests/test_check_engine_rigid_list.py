"""scripts/check_engine_rigid_list.py (BPL-047): the search finds each kind of record in a small made-up source, and the
list, the reasons and the pins agree. With ENGINE_SOURCE_DIR (the pinned frappe, erpnext and hrms) the real source is
compared too; the script itself downloads it."""
import json
import os
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))
import check_engine_rigid_list as C  # noqa: E402

DATA = json.loads(C.LIST.read_text(encoding="utf-8"))


def _record(root, app, name, code="", fields=(), **extra):
    scrubbed = name.lower().replace(" ", "_")
    at = root / app / app / "mod" / "doctype" / scrubbed
    at.mkdir(parents=True)
    kind = {"doctype": "DocType", "name": name, "fields": list(fields), **extra}
    (at / f"{scrubbed}.json").write_text(json.dumps(kind), encoding="utf-8")
    body = f"import frappe\nfrom frappe.model.document import Document\nclass {name.replace(' ', '')}(Document):\n    pass\n"
    (at / f"{scrubbed}.py").write_text(body + code, encoding="utf-8")


def _method(name, *lines):
    return f"    def {name}(self):\n" + "".join(f"        {line}\n" for line in lines)


def _table(row):
    return {"fieldname": "rows", "fieldtype": "Table", "options": row}


@pytest.fixture
def source(tmp_path):
    for app in C.APPS:
        (tmp_path / app / app).mkdir(parents=True)
    (tmp_path / "frappe/frappe/__init__.py").write_text("".join(f"def {n}(*args, **kw):\n    pass\n" for n in (
        "sendmail", "enqueue", "get_doc", "new_doc", "copy_doc", "get_all", "get_attr", "make_property_setter", "_dict")))
    (tmp_path / "frappe/frappe/model").mkdir()
    (tmp_path / "frappe/frappe/model/document.py").write_text("class Document:\n" + "".join(
        f"    def {n}(self, *args):\n        pass\n" for n in ("save", "insert", "submit", "cancel", "get", "append", "db_set", "run_method")))
    (tmp_path / "erpnext/erpnext/helper.py").write_text(
        "import frappe\nfrom frappe import enqueue\ndef tell(doc):\n    enqueue(method=frappe.sendmail)\n"
        "def hooked(doc, method=None):\n    tell(doc)\n"
        "def job():\n    for d in frappe.get_all('Rota'):\n        frappe.new_doc('Made').insert()\n"
        "def quiet():\n    frappe.get_all('Plain')\n")
    (tmp_path / "erpnext/erpnext/hooks.py").write_text(
        "doc_events = {('Hooked', 'Other Hooked'): {'on_submit': ['erpnext.helper.hooked']}}\n"
        "scheduler_events = {'daily': ['erpnext.helper.job', 'erpnext.helper.quiet']}\n")
    _record(tmp_path, "frappe", "User")
    _record(tmp_path, "frappe", "ToDo")
    _record(tmp_path, "erpnext", "Plain", _method("validate", "self.total = 1"), [_table("Shared Row")])
    _record(tmp_path, "erpnext", "Post", "    @property\n" + _method("is_sent", "return frappe.sendmail()"))
    _record(tmp_path, "erpnext", "Button", _method("send_now", "frappe.sendmail()"))
    _record(tmp_path, "erpnext", "Mailer", _method("on_submit", "self.go()") + _method("go", "frappe.sendmail()"),
            [_table("Mail Row"), _table("Shared Row")])
    _record(tmp_path, "erpnext", "Far Mailer", _method("validate", "from erpnext.helper import tell", "tell(self)"))
    _record(tmp_path, "erpnext", "Maker", _method("after_insert", "frappe.get_doc({'doctype': 'Mailer'}).submit()"))
    _record(tmp_path, "erpnext", "Granter", _method("on_update", "frappe.get_doc({'doctype': 'User'}).insert()"))
    _record(tmp_path, "erpnext", "Setter", _method("on_update", "frappe.make_property_setter({})"))
    _record(tmp_path, "erpnext", "Caller", _method("validate", "import requests", "requests.get('https://example.com')"))
    _record(tmp_path, "erpnext", "Formula", fields=[{"fieldname": "f", "fieldtype": "Code", "options": "PythonExpression"}])
    _record(tmp_path, "erpnext", "Template", _method("validate", "validate_template(self.text)"),
            fields=[{"fieldname": "text", "fieldtype": "Small Text"}])
    for name in ("Hooked", "Other Hooked", "Rota", "Made", "Mail Row", "Shared Row"):
        _record(tmp_path, "erpnext", name)
    _record(tmp_path, "hrms", "Noticed")
    notice = tmp_path / "hrms/hrms/mod/notification/a_notice"
    notice.mkdir(parents=True)
    (notice / "a_notice.json").write_text(json.dumps({"doctype": "Notification", "document_type": "Noticed"}))
    return C.Source(tmp_path, C.SHIPPED)


EXPECTED = {"User", "Mailer", "Far Mailer", "Maker", "Granter", "Setter", "Caller", "Formula", "Template", "Hooked",
            "Other Hooked", "Rota", "Made", "Noticed"}


def _list(names, **switches):
    return {"ledgerRecords": [], "ledgerRepostRecords": [], "engineConfigRecords": sorted(names), "switchFields": switches}


NONE = C.Exceptions({}, {}, {})


def _found(source, exceptions=NONE, left_out=(), by_hand=()):
    saved, other, *_ = C.deep(C.found, source, set(), dict.fromkeys(left_out, "why"), dict.fromkeys(by_hand, "why"), exceptions)
    return saved, other


def _problems(source, names, left_out=None, by_hand=None, exceptions=NONE, **switches):
    return C.problems(source, _list(names, **switches), left_out or {}, by_hand or {}, exceptions)


def test_the_search_finds_each_kind_of_record(source):
    saved, other = _found(source)
    assert saved.keys() | other.keys() == EXPECTED
    assert C.rows_of(source, EXPECTED) == {"Mail Row"}  # Shared Row also stands on a record that is not listed
    assert _problems(source, EXPECTED | {"Mail Row"}) == []


@pytest.mark.parametrize("name", sorted(EXPECTED | {"Mail Row"}))
def test_a_name_that_leaves_the_list_is_reported(source, name):
    bad = _problems(source, (EXPECTED | {"Mail Row"}) - {name})
    assert any(line.startswith(f"{name} is missing from the list") for line in bad)


def test_what_does_not_fit_the_source_is_reported(source):
    full = EXPECTED | {"Mail Row"}

    def bad(names=full, left_out=None, by_hand=None, **switches):
        return _problems(source, names, left_out, by_hand, **switches)
    assert "no reason" in bad(full | {"Button"})[0] and bad(full | {"Button"}, by_hand={"Button": "why"}) == []
    assert any("not in the source" in line for line in bad(full | {"Gone"}, by_hand={"Gone": "why"}))
    assert bad(full - {"Rota"}, {"Rota": "why"}) == []
    assert "LEFT_OUT" in bad(left_out={"Plain": "why"})[0] and "LEFT_OUT" in bad(left_out={"Rota": "why"})[0]
    assert "BY_HAND" in bad(by_hand={"Rota": "why"})[0] and any("BY_HAND" in line for line in bad(by_hand={"Plain": "why"}))
    assert "switch fields" in bad(full - {"Rota"}, {"Rota": C.SWITCH})[0]
    assert bad(Plain=["rows"]) == [] and "switchFields" in bad(Plain=["gone"])[0]


WRITES = {"Writes Rota": "Rota", "Writes Noticed": "Noticed", "Writes Formula": "Formula", "Writes Mail Row": "Mail Row", "Writes Button": "Button"}


@pytest.mark.parametrize("line", ["frappe.get_doc('{}', self.ref).save()", "frappe.db.set_value('{}', self.ref, 'note', 'a')",
                                  "frappe.get_doc('{}', self.ref).db_set('note', 'a')", "frappe.db.sql('update `tab{}` set note = 1')"])
def test_a_write_counts_whichever_rule_found_the_other_record(source, tmp_path, line):
    """Found by a job, a shipped file, an expression, a row rule, and by hand: each one, and the record that writes the writer."""
    codes = {name: _method("on_update", line.format(other)) for name, other in WRITES.items()}
    codes["Second"] = _method("on_update", line.format("Writes Rota"))
    codes["Third"] = _method("on_update", line.format("Second"))
    more, full = _more(source, tmp_path, **codes), EXPECTED | {"Mail Row"}
    saved = _found(more, by_hand=["Button"])[0]
    assert codes.keys() <= saved.keys()
    bad = _problems(more, full | {"Button"}, by_hand={"Button": "why"})  # one run names the whole chain
    assert {b.split(" is missing")[0] for b in bad} == codes.keys()
    assert _problems(more, full | {"Button"} | codes.keys(), by_hand={"Button": "why"}) == []


CODE = {"fieldname": "rule", "fieldtype": "Code"}
TEXT = {"fieldname": "rule", "fieldtype": "Small Text"}


def _hit(src, **tables):
    return _found(src, exceptions=C.Exceptions({}, {}, {}, **tables))[0]


@pytest.mark.parametrize("options", [None, "HTML", "PythonExpression", "a new kind"])
def test_a_field_made_for_code_counts_whatever_its_option(source, tmp_path, options):
    _record(tmp_path, "erpnext", "Held Row", fields=[{**CODE, "options": options}])
    _record(tmp_path, "erpnext", "Holder", fields=[_table("Held Row")])
    _record(tmp_path, "erpnext", "Mailing", fields=[{**CODE, "options": "Email"}])
    src = C.Source(tmp_path, C.SHIPPED)
    assert {"Held Row", "Holder"} <= _hit(src).keys() and "Mailing" not in _hit(src)
    data = {"plain numbers as the engine writes them": "Held Row.rule"}
    assert not {"Held Row", "Holder"} & _hit(src, data=data).keys()
    bad = _problems(src, EXPECTED | {"Mail Row"}, exceptions=C.Exceptions({}, {}, {}, data={**data, "gone": "Holder.rule"}))
    assert bad == ["exception Holder.rule: no such field needs a reason"]


@pytest.mark.parametrize("lines", [
    ["def work(name):", "    doc = frappe.get_doc('Plain Text', name)", "    return frappe.safe_eval(doc.rule)"],
    ["def work(name):", "    for d in frappe.get_all('Plain Text', fields=['*']):", "        frappe.render_template(d.get('rule'), {})"],
    ["def work(row):", "    rule, other = row.rule, 1", "    return check(rule)", "def check(text):", "    return eval(text.strip())"],
    ["def work(row):", "    for text in (row.rule, row.other):", "        frappe.render_template(text, {})"],
])
def test_a_text_field_that_any_function_evaluates_counts(source, tmp_path, lines):
    """The function is in another file than the record, and no save or job calls it."""
    _record(tmp_path, "erpnext", "Plain Text", fields=[TEXT])
    (tmp_path / "erpnext/erpnext/far.py").write_text("import frappe\n" + "\n".join(lines) + "\n")
    src = C.Source(tmp_path, C.SHIPPED)
    assert "Plain Text" in _hit(src)
    (tmp_path / "erpnext/erpnext/far.py").write_text("import frappe\ndef work(name):\n    return frappe.render_template('a/file.html', {})\n")
    assert "Plain Text" not in _hit(C.Source(tmp_path, C.SHIPPED))


def test_a_save_that_checks_evaluated_text_is_a_reason_of_its_own(source):
    assert "its save checks text that the engine evaluates" in _found(source)[0]["Template"]


def test_a_text_that_cannot_be_followed_needs_a_reason(source, tmp_path):
    (tmp_path / "erpnext/erpnext/far.py").write_text("import frappe\ndef work():\n    frappe.safe_eval(frappe.cache().anything())\n")
    src, names = C.Source(tmp_path, C.SHIPPED), EXPECTED | {"Mail Row"}

    def bad(src, **digests):
        why = {"why": " ".join(f"{p.replace('_', '.')}={d}" for p, d in digests.items())}
        return _problems(src, names, exceptions=C.Exceptions({}, {}, {}, untraced=why))
    digest = src.digest("erpnext.far.work")
    assert "TEXT_NOT_TRACED" in bad(src)[0] and bad(src, erpnext_far_work=digest) == []
    assert "the function changed" in bad(src, erpnext_far_work="0000000000")[0]
    assert "its text is followed now" in bad(src, erpnext_far_work=digest, erpnext_helper_quiet=src.digest("erpnext.helper.quiet"))[0]


@pytest.mark.parametrize("text, followed", [
    ("doc.rule", True), ("doc.rule_", False), ("doc.total", False), ("frappe.db.get_single_value('Plain Text', 'rule')", True),
    ("frappe.db.get_single_value('Plain Text', 'total')", False), ("frappe.db.get_value('Plain Text', name, 'rule')", True),
    ("frappe.db.get_value('Plain Text', name, name)", False), ("frappe.db.get_single_value('Unheard Of', 'rule')", False),
])
def test_only_a_text_field_counts_as_followed(source, tmp_path, text, followed):
    _record(tmp_path, "erpnext", "Plain Text", fields=[TEXT, {"fieldname": "total", "fieldtype": "Float"}])
    (tmp_path / "erpnext/erpnext/far.py").write_text(
        f"import frappe\ndef work(name):\n    doc = frappe.get_doc('Plain Text', name)\n    return frappe.safe_eval({text})\n")
    src = C.Source(tmp_path, C.SHIPPED)
    texts = C.Evaluated(src, C.Walk(src))
    assert ("erpnext.far.work" not in texts.lost) == followed
    assert (("Plain Text", "rule") in C.evaluated(src, texts)) == followed


def test_an_exception_that_only_a_listed_record_uses_is_reported(source, tmp_path):
    more = _more(source, tmp_path, Mailer2=_method("validate", "frappe.sendmail()", "self.unheard_of.go()"))
    path = "erpnext.mod.doctype.mailer2.mailer2.Mailer2.validate"
    opened = C.Exceptions({}, {}, {"why": f"{path} | self.unheard_of.go | {more.digest(path)}"})
    assert any("no record needs it" in b for b in _problems(more, EXPECTED | {"Mail Row", "Mailer2"}, exceptions=opened))


def test_a_record_that_is_left_out_or_a_ledger_record_is_no_reason(source, tmp_path):
    more = _more(source, tmp_path, Case=_method("on_update", "frappe.get_doc('Rota', self.ref).save()"))
    assert "Case" in _found(more)[0] and "Case" not in _found(more, left_out=["Rota"])[0]
    assert "Case" not in C.deep(C.found, more, {"Rota"}, {}, {}, NONE)[0]


def _adds_nothing(src, ledger, left_out, by_hand, exceptions):
    """Every rule once more over the full result: no name is new."""
    saved, other, rows, *_ = C.found(src, ledger, left_out, by_hand, exceptions)
    full = ({*saved, *rows, *by_hand} | (other.keys() - left_out.keys())) - ledger
    walk = C.Walk(src, tuple(exceptions.cuts))
    held = {n for n, f in C.evaluated(src, C.Evaluated(src, walk)) if f"{n}.{f}" not in exceptions.data}
    again, more, _ = C.one_pass(src, walk, held, ledger, frozenset(full) - C.EVERYDAY, exceptions)
    return ({*again, *more, *C.rows_of(src, full | ledger)} - full - ledger) - left_out.keys()


def test_a_further_pass_adds_no_name(source, tmp_path):
    codes = {name: _method("on_update", f"frappe.get_doc('{other}', self.ref).save()") for name, other in WRITES.items()}
    more = _more(source, tmp_path, **codes, Second=_method("validate", "frappe.db.set_value('Writes Rota', self.ref, 'a', 1)"))
    assert C.deep(_adds_nothing, more, set(), {}, {"Button": "why"}, NONE) == set()


def test_a_job_or_an_app_that_is_not_there_stops_the_search(source, tmp_path):
    source.funcs.pop("erpnext.helper.job")
    with pytest.raises(ValueError):
        _found(source)
    with pytest.raises(ValueError):
        C.Source(tmp_path / "erpnext", C.SHIPPED)


def _more(source, tmp_path, hooks="", **codes):
    """The same source with more records, named by their keys, and more hooks."""
    for name, code in codes.items():
        _record(tmp_path, "erpnext", name, code)
    with (tmp_path / "erpnext/erpnext/hooks.py").open("a") as f:
        f.write(hooks)
    return C.Source(tmp_path, C.SHIPPED)


@pytest.mark.parametrize("lines", [
    ("frappe.get_doc('Mailer', self.ref).save()",),
    ("doc = frappe.get_doc('Mailer', self.ref)", "doc.note = 1", "doc.submit()"),
    ("frappe.copy_doc(frappe.get_doc('Mailer', self.ref)).insert()",),
    ("values = frappe._dict(doctype='Mailer')", "made = [frappe.get_doc(values)]", "for doc in made:", "    doc.insert()"),
    ("self.other = frappe.get_doc('Mailer', self.ref)", "self.finish()"),
    ("frappe.get_doc('Mailer', self.ref).go()",),
])
def test_a_record_that_is_loaded_copied_or_passed_on_is_followed(source, tmp_path, lines):
    code = _method("on_submit", *lines) + _method("finish", "self.other.cancel()")
    assert "Case" in _found(_more(source, tmp_path, Case=code))[0]


@pytest.mark.parametrize("line", [
    "frappe.get_doc(self.kind, self.ref).save()", "getattr(self, self.kind)()", "frappe.get_attr(self.kind)()", "frappe.enqueue(self.kind)",
    "import some_library; some_library.push(self)", "self.unheard_of.go()", "frappe.db.set_value(self.kind, self.ref, 'a', 1)",
    "frappe.db.sql(f'update `tab{self.kind}` set a = 1')",
    "frappe.db.delete(self.kind)", "frappe.qb.from_(frappe.qb.DocType(self.kind)).delete()", "self.unheard_of.is_sent", "self.run_method(self.kind)",
])
def test_a_call_that_cannot_be_followed_puts_the_record_on_the_list(source, tmp_path, line):
    more = _more(source, tmp_path, Case=_method("validate", line))
    why = _found(more)[0]["Case"]
    assert len(why) == 1 and "cannot be followed" in next(iter(why))
    path = "erpnext.mod.doctype.case.case.Case.validate"
    call = re.search(r"cannot be followed: (.*) \(erpnext", next(iter(why)))[1]
    excused = C.Exceptions({}, {}, {"a reason": f"{path} | {call} | {more.digest(path)}"})
    assert "Case" not in _found(more, exceptions=excused)[0]
    names = EXPECTED | {"Mail Row"}
    assert _problems(more, names, exceptions=excused) == []
    assert "Case is missing" in _problems(more, names, {"Case": "a reason"})[0]  # LEFT_OUT does not cover its own save


def test_an_event_or_a_hook_that_the_framework_adds_is_reported(source, tmp_path):
    with (tmp_path / "frappe/frappe/model/document.py").open("a") as f:
        f.write("    def new_step(self):\n        self.run_method('on_new_step')\n        frappe.get_hooks('new_hooks')\n")
    bad = _problems(C.Source(tmp_path, C.SHIPPED), EXPECTED | {"Mail Row"})
    assert len(bad) == 2 and "new_hooks" in bad[0] and "on_new_step" in bad[1]
    with pytest.raises(ValueError, match="cannot read this part of a hook"):
        _more(source, tmp_path, "scheduler_events['daily'] += ['erpnext.helper.job']\n")


def test_a_call_that_only_reads_or_counts_is_no_finding(source, tmp_path):
    lines = ("rows = [frappe._dict(d) for d in frappe.get_all('Plain')]", "rows.append({'a': 1})", "total = sum(len(str(r)) for r in rows)",
             "frappe.get_doc('Plain', self.ref).save()", "self.append('rows', {'a': total})", "for r in self.get('rows'):", "    r.save()")
    _record(tmp_path, "erpnext", "Case", _method("validate", *lines), [_table("Shared Row")])
    assert "Case" not in _found(C.Source(tmp_path, C.SHIPPED))[0]


def test_a_hook_for_every_record_and_a_computed_key_are_read(source, tmp_path):
    more = _more(source, tmp_path, "some = ['Plain']\ndoc_events = {tuple(some): {'validate': 'erpnext.helper.hooked'}}\n")
    assert "Plain" in _found(more)[0]
    more = _more(source, tmp_path, "doc_events = {'*': {'on_update': 'erpnext.helper.hooked'}}\n")
    assert _found(more)[0].keys() == more.types.keys()
    with pytest.raises(ValueError, match="cannot read this part of a hook"):
        _more(source, tmp_path, "doc_events = {some_function(): {}}\n")


def test_a_job_is_followed_into_other_files_and_into_the_records_it_writes(source, tmp_path):
    (tmp_path / "erpnext/erpnext/far.py").write_text(
        "import frappe\ndef send_all():\n    for d in frappe.get_all('Plain'):\n        frappe.sendmail()\n")
    hooks = "scheduler_events = {'daily': ['erpnext.jobs.start']}\n"
    (tmp_path / "erpnext/erpnext/jobs.py").write_text("from erpnext.far import send_all\ndef start():\n    send_all()\n")
    assert "Plain" in _found(_more(source, tmp_path, hooks))[1]
    (tmp_path / "erpnext/erpnext/jobs.py").write_text("import frappe\ndef start():\n    frappe.new_doc('Case').insert()\n")
    more = _more(source, tmp_path, Case=_method("after_insert", "from erpnext.far import send_all", "send_all()"))
    assert "Plain" in _found(more)[1]


def test_an_exception_that_no_longer_fits_is_reported(source, tmp_path):
    path, names = "erpnext.mod.doctype.mailer.mailer.Mailer.go", EXPECTED | {"Mail Row"}
    digest = source.digest(path)

    def bad(guarded=None, not_followed=None, opened=None, names=names, **switches):
        return "\n".join(_problems(source, names, exceptions=C.Exceptions(guarded or {}, not_followed or {}, opened or {}), **switches))
    assert "changed, read its reason again" in bad(not_followed={"why": f"{path}=0000000000"})
    assert "not in the source" in bad(not_followed={"why": f"{path}_gone={digest}"})
    assert "never meets it" in bad(not_followed={"why": "erpnext.nowhere."})
    assert "no record needs it" in bad(opened={"why": f"{path} | other.call | {digest}"})
    without = names - {"Mailer", "Far Mailer", "Maker", "Hooked", "Other Hooked", "Mail Row"}
    stop = f"{path}={digest} erpnext.helper.tell={source.digest('erpnext.helper.tell')}"
    assert bad({"User": stop}, names=without) == "" and "can set it up now" in bad({"Plain": stop}, names=without)
    assert bad({"Plain.rows": stop}, names=without, Plain=["rows"]) == "" and "can set it up now" in bad({"Plain.rows": stop}, names=without)


def test_a_guard_that_an_installation_sets_up_needs_a_word_on_what_runs_then(source, tmp_path):
    path, digest = "erpnext.mod.doctype.mailer.mailer.Mailer.go", source.digest("erpnext.mod.doctype.mailer.mailer.Mailer.go")
    names = EXPECTED | {"Mail Row"}
    (tmp_path / "erpnext/erpnext/setup.py").write_text("import frappe\ndef install():\n    frappe.get_doc('User', 'a').save()\n")
    after = _more(source, tmp_path, "after_install = 'erpnext.setup.install'\n")

    def bad(src, **installed):
        found = _problems(src, names, exceptions=C.Exceptions({"User": f"{path}={digest}"}, {}, {}, installed))
        return [b for b in found if "install" in b.lower()]
    assert bad(source) == [] and bad(after, User="why") == []
    assert "say in INSTALLED" in bad(after)[0] and "no installation sets it up" in bad(source, User="why")[0]


def test_every_exception_has_a_reason():
    tables = C.engine_rigid_exceptions
    assert all(len(why.split()) > 5 for why in (*tables.NOT_FOLLOWED, *tables.OPEN, *tables.INSTALLED.values(), *tables.TEXT_IS_DATA, *tables.TEXT_NOT_TRACED))
    for path, digest in (*C.EXCEPTIONS.cuts.items(), *C.EXCEPTIONS.digests.items()):
        assert path.endswith(".") and not digest or re.fullmatch(r"[0-9a-f]{10}", digest)


def test_a_change_of_the_pins_alone_runs_this_file():
    """The workflow picks the scripts suite for the pin manifest too, so the next test runs when only a pin moves."""
    line = next(x for x in (REPO / ".github/workflows/tests.yml").read_text(encoding="utf-8").splitlines() if 'echo "scripts=' in x)
    pattern = re.search(r"check_path '(.+?)'\)", line)[1]
    assert re.search(pattern, C.PINS.relative_to(REPO).as_posix()) and re.search(pattern, "scripts/check_engine_rigid_list.py")
    assert not re.search(pattern, "infra/README.md")


def test_the_list_was_searched_at_the_pinned_commits():
    """A pin that moves turns this red: run scripts/check_engine_rigid_list.py, then set searchedAt."""
    assert DATA["searchedAt"] == C.pinned()


def test_the_reasons_and_the_list_agree():
    listed = {*DATA["engineConfigRecords"], *DATA["ledgerRecords"], *DATA["ledgerRepostRecords"]}
    assert not listed & (C.LEFT_OUT.keys() | C.PLAIN) and C.BY_HAND.keys() <= listed
    assert all(why.strip() for why in (*C.LEFT_OUT.values(), *C.BY_HAND.values()))
    assert {n for n, why in C.LEFT_OUT.items() if why == C.SWITCH} <= DATA["switchFields"].keys()


@pytest.mark.skipif(not os.environ.get("ENGINE_SOURCE_DIR"), reason="ENGINE_SOURCE_DIR is not set")
def test_the_list_fits_the_pinned_source():
    src = C.Source(Path(os.environ["ENGINE_SOURCE_DIR"]), C.SHIPPED)
    assert C.problems(src, DATA) == []
    ledger = {*DATA["ledgerRecords"], *DATA["ledgerRepostRecords"]}
    assert C.deep(_adds_nothing, src, ledger, C.LEFT_OUT, C.BY_HAND, C.EXCEPTIONS) == set()
