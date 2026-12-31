"""ADR-0118, "The last owner" (SEC-026): no role is written before Q-1032 is decided. Every grant is refused only because
no store says which roles a company defines (`role_definitions`, IDN-012), so the first store that says it is caught
here while the question is open. Its author reads Q-1032 and the nine orders of ADR-0118 first, and lists the store in
`WRITERS`: its write then runs the cases of ADR-0194 point 9, two people of whom one is an owner for admin rights."""
import ast
import re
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
PROTOCOL = "services/control-plane/identity/policy.py"  # the shape a store has to have, and no store
# Path of a file that defines `role_definitions` -> `write(case)`: a function that fills a new store with `case` (see
# `CASES`), asks it for the change as its service would, and gives back the roles that the person holds afterwards.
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
        for path in sorted((root / top).rglob("*.py")):
            where = path.relative_to(root)
            if {"tests", "node_modules"} & set(where.parts) or where.as_posix() == PROTOCOL:
                continue
            text = path.read_text(encoding="utf-8")
            if NAME in text and says(text):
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


def case(starter, approver, role, written, *, giving=True, person="p-new", away=(), **roles):
    held = {"p-owner": (OWNER,), "p-owner2": (OWNER,), "p-admin": (ADMIN,), "p-admin2": (ADMIN,), "p-new": (SALES,)}
    held.update({who.replace("_", "-"): what for who, what in roles.items()})
    if not giving:
        held[person] = (*held[person], role)
    return SimpleNamespace(starter=starter, approver=approver, person=person, role=role, giving=giving, roles=held,
                           definitions=(OWNER, ADMIN, SALES, LEAD), away=away, written=written)


CASES = {
    "two admins": case("p-admin", "p-admin2", ADMIN, False),
    "two admins, a role of the company": case("p-admin", "p-admin2", LEAD, False),
    "two admins take it away": case("p-admin", "p-admin2", LEAD, False, giving=False),
    "two admins, an owner role": case("p-admin", "p-admin2", OWNER, False),
    "an admin starts for an owner role": case("p-admin", "p-owner", OWNER, False),
    "an owner of a branch": case("p-admin", "p-owner2", ADMIN, False, p_owner2=(replace(OWNER, scope_type="branch"),)),
    "the owner is paused": case("p-admin", "p-owner", ADMIN, False, away=("p-owner",)),
    "the roles of the owner cannot be read": case("p-admin", "p-owner", ADMIN, False, p_owner=None),
    "one person twice": case("p-owner", "p-owner", ADMIN, False),
    "for oneself": case("p-owner", "p-admin", LEAD, False, person="p-admin"),
    "approved before the role had admin rights": case("p-admin", "p-owner", replace(LEAD, is_admin=False), False),
    "an owner starts": case("p-owner", "p-admin", ADMIN, True),
    "an owner approves": case("p-admin", "p-owner", LEAD, True),
    "an owner takes it away with an admin": case("p-owner", "p-admin", LEAD, True, giving=False),
    "two admins, no admin rights": case("p-admin", "p-admin2", SALES, True, p_new=()),
}


def wrong(write) -> list:
    """The cases in which this store does not do what the rule says. A refusal may be an error of any kind."""
    failed = []
    for name, c in CASES.items():
        before = c.roles[c.person]
        try:
            after = tuple(write(c))
        except Exception:
            after = before
        want = before if not c.written else (*before, c.role) if c.giving else tuple(r for r in before if r != c.role)
        if set(after) != set(want):
            failed.append(name)
    return failed


def test_every_store_that_defines_roles_passes_the_cases_for_the_two_people():
    assert sorted(WRITERS) == sorted(stores(ROOT)), "list each store in WRITERS: its own write runs CASES (ADR-0194)"
    assert {where: wrong(write) for where, write in WRITERS.items()} == {where: [] for where in WRITERS}


def writer(ask):
    """A store as small as it can be, with `ask(resolver, case)` as its question before the write."""
    def write(c):
        ask(SimpleNamespace(roles_for=lambda tenant, who: c.roles[who], role_definitions=lambda tenant: c.definitions), c)
        held = c.roles[c.person]
        return (*held, c.role) if c.giving else tuple(r for r in held if r != c.role)
    return write


def rule(resolver, c, check=check_role_change_people):
    check(resolver, "t-a", c.starter, c.approver, c.person, c.role, lambda who: who not in c.away)


def in_dead_code(resolver, c):
    if False:
        rule(resolver, c)


def its_answer_is_dropped(resolver, c):
    try:
        rule(resolver, c)
    except Exception:
        pass


def test_the_cases_pass_with_the_rule_and_fail_without_it():
    assert wrong(writer(rule)) == []
    refused = [name for name, c in CASES.items() if not c.written]
    for ask in (in_dead_code, its_answer_is_dropped, lambda resolver, c: rule(resolver, c, check=lambda *a: None)):
        assert wrong(writer(ask)) == refused
    assert wrong(lambda c: c.roles[c.person]) == [name for name, c in CASES.items() if c.written]  # writes nothing
