"""BPL-047 (Q-87): only the control plane, for a staff operator with step-up and an audit record, may migrate a
frozen (non-draft) revision. A caller can never switch it on with a plain flag."""
import ast
import copy
import json
import re
from dataclasses import dataclass
from pathlib import Path

import pytest

from migrate import OperatorGrant, Registry, migrate
from migrate.__main__ import main

BP = Path(__file__).resolve().parents[2]
REPO = BP.parents[1]
FIXTURE = json.loads((BP / "fixtures" / "trading-distribution.blueprint.json").read_text(encoding="utf-8"))


def _reg():
    reg = Registry(latest="0.1.0")

    @reg.register("0.1.0", "0.2.0")
    def s1(d):
        d["x_marker"] = "a"
        return d
    return reg


def _frozen():
    d = copy.deepcopy(FIXTURE)
    d["meta"]["buildState"] = "owner_approved"
    return d


def _codes(r):
    return [i.code for i in r.errors]


def _ok(_grant):
    return True


class _LooseGrant(OperatorGrant):
    """A subclass that skips the construction checks."""
    def __post_init__(self):
        pass


def _grant(**kw):
    base = dict(operator="op_1", step_up=True, audit_ref="aud_1", blueprint_id=FIXTURE["meta"]["id"],
                revision=FIXTURE["meta"]["revision"], target_version="0.2.0")
    return OperatorGrant(**{**base, **kw})


def _migrate_with(grant, doc=None):
    return migrate(doc or _frozen(), "0.2.0", registry=_reg(), validate_result=False, allow_non_draft=grant,
                   grant_verifier=_ok)


@pytest.mark.parametrize("flag", [True, False, 1, 0, "yes", {"operator": "x"}, object()])
def test_a_plain_flag_never_unlocks_a_frozen_revision(flag):
    r = migrate(_frozen(), "0.2.0", registry=_reg(), validate_result=False, allow_non_draft=flag, grant_verifier=_ok)
    assert _codes(r) == ["MIG-STATE-002"]


def test_a_subclass_grant_is_refused():
    loose = _LooseGrant(operator="", step_up=False, audit_ref="", blueprint_id="", revision=0, target_version="")
    r = migrate(_frozen(), "0.2.0", registry=_reg(), validate_result=False, allow_non_draft=loose, grant_verifier=_ok)
    assert _codes(r) == ["MIG-STATE-002"]


def test_no_grant_still_refuses_with_the_state_code():
    assert _codes(migrate(_frozen(), "0.2.0", registry=_reg(), validate_result=False)) == ["MIG-STATE-001"]


class _Str(str):
    pass


_BAD = [{"operator": ""}, {"audit_ref": ""}, {"step_up": False}, {"operator": 5}, {"operator": "   "},
        {"audit_ref": "\t "}, {"operator": "op\n1"}, {"audit_ref": "aud\x001"}, {"operator": _Str("op_1")},
        {"audit_ref": _Str("aud_1")}, {"blueprint_id": ""}, {"target_version": " "}, {"revision": 0}, {"revision": True},
        {"revision": "1"}, {"step_up": 1},
        {"operator": "op\u202e1"}, {"audit_ref": "aud\u200b1"}, {"operator": "op\u20291"}, {"audit_ref": "a\u2066b"}]


@pytest.mark.parametrize("kw", _BAD)
def test_an_incomplete_or_malformed_grant_is_refused_at_construction(kw):
    with pytest.raises(ValueError, match="MIG-GRANT-001"):
        _grant(**kw)


@pytest.mark.parametrize("kw", _BAD)
def test_migrate_revalidates_a_grant_built_around_post_init(kw):
    """object.__new__ skips __post_init__; migrate() runs the same checks and refuses (MIG-STATE-002)."""
    g = object.__new__(OperatorGrant)
    for k, v in {**dict(operator="op_1", step_up=True, audit_ref="aud_1", blueprint_id=FIXTURE["meta"]["id"],
                        revision=FIXTURE["meta"]["revision"], target_version="0.2.0"), **kw}.items():
        object.__setattr__(g, k, v)
    assert _codes(_migrate_with(g)) == ["MIG-STATE-002"]


def test_a_grant_with_missing_fields_is_refused():
    assert _codes(_migrate_with(object.__new__(OperatorGrant))) == ["MIG-STATE-002"]


@pytest.mark.parametrize("kw", [{"blueprint_id": "other-blueprint"}, {"revision": 99}, {"target_version": "0.3.0"}])
def test_a_grant_for_another_blueprint_revision_or_target_is_refused(kw):
    calls = []
    r = migrate(_frozen(), "0.2.0", registry=_reg(), validate_result=False, allow_non_draft=_grant(**kw),
                grant_verifier=lambda g: calls.append(g) or True)
    assert _codes(r) == ["MIG-STATE-002"] and calls == []


def test_a_grant_cannot_be_replayed_on_another_blueprint():
    other = _frozen()
    other["meta"]["id"] = "another-blueprint"
    assert _codes(_migrate_with(_grant(), other)) == ["MIG-STATE-002"]


@pytest.mark.parametrize("state", ["LIVE", "Owner_Approved", "archived", "", None, 5, ["live"], {"a": 1}])
def test_an_unknown_frozen_build_state_is_refused_not_reset(state):
    d = _frozen()
    d["meta"]["buildState"] = state
    for validate in (True, False):  # also with a target other than the schema's current version
        r = migrate(d, "0.2.0", registry=_reg(), validate_result=validate, allow_non_draft=_grant(), grant_verifier=_ok)
        assert _codes(r) == ["MIG-STATE-005"]


def test_a_missing_build_state_is_refused():
    d = _frozen()
    del d["meta"]["buildState"]
    assert _codes(_migrate_with(_grant(), d)) == ["MIG-STATE-005"]


@pytest.mark.parametrize("state", ["owner_approved", "team_reviewed", "built_in_sandbox", "simulated"])
def test_every_pre_live_frozen_state_migrates_with_a_bound_grant(state):
    d = _frozen()
    d["meta"]["buildState"] = state
    r = _migrate_with(_grant(), d)
    assert r.ok and r.previous_build_state == state and r.blueprint["meta"]["buildState"] == "draft"


def test_a_grant_without_a_verifier_is_refused():
    r = migrate(_frozen(), "0.2.0", registry=_reg(), validate_result=False, allow_non_draft=_grant())
    assert _codes(r) == ["MIG-STATE-003"]


@pytest.mark.parametrize("verdict", [False, None, 1, "yes"])
def test_a_verifier_that_does_not_say_true_refuses(verdict):
    r = migrate(_frozen(), "0.2.0", registry=_reg(), validate_result=False, allow_non_draft=_grant(),
                grant_verifier=lambda g: verdict)
    assert _codes(r) == ["MIG-STATE-003"]


def test_a_verifier_that_raises_refuses():
    def boom(g):
        raise RuntimeError("audit store down")
    r = migrate(_frozen(), "0.2.0", registry=_reg(), validate_result=False, allow_non_draft=_grant(), grant_verifier=boom)
    assert _codes(r) == ["MIG-STATE-003"]


def test_the_verifier_gets_the_grant_and_a_single_use_one_works_once():
    used = set()

    def once(g):
        if g.audit_ref in used:
            return False
        used.add(g.audit_ref)
        return True
    g = _grant()
    assert migrate(_frozen(), "0.2.0", registry=_reg(), validate_result=False, allow_non_draft=g, grant_verifier=once).ok
    assert _codes(migrate(_frozen(), "0.2.0", registry=_reg(), validate_result=False, allow_non_draft=g,
                          grant_verifier=once)) == ["MIG-STATE-003"]


def test_a_verified_grant_migrates_resets_to_draft_and_requires_reapproval():
    g = _grant()
    r = migrate(_frozen(), "0.2.0", registry=_reg(), validate_result=False, allow_non_draft=g, grant_verifier=_ok)
    assert r.ok and r.requires_reapproval is True and r.grant == g
    assert r.previous_build_state == "owner_approved"
    assert r.blueprint["meta"]["buildState"] == "draft"  # it drops out of owner_approved, so the build step refuses it
    assert r.blueprint["meta"]["revision"] == FIXTURE["meta"]["revision"] and r.blueprint["meta"]["id"] == FIXTURE["meta"]["id"]


def test_a_failed_migration_does_not_use_up_the_grant():
    """The verifier runs only after the steps and the result check succeed, so a failure never burns a single-use grant."""
    calls = []
    reg = Registry(latest="0.1.0")

    @reg.register("0.1.0", "0.2.0")
    def bad(d):
        raise RuntimeError("boom")
    r = migrate(_frozen(), "0.2.0", registry=reg, validate_result=False, allow_non_draft=_grant(),
                grant_verifier=lambda g: calls.append(g) or True)
    assert _codes(r) == ["MIG-STEP-001"] and calls == []


def test_a_live_blueprint_is_not_migrated_by_this_grant():
    d = _frozen()
    d["meta"]["buildState"] = "live"
    calls = []
    r = migrate(d, "0.2.0", registry=_reg(), validate_result=False, allow_non_draft=_grant(),
                grant_verifier=lambda g: calls.append(g) or True)
    assert _codes(r) == ["MIG-STATE-004"] and calls == []


def test_a_draft_needs_no_grant_and_does_not_require_reapproval():
    d = copy.deepcopy(FIXTURE)
    d["meta"]["buildState"] = "draft"
    r = migrate(d, "0.2.0", registry=_reg(), validate_result=False)
    assert r.ok and r.requires_reapproval is False and r.grant is None and r.previous_build_state is None


def test_a_frozen_no_op_needs_no_grant_and_keeps_its_state():
    f = _frozen()
    r = migrate(f, "0.1.0", registry=_reg(), validate_result=False)
    assert r.ok and r.noop and r.requires_reapproval is False and r.grant is None
    assert r.blueprint == f and r.blueprint["meta"]["buildState"] == "owner_approved"


def test_the_cli_has_no_flag_for_it(tmp_path, capsys):
    p = tmp_path / "bp.json"
    p.write_text(json.dumps(_frozen()), encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        main([str(p), "--allow-non-draft"])
    assert e.value.code == 2


# Names of the grant type may appear only in the migrate package, its tests and the control plane's issuer and verifier
# (BPL-047), the one module outside the migrate package that builds a grant.
_ALLOWED = ("services/blueprint/migrate/", "services/blueprint/tests/", "services/control-plane/blueprintmigration/service.py")
_CODE = {"", ".py", ".ts", ".tsx", ".mts", ".js", ".mjs", ".sh", ".mk", ".yml", ".yaml", ".toml", ".json"}
_SKIP_DIRS = {".git", "node_modules", ".next", "__pycache__", ".venv", "venv", ".claude", "dist", "build"}


def test_only_the_migrate_package_and_tests_name_the_grant():
    """The control plane builds the grant from its own session; no other Python or TypeScript file may even name it
    (an alias or a re-export would let other code build one)."""
    hits = []
    for path in REPO.rglob("*"):
        if path.suffix not in (".py", ".ts", ".tsx", ".mts", ".js", ".mjs") or not path.is_file():
            continue
        rel = path.relative_to(REPO)
        if _SKIP_DIRS & set(rel.parts):
            continue
        rel = rel.as_posix()
        if rel.startswith(_ALLOWED) or "/tests/" in rel and rel.startswith("services/blueprint/"):
            continue
        if re.search(r"OperatorGrant", path.read_text(encoding="utf-8", errors="ignore")):
            hits.append(rel)
    assert hits == []


# The files that may reach the migration, and what reaching it looks like: the control plane's service by name, or the
# migrate package by import, by `python -m migrate`, by its folder or by its start file. A tripwire for the usual ways,
# not a proof: a name put together at run time passes. The engine's own `bench migrate` and `frappe.migrate` are
# something else.
_MAY_MIGRATE = ["services/blueprint/migrate/__init__.py", "services/blueprint/migrate/__main__.py",
                "services/control-plane/blueprintmigration/__init__.py",
                "services/control-plane/blueprintmigration/service.py",
                "services/control-plane/blueprintmigration/stepup.py"]  # names the service in its docstring, calls nothing
_BY_TEXT = re.compile(r"blueprintmigration|MigrationGrantService|migrate_stored|blueprint/migrate\b"
                      r"|\bmigrate/__main__"
                      r"|-m[\"',\s]+(?:[\w.]+\.)?migrate\b"
                      r"|(?:import_module|__import__|run_module|find_spec)\(\s*[\"'](?:[\w.]+\.)?migrate\b")


def _reaches_migration(text, python=True):
    if _BY_TEXT.search(text):
        return True
    names = []
    for node in ast.walk(ast.parse(text)) if python else ():
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names += [f"{node.module or ''}.{a.name}" for a in node.names]
    return any("migrate" in n.split(".") and not n.startswith("frappe.") for n in names)


@pytest.mark.parametrize("text", [
    "from migrate import migrate", "import json, migrate as m", "from migrate.core import (\n    REGISTRY,\n)",
    "from services.blueprint.migrate import migrate", "from services.blueprint import (\n    diff,\n    migrate,\n)",
    "def later():\n    from migrate import migrate", "importlib.import_module('migrate.core')", "__import__(\"migrate\")",
    "subprocess.run([sys.executable, '-m', 'migrate', path])", "os.system('python3 -m migrate plan.json')",
    "sys.path.insert(0, 'services/blueprint/migrate')", "from blueprintmigration.service import MigrationGrantService",
    "cd services/blueprint && python3 migrate/__main__.py p.json"])
def test_the_search_finds_code_that_reaches_the_migration(text):
    assert _reaches_migration(text)


@pytest.mark.parametrize("text", [
    "subprocess.run(['bench', '--site', site, 'migrate'])", "from frappe.migrate import SiteMigration",
    "def migrate():\n    pass", "# the hooks run at migrate time\nimport json", "SCOPE = 'blueprint.migrate'"])
def test_the_search_leaves_the_engines_own_migrate_alone(text):
    assert not _reaches_migration(text)


def _files_that_migrate(root):
    """Code, scripts, workflows, and files without an ending (Dockerfile, Makefile, a script), at the top and in the
    code folders."""
    paths = list(root.glob("*"))
    for top in (".github", "apps", "components", "connectors", "evals", "infra", "scripts", "services", "web"):
        paths += (root / top).rglob("*")
    found = []
    for path in paths:
        rel = path.relative_to(root)
        known = path.suffix in _CODE or path.name.startswith(("Dockerfile", "Makefile"))
        if not known or _SKIP_DIRS & set(rel.parts) or "tests" in rel.parts or not path.is_file():
            continue
        if _reaches_migration(path.read_text(encoding="utf-8", errors="ignore"), path.suffix == ".py"):
            found.append(rel.as_posix())
    return sorted(found)


def test_the_search_looks_into_every_kind_of_file(tmp_path):
    callers = [".github/workflows/x.yml", "Makefile", "infra/Dockerfile", "infra/Dockerfile.dev", "infra/x.mk",
               "scripts/move-plan", "scripts/move.sh"]
    for rel in callers + ["scripts/tests/try.sh", "web/node_modules/x/run", "services/README.md"]:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("run:\n\tpython3 -m migrate plan.json\n", encoding="utf-8")
    assert _files_that_migrate(tmp_path) == callers


def test_nothing_migrates_a_stored_plan_yet():
    """The build state machine cannot take the migrated form of a plan it already recorded, so the control plane's
    service stays the only caller of `migrate()` and stays unused until point 3 of ADR-0144 is built (BPL-047
    row; tests/build_state/test_bs_migrated_frozen.py holds the refusal)."""
    assert _files_that_migrate(REPO) == _MAY_MIGRATE
