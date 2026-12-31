"""ADR-0118, "The last owner" (SEC-026): no role is written before Q-1032 is decided. Every grant is refused only because
no store says which roles a company defines (`role_definitions`, IDN-012), so the first store that says it is caught
here while the question is open. Its author reads Q-1032 and the nine orders of ADR-0118 first."""
import ast
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
NAME = "role_definitions"
RULE = "check_role_change_people"  # the two people of a role change (ADR-0194 point 9), asked where roles are written
CODE = ("services", "apps/engine", "connectors", "components", "infra", "scripts")
PROTOCOL = "services/control-plane/identity/policy.py"  # the shape a store has to have, and no store


def says(text: str) -> bool:
    """Does this code define `role_definitions`: a function, a name, an attribute or `setattr`?"""
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == NAME:
            return True
        if isinstance(node, (ast.Name, ast.Attribute)) and isinstance(node.ctx, ast.Store) and (
                getattr(node, "id", None) or getattr(node, "attr", None)) == NAME:
            return True
        if (isinstance(node, ast.Call) and getattr(node.func, "id", None) == "setattr"
                and any(isinstance(a, ast.Constant) and a.value == NAME for a in node.args)):
            return True
    return False


def asks(text: str) -> bool:
    """Does this code call the rule for the two people?"""
    return any(isinstance(node, ast.Call) and RULE in (getattr(node.func, "id", None), getattr(node.func, "attr", None))
               for node in ast.walk(ast.parse(text)))


def stores(root: Path, name: str = NAME, hit=None) -> list:
    found, hit = [], hit or says
    for top in CODE:
        for path in sorted((root / top).rglob("*.py")):
            where = path.relative_to(root)
            if {"tests", "node_modules"} & set(where.parts) or where.as_posix() == PROTOCOL:
                continue
            text = path.read_text(encoding="utf-8")
            if name in text and hit(text):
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


def test_a_store_that_defines_roles_comes_with_the_rule_for_the_two_people():
    assert not stores(ROOT) or stores(ROOT, RULE, asks), (
        f"a store says which roles a company has, and nothing calls `{RULE}` (identity/policy.py): ADR-0194 point 9")


def test_only_a_call_of_the_rule_counts(tmp_path):
    file = tmp_path / "services" / "role-store" / "store.py"
    file.parent.mkdir(parents=True)
    for text, found in ((f"from policy import {RULE}  # {RULE}()", []), (f"def {RULE}(): pass", []),
                        (f"{RULE}(roles, tenant)", ["services/role-store/store.py"]),
                        (f"policy.{RULE}(roles, tenant)", ["services/role-store/store.py"])):
        file.write_text(text)
        assert stores(tmp_path, RULE, asks) == found


@pytest.mark.parametrize("text", [
    "class Store:\n    def role_definitions(self, tenant_id):\n        return ()",
    "class Store:\n    async def role_definitions(self, tenant_id):\n        return ()",
    "class Store:\n    role_definitions = read", "store.role_definitions = read",
    "setattr(store, 'role_definitions', read)"])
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
