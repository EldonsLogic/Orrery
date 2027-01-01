"""ADR-0118, "The last owner" (SEC-026): no role is written before Q-1032 is decided. Every grant is refused only because
no store says which roles a company defines (`role_definitions`, IDN-012), so the first store that says it is caught
here while the question is open. Its author reads Q-1032 and the nine orders of ADR-0118 first, and lists the store in
`WRITERS`: its write then runs the cases of ADR-0194 point 9, two people of whom one is an owner for admin rights, and
what it stored is read back. That a listed function is the way the product writes roles is for the reviewer to see."""
import ast
import json
import re
import sqlite3
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "services" / "control-plane"))  # CI runs this file without conftest

from identity.policy import RoleInfo, check_role_change_people  # noqa: E402

NAME = "role_definitions"
CODE = ("services", "apps/engine", "connectors", "components", "infra", "scripts")
SCRIPTS = (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs")  # not parsed: the name anywhere in it counts
PROTOCOL = "services/control-plane/identity/policy.py"  # the shape a store has to have, and no store
# Path of a file that defines `role_definitions` -> `fill(case, folder)`: it fills a new store with `case` (see `cases`) and
# gives back two functions. `change()` asks that store for the change as its service would; a refusal is an exception.
# `read()` opens the store a second time, not through the handle that writes, and gives (person -> roles, the rest): the
# rest is all else that a change leaves behind, such as a version, a history row or a spent approval, but no log of refusals.
# `case.away`: whose account or membership is not active. `case.held_back`: whose owner roles are stored and held back, so
# they are not in the effective set; `read()` gives them all the same. A store in TypeScript or JavaScript is found too and
# cannot pass yet: the cases have to see its own code run, which they can only in Python.
WRITERS = {}


def says(text: str) -> bool:
    """Does this code define `role_definitions`: a function, a name, an attribute, an import under that name, a named
    argument, or the name as text (`setattr`, a dict)?"""
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == NAME:
            return True
        if isinstance(node, (ast.Name, ast.Attribute)) and isinstance(node.ctx, ast.Store) and (
                getattr(node, "id", None) or getattr(node, "attr", None)) == NAME:
            return True
        if (isinstance(node, ast.keyword) and node.arg == NAME or isinstance(node, ast.Constant) and node.value == NAME
                or isinstance(node, ast.alias) and NAME in (node.name, node.asname)):
            return True
    return False


def stores(root: Path) -> list:
    found = []
    for top in CODE:
        for path in sorted((root / top).rglob("*")):
            where = path.relative_to(root)
            if (path.suffix not in (".py", *SCRIPTS) or {"tests", "node_modules"} & set(where.parts)
                    or where.as_posix() == PROTOCOL or not path.is_file()):
                continue
            text = path.read_text(encoding="utf-8")
            if NAME in text and says(text) if path.suffix == ".py" else NAME in text or "roleDefinitions" in text:
                found.append(where.as_posix())
    return found


def decided(questions: str) -> bool:
    row = re.search(r"^\| Q-1032 \| *(.*)$", questions, re.M)
    assert row, "Q-1032 is gone from docs/open-questions.md"
    return row[1].startswith("ANSWERED")


def test_no_store_defines_roles_before_q_1032_is_decided():
    found = stores(ROOT)
    assert not found or decided((ROOT / "docs/open-questions.md").read_text(encoding="utf-8")), (
        f"{found} would let identity give roles, and Q-1032 is open: ADR-0118, 'The last owner'")


@pytest.mark.parametrize("text", [
    "class Store:\n    def role_definitions(self, tenant_id):\n        return ()",
    "class Store:\n    async def role_definitions(self, tenant_id):\n        return ()",
    "class Store:\n    role_definitions = read", "store.role_definitions = read",
    "setattr(store, 'role_definitions', read)", "Store(role_definitions=read)", "store = {'role_definitions': read}",
    "from roles import read as role_definitions"])
def test_a_store_that_defines_roles_is_found(tmp_path, text):
    file = tmp_path / "services" / "role-store" / "store.py"
    file.parent.mkdir(parents=True)
    file.write_text("roles = store.role_definitions(tenant)  # reads only\n")
    assert stores(tmp_path) == []
    file.write_text(text)
    assert stores(tmp_path) == ["services/role-store/store.py"]


@pytest.mark.parametrize("file", ["store.ts", "store.tsx", "store.mjs"])
@pytest.mark.parametrize("text", ["export class Store { async roleDefinitions(tenant: string) { return [] } }",
                                  "export const store = { ['role_definitions']: read }"])
def test_a_store_in_typescript_is_found_and_does_not_pass_yet(tmp_path, file, text):
    folder = tmp_path / "services" / "role-store"
    (folder / "node_modules").mkdir(parents=True)
    for at in (folder / "node_modules" / file, folder / file):
        assert stores(tmp_path) == []
        at.write_text(text)
    assert stores(tmp_path) == [f"services/role-store/{file}"]
    cases_at = tmp_path / "cases"
    cases_at.mkdir()
    assert wrong(small_store(right), cases_at, folder / file) == [f"nothing in {file} ran"]


def test_only_an_answered_question_counts_as_decided():
    assert decided("| Q-1032 | ANSWERED 2027 by both founders | x |")
    assert not decided("| Q-1032 | OPEN 2026-12-30 | x |") and not decided("| Q-1032 | PARTLY ANSWERED | x |")
    with pytest.raises(AssertionError):
        decided("| Q-1031 | ANSWERED | x |")


# --- the two people of a role change, asked of the store itself (ADR-0194 point 9) ------------------------------------
OWNER = RoleInfo("owner", functions=frozenset({"owner"}), scope_type="company")
ADMIN = RoleInfo("it_admin", is_admin=True, scope_type="company")
SALES = RoleInfo("sales", scope_type="branch")
LEAD = RoleInfo("team_lead", is_admin=True, scope_type="branch")  # a role with admin rights that the company made


PLAIN = replace(LEAD, is_admin=False)  # the same role from before it had admin rights
BRANCH_OWNER = replace(OWNER, scope_type="branch")


def case(starter, approver, role, written, *, giving=True, person="p-new", away=(), held_back=(), **roles):
    held = {"p-owner": (OWNER,), "p-owner2": (OWNER,), "p-admin": (ADMIN,), "p-admin2": (ADMIN,), "p-clerk": (SALES,),
            "p-new": (SALES,)}
    held.update({who.replace("_", "-"): what for who, what in roles.items()})
    if not giving:
        held[person] = (*held[person], role)
    return SimpleNamespace(starter=starter, approver=approver, person=person, role=role, giving=giving, roles=held,
                           definitions=(OWNER, ADMIN, SALES, LEAD), away=away, held_back=held_back, written=written)


def cases() -> dict:
    """New ones on each call, so that no store sees what another one did to them. Roles of None cannot be read."""
    return {
        "two admins": case("p-admin", "p-admin2", ADMIN, False),
        "two admins, a role of the company": case("p-admin", "p-admin2", LEAD, False),
        "two admins take it away": case("p-admin", "p-admin2", LEAD, False, giving=False),
        "two admins take it away as it was before": case("p-admin", "p-admin2", PLAIN, False, giving=False),
        "two admins, an owner role": case("p-admin", "p-admin2", OWNER, False),
        "an admin starts for an owner role": case("p-admin", "p-owner", OWNER, False),
        "an admin starts about an owner": case("p-admin", "p-owner", SALES, False, person="p-owner2"),
        "a member without such a role starts": case("p-clerk", "p-owner", SALES, False, p_new=()),
        "a member without such a role approves": case("p-owner", "p-clerk", SALES, False, p_new=()),
        "an owner of a branch": case("p-admin", "p-owner2", ADMIN, False, p_owner2=(BRANCH_OWNER,)),
        "an owner of a branch who is an admin": case("p-admin", "p-owner2", ADMIN, False, p_owner2=(BRANCH_OWNER, ADMIN)),
        "the owner is paused": case("p-admin", "p-owner", ADMIN, False, away=("p-owner",)),
        "the owner who starts is paused": case("p-owner", "p-admin", ADMIN, False, away=("p-owner",)),
        "the admin who starts is paused": case("p-admin", "p-owner", ADMIN, False, away=("p-admin",)),
        "the owner who approves is held back": case("p-admin", "p-owner", ADMIN, False, p_owner=(OWNER, ADMIN),
                                                    held_back=("p-owner",)),
        "the owner who starts is held back": case("p-owner", "p-admin", ADMIN, False, p_owner=(OWNER, ADMIN),
                                                  held_back=("p-owner",)),
        "an admin starts about an owner who is held back": case("p-admin", "p-owner", SALES, False, person="p-owner2",
                                                                held_back=("p-owner2",)),
        "the roles of the owner cannot be read": case("p-admin", "p-owner", ADMIN, False, p_owner=None),
        "one person twice": case("p-owner", "p-owner", ADMIN, False),
        "for oneself": case("p-owner", "p-admin", LEAD, False, person="p-admin"),
        "approved before the role had admin rights": case("p-admin", "p-owner", PLAIN, False),
        "an owner starts": case("p-owner", "p-admin", ADMIN, True),
        "an owner approves": case("p-admin", "p-owner", LEAD, True),
        "an owner takes it away with an admin": case("p-owner", "p-admin", LEAD, True, giving=False),
        "two admins, no admin rights": case("p-admin", "p-admin2", SALES, True, p_new=()),
    }


REFUSED = [name for name, c in cases().items() if not c.written]
ALLOWED = [name for name, c in cases().items() if c.written]


def wrong(fill, folder: Path, where: Path = Path(__file__)) -> list:
    """The cases in which the rows of this store are not what the rule says, read back after a refusal and after a
    change; or in which no code of the store's own file ran."""
    failed, ran = [], set()
    for n, (name, c) in enumerate(cases().items()):
        change, read = fill(c, folder / f"{len(list(folder.iterdir()))}-{n}")
        start, rest = read()
        want = {who: None if held is None else set(held) for who, held in c.roles.items()}
        filled = as_sets(start) == want
        sys.setprofile(lambda frame, *_: ran.add(frame.f_code.co_filename))
        try:
            change()
            done = True
        except Exception:
            done = False
        finally:
            sys.setprofile(None)
        after, rest_after = read()
        if c.written:
            want[c.person] = want[c.person] | {c.role} if c.giving else want[c.person] - {c.role}
        if not filled or done is not c.written or as_sets(after) != want or not c.written and rest_after != rest:
            failed.append(name)
    return failed if str(where) in ran else [f"nothing in {where.name} ran"]


def as_sets(rows: dict) -> dict:
    return {who: None if held is None else set(held) for who, held in rows.items()}


def test_every_store_that_defines_roles_passes_the_cases_for_the_two_people(tmp_path):
    assert sorted(WRITERS) == sorted(stores(ROOT)), "list each store in WRITERS: its own write runs the cases (ADR-0194)"
    assert {at: wrong(fill, tmp_path, ROOT / at) for at, fill in WRITERS.items()} == {at: [] for at in WRITERS}


# --- the cases themselves: a small store with rows in a file, right once and wrong in every way we could think of ------
def pack(roles) -> str:
    return "damaged" if roles is None else json.dumps([[r.name, r.is_admin, sorted(r.functions), r.scope_type] for r in roles])


def unpack(text):
    return tuple(RoleInfo(n, a, frozenset(f), s) for n, a, f, s in json.loads(text))


def small_store(steps):
    """`steps(db, c, ask, put, note)` is the write: `ask` is the rule on the rows of `db`, `put` the role, `note` a history row."""
    def fill(c, file):
        db = sqlite3.connect(file, isolation_level=None)
        db.execute("create table held (who text primary key, roles text)")
        db.execute("create table history (who text)")
        db.executemany("insert into held values (?, ?)", [(who, pack(roles)) for who, roles in c.roles.items()])

        def held(who):
            return unpack(db.execute("select roles from held where who = ?", (who,)).fetchone()[0])

        def asked(who):
            """The effective set; for the one whose role it is, what is stored."""
            return tuple(r for r in held(who) if who == c.person or who not in c.held_back or "owner" not in r.functions)

        def ask(check=check_role_change_people):
            check(SimpleNamespace(roles_for=lambda tenant, who: asked(who), role_definitions=lambda tenant: c.definitions),
                  "t-a", c.starter, c.approver, c.person, c.role, lambda who: who not in c.away)

        def put():
            now = (*held(c.person), c.role) if c.giving else tuple(r for r in held(c.person) if r != c.role)
            db.execute("update held set roles = ? where who = ?", (pack(now), c.person))

        def note():
            db.execute("insert into history values (?)", (c.person,))

        def read():
            second = sqlite3.connect(file)
            try:
                rows = {who: None if text == "damaged" else unpack(text) for who, text in second.execute("select * from held")}
                return rows, second.execute("select count(*) from history").fetchone()
            finally:
                second.close()
        return lambda: steps(db, c, ask, put, note), read
    return fill


def right(db, c, ask, put, note):
    db.execute("begin immediate")
    try:
        ask()
        put()
        note()
    except Exception:
        db.execute("rollback")
        raise
    db.execute("commit")


def dead_code(db, c, ask, put, note):
    if False:
        ask()
    put()


def answer_dropped(db, c, ask, put, note):
    try:
        ask()
    except Exception:
        pass
    put()


def writes_then_asks(db, c, ask, put, note):
    put()
    ask()


def leaves_a_history_row(db, c, ask, put, note):
    note()
    ask()
    put()


def never_commits(db, c, ask, put, note):
    db.execute("begin immediate")
    ask()
    put()


def says_no_but_writes(db, c, ask, put, note):
    put()
    raise PermissionError


def test_the_cases_read_what_is_stored(tmp_path):
    every = list(cases())
    assert wrong(small_store(right), tmp_path) == []
    for steps, failed in ((dead_code, REFUSED), (answer_dropped, REFUSED), (writes_then_asks, REFUSED),
                          (leaves_a_history_row, REFUSED), (never_commits, ALLOWED),
                          (lambda db, c, ask, put, note: ask(), ALLOWED),  # asks, and writes nothing
                          (says_no_but_writes, every)):
        assert wrong(small_store(steps), tmp_path) == failed, steps


def test_a_faked_write_does_not_pass(tmp_path):
    real = small_store(right)

    def its_own_answer(c, file):
        """Nothing is stored: the read gives what the case wants to see."""
        rows = dict(c.roles)

        def change():
            if not c.written:
                raise PermissionError
            rows[c.person] = (*rows[c.person], c.role) if c.giving else tuple(r for r in rows[c.person] if r != c.role)
        return change, lambda: (rows, 0)
    for fill in (real, its_own_answer):  # listed for a store whose file never runs
        assert wrong(fill, tmp_path, tmp_path / "store.py") == ["nothing in store.py ran"]


MISREAD = {  # who is asked about, the roles as stored, the case -> what a careless store tells the rule
    "anybody may start": lambda who, held, c: (*held, ADMIN) if who == c.starter else held,
    "anybody may approve": lambda who, held, c: (*held, ADMIN) if who == c.approver else held,
    "the roles of the member are hidden": lambda who, held, c: () if who == c.person else held,
    "an owner of a branch is an owner": lambda who, held, c: tuple(OWNER if r == BRANCH_OWNER else r for r in held),
    "the role as it was approved": None,  # not as the company defines it now
}


@pytest.mark.parametrize("mistake", MISREAD)
def test_a_store_that_asks_the_rule_about_the_wrong_rows_does_not_pass(tmp_path, mistake):
    tell = MISREAD[mistake]

    def steps(db, c, ask, put, note):
        def check(rows, *asked):
            careless = SimpleNamespace(
                roles_for=(lambda tenant, who: tell(who, rows.roles_for(tenant, who), c)) if tell else rows.roles_for,
                role_definitions=rows.role_definitions if tell else lambda tenant: (c.role,))
            check_role_change_people(careless, *asked)
        ask(check)
        put()
    failed = wrong(small_store(steps), tmp_path)
    assert failed and set(failed) <= set(REFUSED)


@pytest.mark.parametrize("tell, active, failed", [
    (None, lambda who, c: who == c.starter, ["the owner who starts is paused", "the admin who starts is paused"]),
    (None, lambda who, c: who == c.approver, ["the owner is paused"]),
    (lambda who, held, c: c.roles[who], None, ["the owner who approves is held back", "the owner who starts is held back"]),
    (lambda who, held, c: () if who in c.held_back else held, None, ["an admin starts about an owner who is held back"]),
], ids=["a paused starter", "a paused approver", "a held-back role counts", "the held-back role of the member is hidden"])
def test_a_store_that_overlooks_one_of_them_fails_just_that(tmp_path, tell, active, failed):
    def steps(db, c, ask, put, note):
        def check(rows, tenant, starter, approver, person, role, can_sign_in):
            def told(tenant, who):
                held = rows.roles_for(tenant, who)
                return tell(who, held, c) if tell else held
            check_role_change_people(SimpleNamespace(roles_for=told, role_definitions=rows.role_definitions), tenant, starter,
                                     approver, person, role, lambda who: bool(active and active(who, c)) or can_sign_in(who))
        ask(check)
        put()
    assert wrong(small_store(steps), tmp_path) == failed
