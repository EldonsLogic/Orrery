"""BPL-027: compile the trading fixture and apply it through the real engine adapter on a bench site.

Flow: compile services/blueprint/fixtures/trading-distribution.blueprint.json with the BPL-004 compiler ->
plan and preview -> DDL plan gate (apply without gateApproved is refused) -> apply through ChangeEngineAdapter
wired to FrappeRuntimeBackend on a real site -> read the site back and compare with the Blueprint -> re-apply
is a no-op -> an incremental change rolls back (BPL-008) to the prior state.

The bench tests need a real, freshly created bench site and skip with an explicit reason otherwise. How to run
them: apps/engine/change_engine/README.md, section "BPL-027 integration test". Synthetic data only.
"""
from __future__ import annotations

import contextlib
import copy
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from types import SimpleNamespace

from change_engine.adapter import ADAPTER_ID, ChangeEngineAdapter, FrappeBackendError, FrappeSiteResolver, make_frappe_adapter
from change_engine.adapter import contracts_support as cs
from change_engine.adapter.mapping import (
    ADAPTER_DOCTYPE_MODULE,
    BLUEPRINT_TO_FRAPPE_FIELDTYPE,
    ENGINE_NAME_PREFIX,
    CONTRACT_CHILD_LISTS,
    _sanitize_custom_fieldname,
    is_contract_mapped_entity,
    mapped_child_list,
    engine_role_name,
    engine_state_name,
    entity_to_doctype,
)

REPO_ROOT = Path(os.environ.get("PLATFORM_REPO_ROOT") or Path(__file__).resolve().parents[5]).expanduser()
SERVICES_BP_DIR = REPO_ROOT / "services" / "blueprint"
FIXTURE = SERVICES_BP_DIR / "fixtures" / "trading-distribution.blueprint.json"
MAPPING = REPO_ROOT / "contracts" / "examples" / "engine-mapping-golden-path.json"
# Every engine-mapping example is a separate mapping over the same fixture; an entity is mapped in only one of them.
MAPPINGS = (MAPPING, REPO_ROOT / "contracts" / "examples" / "engine-mapping-purchasing.json")


def _contract_native_fields() -> dict:
    """{(entity, field): native engine field or None} for fields the contract stores under another name, read from the files."""
    out = {}
    for path in MAPPINGS:
        for ent in json.loads(path.read_text(encoding="utf-8"))["entities"]:
            for fld in ent["fields"]:
                if fld.get("engineField") != fld["blueprintField"]:
                    out[(ent["blueprintEntity"], fld["blueprintField"])] = fld.get("engineField")
    return out


CONTRACT_NATIVE = _contract_native_fields()
BENCH_SITE = os.environ.get("BPL027_BENCH_SITE", "")
SITES_PATH = os.path.expanduser(os.environ.get("BPL027_SITES_PATH", "~/frappe-bench/sites"))
# ERP-039: the real-bench runner passes the id the bench site was made from; the site_map key must be that id.
TENANT = os.environ.get("BPL027_TENANT_ID") or "t_bpl027"
# Blueprint permission action -> engine permission flag.
ACTION_FLAG = {"read": "read", "create": "create", "update": "write", "submit": "submit", "cancel": "cancel", "delete": "delete"}
# Engine permission flags on a rule (ADR-0039 section 2, ADR-0051).
RULE_FLAGS = ("read", "write", "create", "delete", "submit", "cancel", "amend", "report", "export", "import", "share",
              "print", "email", "set_user_permissions")
# Tables whose row counts must not move on a no-op re-apply.
FINGERPRINT_TABLES = ("Role", "Workflow", "Workflow Document State", "Workflow Transition", "Report", "Custom Field",
                      "Property Setter", "DocType", "Warehouse", "Custom DocPerm")


_ENV_PATCH = mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "test"})


def setUpModule():
    _ENV_PATCH.start()  # ERP-027: the offline DDL simulator is refused unless CHANGE_ENGINE_ENV is dev or test


def tearDownModule():
    _ENV_PATCH.stop()


def _import_compiler():
    for p in (SERVICES_BP_DIR, SERVICES_BP_DIR / "diff"):
        if str(p) not in sys.path:
            sys.path.insert(0, str(p))
    from compiler import compile_blueprint  # type: ignore[import-not-found]
    from registry import Registry  # type: ignore[import-not-found]
    return compile_blueprint, Registry


def bench_skip_reason() -> str | None:
    """Return why the bench tests cannot run here, or None when a bench site is configured."""
    if not BENCH_SITE:
        return "BPL027_BENCH_SITE is not set: needs a fresh bench site (see change_engine README, BPL-027)"
    try:
        import frappe  # type: ignore[import-not-found]  # noqa: F401
    except ImportError:
        return "frappe is not importable: run inside the bench Python environment (see change_engine README, BPL-027)"
    try:
        _import_compiler()
    except ImportError as exc:
        return f"Blueprint compiler not importable ({exc.name}): mount services/blueprint and install jsonschema"
    return None


REQUIRE_LIVE_ENV = "REQUIRE_BPL027_LIVE"


def live_skip_reason(env) -> str | None:
    """Why the bench class skips, or None when it must run. BPL-041: REQUIRE_BPL027_LIVE=1 (to be set by real-bench CI, slice 2) never
    skips; the class then fails in ``live_config_problem`` when no bench is usable (same rule as ERP-031)."""
    return None if env.get(REQUIRE_LIVE_ENV) == "1" else bench_skip_reason()


def live_config_problem(env) -> str | None:
    """The fail-closed rule: REQUIRE_BPL027_LIVE=1 without a usable bench is an error, never a skip."""
    if env.get(REQUIRE_LIVE_ENV) != "1":
        return None
    # ERP-039: the runner passes the id the bench site was made from; without it the site_map key is no site's label
    return bench_skip_reason() or (None if env.get("BPL027_TENANT_ID") else
                                   "BPL027_TENANT_ID is not set: the real-bench runner passes the id the bench site was made from")


def missing_prerequisite(env, state: dict, key: str) -> None:
    """An earlier ordered test did not reach ``key``. REQUIRE_BPL027_LIVE=1 makes that a failure, never a skip (BPL-041
    review round 1): a skipped successor would hide the failure of its predecessor."""
    if key in state:
        return
    message = f"earlier step did not reach {key!r}"
    if env.get(REQUIRE_LIVE_ENV) == "1":
        raise AssertionError(f"{REQUIRE_LIVE_ENV}=1 but {message}")
    raise unittest.SkipTest(message)


def load_fixture() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def without_attachments(bp: dict) -> dict:
    """The adapter refuses Blueprint type 'attachment' (unsupported_value_type, same as the fake); swap it for string."""
    bp = copy.deepcopy(bp)
    for ent in bp["entities"]:
        for fld in ent["fields"]:
            if fld["type"] == "attachment":
                fld["type"] = "string"
    return bp


def without_unenforceable_constraints(bp: dict) -> dict:
    """Q-603 (BPL-031 review): entity.add refuses a new unique or indexed field on a built-in engine type, because the
    guarded field path cannot deploy that DDL here and the field must never apply without its constraint. Until Q-603 is
    answered the fixture is adapted in memory, like the attachment type above: the constraint is dropped from every field
    of a contract-mapped entity that the adapter would have to add (customer_code, supplier_code). A field the engine
    already holds under the same name (item_code) needs no DDL and keeps it, so the plan still gates unique_or_index."""
    bp = copy.deepcopy(bp)
    mapped, native = set(), set()
    for path in MAPPINGS:
        for ent in json.loads(path.read_text(encoding="utf-8"))["entities"]:
            mapped.add(ent["blueprintEntity"])
            native |= {(ent["blueprintEntity"], f["blueprintField"]) for f in ent["fields"] if f.get("engineField") == f["blueprintField"]}
    for ent in bp["entities"]:
        for fld in ent["fields"]:
            if ent["id"] in mapped and (ent["id"], fld["id"]) not in native:
                fld.pop("unique", None)
                fld.pop("indexed", None)
    return bp


def without_unbuilt(bp: dict) -> dict:
    """BPL-033: the engine backend refuses what it would only half build (`unbuilt_definition_reason`): inline relations
    on an entity with no contract mapping (an 0.1.0 or 0.3.0 artifact carries the fixture's child tables there, and no
    adapter creates them: credit_note, sales_quote, stock_transfer) and a report with no entity (stock_on_hand: its metric
    is not bound to an engine report). Adapted in memory like the attachment type above, until the adapter builds child
    tables on its own types and a stock report binding exists: such relations are dropped and such a report is removed with every
    reference to it. On a mapped built-in type only the list the mapping names stays (Q-968 point 2, `mapped_child_list`);
    price_list's `lines` (to price_list_item, which the mapping gives no parent) is dropped."""
    bp = copy.deepcopy(bp)
    for ent in bp["entities"]:
        if not is_contract_mapped_entity(ent["id"]):
            ent.pop("relations", None)
        elif isinstance(ent.get("relations"), list):
            ent["relations"] = [r for r in ent["relations"] if mapped_child_list(ent["id"], r)]
    gone = {r["id"] for r in bp["reports"] if not r.get("entity")}
    bp["reports"] = [r for r in bp["reports"] if r["id"] not in gone]

    def scrub(node):
        if isinstance(node, dict):
            for key, val in node.items():
                if key == "reports" and isinstance(val, list) and all(isinstance(x, str) for x in val):
                    node[key] = [x for x in val if x not in gone]
                else:
                    scrub(val)
        elif isinstance(node, list):
            for val in node:
                scrub(val)

    scrub(bp)
    return bp


# The raw fixture's steps the plan refuses as unsupported_value_type, in plan order (BPL-033, Eldon's change 3 on #917):
# purchase_invoice for its attachment field, credit_note, sales_quote and stock_transfer for their inline child tables on
# an own type, price_list for a list the mapping does not name (Q-968 point 2), stock_on_hand for its missing entity. The
# offline twin is in test_bpl_033_nothing_ignored.
RAW_FIXTURE_REFUSED = ["/entities/credit_note", "/entities/price_list", "/entities/purchase_invoice",
                       "/entities/sales_quote", "/entities/stock_transfer", "/reports/stock_on_hand"]


def apply_ready(bp: dict) -> dict:
    return without_unbuilt(without_unenforceable_constraints(without_attachments(bp)))


def with_unmapped_builtin_role(bp: dict) -> dict:
    """Add an entity named for an ERPNext built-in that is still outside the reviewed mapping (Payment Entry) and a
    role that grants it. Supplier, Price List and the purchase documents are mapped since BPL-034 and plan."""
    bp = copy.deepcopy(bp)
    entity = copy.deepcopy(next(e for e in bp["entities"] if e["id"] == "payment"))
    entity["id"] = "payment_entry"
    bp["entities"].append(entity)
    role = copy.deepcopy(bp["roles"][0])
    role["id"] = "payment_clerk"
    role["permissions"] = [{"entity": "payment_entry", "actions": ["read"]}]
    bp["roles"].append(role)
    return bp


def compile_for_adapter(bp: dict) -> dict:
    """Compile with the real BPL-004 compiler, then retarget to this adapter's id and reseal.

    The compiler passes meta.engineTarget through ("change_engine" in the fixture) while the adapter id is
    "frappe" (compiler open question 4, contract 16.12), so the test retargets and reseals the artifact.
    """
    compile_blueprint, Registry = _import_compiler()
    reg = Registry.from_manifests(
        [json.loads(p.read_text(encoding="utf-8")) for p in sorted((SERVICES_BP_DIR / "fixtures" / "registry").glob("*.json"))]
    )
    result = compile_blueprint(bp, reg, json.loads(MAPPING.read_text(encoding="utf-8")), environment="sandbox")
    if not result.ok:
        raise AssertionError([str(e) for e in result.errors])
    art = copy.deepcopy(result.artifact)
    art["engineTarget"] = {"adapter": ADAPTER_ID, "versionSet": art["engineTarget"]["versionSet"]}
    return seal(art)


def seal(art: dict) -> dict:
    art = copy.deepcopy(art)
    if art.get("inverse"):
        art["inverse"] = seal(art["inverse"])
    digest, art_id = cs.artifact_hashes(art)
    art["artifactId"] = art_id
    art["integrity"] = {"algorithm": "sha256-canonical-json-v1", "contentHash": digest, "signature": None}
    return art


def one_step_artifact(base_art: dict, kind: str, base: dict, target: dict, step: dict, check: str,
                      inverse: dict | None = None) -> dict:
    """A sealed artifact of one step on the fixture's site (its compiler, engine target and components), with one
    post-condition on the step's pointer."""
    impact = step["impact"]
    counts = dict.fromkeys(("cosmetic", "config", "data_shape", "destructive", "compliance", "access", "branding"), 0)
    counts[impact] = 1
    return seal({
        "artifactSchema": "0.1.0", "kind": kind, "compiler": base_art["compiler"],
        "blueprint": {"id": base_art["blueprint"]["id"], "base": base, "target": target, "diffHash": "sha256:" + "3" * 64},
        "engineTarget": base_art["engineTarget"], "components": base_art["components"], "steps": [step],
        "skippedOps": [], "postConditions": [{"id": "pc_001", "check": check, "pointer": step["pointer"]}],
        "risk": {"counts": counts, "total": 1, "maxImpact": impact, "needsDdlPlanGate": step["ddlImpact"] != "none",
                 "touchesCompliance": False, "touchesAccess": False, "touchesLedgerOrTax": False,
                 "requiresTeamReview": False, "irreversibleSteps": 0},
        "inverse": inverse,
    })


def report_change_artifacts(base_art: dict, base: dict, target: dict) -> tuple[dict, dict, dict]:
    """BPL-033 slice 3 fix round 2 (Eldon's change 1 on #953): a forward artifact that changes the fixture's existing
    `my_orders` report (a column, the same readers) and its inverse that puts the held definition back; and that held
    step."""
    held = next(s for s in base_art["steps"] if s["pointer"] == "/reports/my_orders")
    old = held["params"]["definition"]
    new = {**old, "metrics": [{**old["metrics"][0], "groupBy": ["customer"]}]}

    def step(definition: dict) -> dict:
        return {**copy.deepcopy(held), "seq": 1, "params": {"definition": copy.deepcopy(definition)}}

    inverse = one_step_artifact(base_art, "inverse", target, base, step(old), "exists")
    return one_step_artifact(base_art, "forward", base, target, step(new), "exists", inverse), inverse, held


def expected_engine_config(bp: dict) -> dict:
    """What a correct apply must leave on the site, derived from the Blueprint alone.

    Role and workflow-state names are the adapter-owned names (SEC-022, ADR-0051), never the raw Blueprint ids;
    "permissions" lists the Blueprint's own grants (what the Blueprint asks for, before ADR-0051 narrows it).
    """
    role = engine_role_name
    mapped, doctypes = {}, {}
    for path in MAPPINGS:
        if path.exists():
            for ent in json.loads(path.read_text(encoding="utf-8"))["entities"]:
                doctypes[ent["blueprintEntity"]] = ent["engineDocType"]
                for fld in ent["fields"]:
                    if fld.get("engineField"):
                        mapped[(ent["blueprintEntity"], fld["blueprintField"])] = fld["engineField"]
    # BPL-031: expected document types come from the mapping contract, never from the adapter's own mapper, so a
    # duplicate (a custom "Purchase Order Line" beside the built-in "Purchase Order Item") cannot hide. An entity
    # with no mapping becomes an adapter-owned custom document type named by title-casing its id (ADR-0051 item 3).
    custom = {e["id"]: " ".join(w.capitalize() for w in e["id"].split("_")) for e in bp["entities"] if e["id"] not in doctypes}
    return {
        "roles": sorted(role(r["id"]) for r in bp["roles"]),
        "workflows": {
            wf["id"]: {
                "doctype": entity_to_doctype(wf["entity"]),
                "states": sorted(engine_state_name(s["id"]) for s in wf["states"]),
                "transitions": sorted(
                    (engine_state_name(t["from"]), t.get("actionLabels", {}).get("en") or t["id"], engine_state_name(t["to"]), r)
                    for t in wf["transitions"]
                    for r in [role(x) for x in t["allowedRoles"]]
                ),
            }
            for wf in bp["workflows"]
        },
        "reports": {
            r["id"]: {"doctype": entity_to_doctype(r["entity"]) if r.get("entity") else None,
                      "roles": sorted(role(x) for x in r["visibleToRoles"])}
            for r in bp["reports"]
        },
        "warehouses": sorted(loc["id"] for loc in bp["locations"] if loc["kind"] == "warehouse"),
        "entities": {e["id"]: doctypes.get(e["id"]) or custom[e["id"]] for e in bp["entities"]},
        "custom_entities": sorted(custom.values()),
        "fields": {
            (e["id"], f["id"]): {mapped.get((e["id"], f["id"])), f["id"], "custom_" + f["id"]} - {None}
            for e in bp["entities"]
            for f in e["fields"]
            if f["type"] in BLUEPRINT_TO_FRAPPE_FIELDTYPE
        },
        "permissions": sorted(
            (r["id"], entity_to_doctype(p["entity"]), ACTION_FLAG[a])
            for r in bp["roles"]
            for p in r.get("permissions", [])
            for a in p["actions"]
            if a in ACTION_FLAG
        ),
    }


def _attr(obj, key: str):
    return obj.get(key) if isinstance(obj, dict) else getattr(obj, key, None)


def name_clashes(f, exp: dict) -> list[str]:
    """Every engine role and workflow state the apply wrote must carry the adapter-owned name exactly (SEC-022).

    The engine matches names without case, so a lookup of a raw Blueprint id can land on a built-in record
    ("auditor" -> "Auditor"); this read-back fails on any such alias, on any transition or report role that is
    not the managed one, and on a state that resolves to a differently spelled record."""
    clashes = [f"role:{r}" for r in exp["roles"] if f.db.get_value("Role", r, "name") != r]
    for wf_id, want in exp["workflows"].items():
        wf = f.get_doc("Workflow", wf_id)
        got_states = {_attr(s, "state") for s in wf.states}
        clashes += [f"{wf_id}:state:{s}" for s in want["states"] if s not in got_states]
        clashes += [f"{wf_id}:record:{s}" for s in want["states"] if f.db.get_value("Workflow State", s, "name") != s]
        got = {(_attr(t, "state"), _attr(t, "action"), _attr(t, "next_state"), _attr(t, "allowed")) for t in wf.transitions}
        clashes += [f"{wf_id}:transition:{t}" for t in want["transitions"] if t not in got]
    for rep_id, want in exp["reports"].items():
        got_roles = sorted(_attr(r, "role") for r in f.get_doc("Report", rep_id).roles)
        if got_roles != want["roles"]:
            clashes.append(f"report:{rep_id}:{got_roles}")
    return clashes


def entity_gaps(f, exp: dict) -> dict:
    """BPL-031 (was BPL-027 finding 2): read the engine back against expected_engine_config, independent of the adapter.

    "missing" lists every expected document type that does not exist and every Blueprint field that is neither a
    native engine field nor a custom field on it. "duplicates" lists every document type the adapter made (custom,
    in its own module) that is not one of the expected custom entities, such as a custom twin of a built-in."""
    missing = []
    for ent_id, dt in exp["entities"].items():
        if not f.db.exists("DocType", dt):
            missing.append(f"doctype {dt} ({ent_id})")
            continue
        names = {_attr(d, "fieldname") for d in f.get_meta(dt).fields}
        missing += [f"{dt}.{fid}" for (eid, fid), cands in exp["fields"].items() if eid == ent_id and not cands & names]
    made = {str(_attr(r, "name")) for r in f.get_all("DocType", filters={"custom": 1, "module": ADAPTER_DOCTYPE_MODULE}, fields=["name"])}
    return {"missing": sorted(missing), "duplicates": sorted(made - set(exp["custom_entities"]))}


def expected_grants(f, bp: dict) -> dict:
    """ADR-0051 grant table, written independently of the adapter: {(role, doctype): {"flags", "if_owner", "hidden"}}.

    Fail closed: location scopes are withheld until record scoping exists; a grant without read, or hiding a field
    the engine does not hold, is withheld; a grant that masks fields gets no create or write (ADR-0039 RM-018);
    submit needs a submittable type and write, cancel needs submit, amend needs create and cancel."""
    out = {}
    for r in bp["roles"]:
        scope = r["scope"]["type"]
        if scope not in ("company", "own_records"):
            continue
        for p in r["permissions"]:
            acts, dt = set(p["actions"]), entity_to_doctype(p["entity"])
            meta = f.get_meta(dt)
            names = {_attr(d, "fieldname") for d in meta.fields}
            hidden, native, withheld = [], [], False
            for h in p.get("hiddenFields", []):
                # Every representation is masked or the grant is withheld (BPL-031 re-review): the native field the contract
                # names (or None: the data lives on another record), a native field of the same name, and the custom twin.
                held = {h} & names
                if (p["entity"], h) in CONTRACT_NATIVE:
                    n = CONTRACT_NATIVE[(p["entity"], h)]
                    withheld |= n is None or n not in names
                    held |= {n} & names
                # a native field is protected only where it already sits above level 0; the adapter never moves it
                withheld |= any(int(_attr(meta.get_field(n), "permlevel") or 0) < 1 for n in held)
                native += sorted(held)
                twin = _sanitize_custom_fieldname(h)
                if twin in names:
                    hidden.append(twin)
                else:
                    withheld |= not held
            if "read" not in acts or withheld:
                continue
            masked = bool(p.get("hiddenFields") or p.get("readOnlyFields"))
            flags = {"read"} | {"delete"} & acts
            if not masked and scope == "company":  # ERP-008 S2, ADR-0039 items 23 and 24: export only here
                flags |= {"export"} & acts
            if not masked:
                flags |= {"create"} & acts | ({"write"} if "update" in acts else set())
            if int(getattr(meta, "is_submittable", 0) or 0) and "write" in flags and "submit" in acts:
                flags.add("submit")
                if "cancel" in acts:
                    flags.add("cancel")
                    if "create" in flags:
                        flags.add("amend")
            out[(engine_role_name(r["id"]), dt)] = {"flags": flags, "if_owner": int(scope == "own_records"), "hidden": hidden,
                                                    "native": native}
    return out


def grant_gaps(f, bp: dict) -> dict:
    """Compare managed permission rules on the site with expected_grants (BPL-032): missing, extra, field levels."""
    exp = expected_grants(f, bp)
    rules: dict = {}
    for row in f.get_all("Custom DocPerm", fields=["*"]):
        role = str(_attr(row, "role") or "")
        if role.startswith(ENGINE_NAME_PREFIX):
            on = {k for k in RULE_FLAGS if int(_attr(row, k) or 0)}
            rules[(role, _attr(row, "parent"), int(_attr(row, "permlevel") or 0))] = (on, int(_attr(row, "if_owner") or 0))
    act = {(r, dt): v for (r, dt, lvl), v in rules.items() if lvl == 0 and v[0]}
    missing = sorted((r, dt, fl) for (r, dt), e in exp.items() for fl in e["flags"] - act.get((r, dt), (set(), 0))[0])
    extra = sorted((r, dt, fl) for (r, dt), (on, _o) in act.items() for fl in on - exp.get((r, dt), {"flags": set()})["flags"])
    missing += sorted((r, dt, "if_owner") for (r, dt), e in exp.items() if (r, dt) in act and act[(r, dt)][1] != e["if_owner"])
    # A field-level rule may only carry read, and write where the role writes the document (ADR-0039 item 3).
    extra += sorted((r, dt, f"{fl}@{lvl}") for (r, dt, lvl), (on, _o) in rules.items() if lvl
                    for fl in on - ({"read", "write"} & exp.get((r, dt), {"flags": set()})["flags"]))
    levels = []
    for (r, dt), e in exp.items():
        meta = f.get_meta(dt)
        readers = [k for k in exp if k[1] == dt]
        for fn in e["hidden"]:
            lvl = int(_attr(meta.get_field(fn), "permlevel") or 0)
            if lvl == 0 or "read" in rules.get((r, dt, lvl), (set(), 0))[0]:
                levels.append((r, dt, fn, "visible"))
            levels += [(o, dt, fn, "hidden") for (o, _d) in readers
                       if fn not in exp[(o, _d)]["hidden"] and lvl and "read" not in rules.get((o, dt, lvl), (set(), 0))[0]]
    for (r, dt), e in exp.items():
        for n in e["native"]:  # a native cost field must not be readable by the role that hides it
            lvl = int(_attr(f.get_meta(dt).get_field(n), "permlevel") or 0)
            if lvl == 0 or "read" in rules.get((r, dt, lvl), (set(), 0))[0]:
                levels.append((r, dt, n, "native visible"))
    return {"missing": missing, "extra": extra, "levels": sorted(set(levels))}


def ctx(version: str = "0.1.2") -> dict:
    return {
        "contractVersion": version,
        "requestId": "01J00000000000000000000027",
        "correlationId": "corr_bpl027_01",
        "tenantId": TENANT,
        "caller": {"service": "control_plane", "onBehalfOf": {"kind": "user", "id": "usr_owner"}},
        "deadlineMs": 120000,
    }


def new_adapter(db_path: str) -> ChangeEngineAdapter:
    return make_frappe_adapter(
        db_path=db_path,
        site_resolver=FrappeSiteResolver(site_map={TENANT: BENCH_SITE}),
        sites_path=SITES_PATH,
        test_hooks=False,
    )


@contextlib.contextmanager
def site_db():
    """Open the bench site directly for read-back (independent of the adapter under test)."""
    import frappe  # type: ignore[import-not-found]

    cwd = os.getcwd()
    os.chdir(SITES_PATH)
    try:
        frappe.init(site=BENCH_SITE, sites_path=".")
        frappe.connect()
        yield frappe
    finally:
        frappe.destroy()
        os.chdir(cwd)


def ensure_synthetic_company() -> None:
    """Tenant provisioning (not the adapter) sets up the company; do it here with synthetic data if missing."""
    with site_db() as f:
        if f.get_all("Company", limit=1):
            return
        from erpnext.setup.setup_wizard.setup_wizard import setup_complete  # type: ignore[import-not-found]

        setup_complete(f._dict({
            "country": "Saudi Arabia", "currency": "SAR", "fy_start_date": "2026-01-01", "fy_end_date": "2026-12-31",
            "company_name": "Synthetic Trading Co", "company_abbr": "STC", "chart_of_accounts": "Standard",
            "domain": "Distribution", "company_tagline": "Synthetic BPL-027 test company", "full_name": "Synthetic Owner",
            "email": "owner.bpl027@example.invalid", "language": "English",
        }))
        f.db.commit()


def fingerprint() -> dict:
    with site_db() as f:
        return {t: f.db.count(t) for t in FINGERPRINT_TABLES}


def compile_revision(bp: dict, base: dict, artifact_schemas: list | None = None) -> dict:
    """The incremental artifact from ``base`` to ``bp`` with the real BPL-004 compiler (BPL-039: it carries its compiled
    inverse), retargeted to this adapter like ``compile_for_adapter``, inverse included, and resealed. BPL-033 slice 5 B:
    ``artifact_schemas`` is the adapter's ``capabilities().artifactSchemaVersions``; with it a derived reorder compiles to
    schema 0.3.0 (sent at contract 0.3.0), without it to 0.2.0, which this adapter does not list and refuses."""
    compile_blueprint, Registry = _import_compiler()
    reg = Registry.from_manifests(
        [json.loads(p.read_text(encoding="utf-8")) for p in sorted((SERVICES_BP_DIR / "fixtures" / "registry").glob("*.json"))]
    )
    result = compile_blueprint(bp, reg, json.loads(MAPPING.read_text(encoding="utf-8")), environment="sandbox", base=base,
                               artifact_schemas=artifact_schemas)
    if not result.ok:
        raise AssertionError([str(e) for e in result.errors])
    art = copy.deepcopy(result.artifact)
    art["engineTarget"] = {"adapter": ADAPTER_ID, "versionSet": art["engineTarget"]["versionSet"]}
    if art.get("inverse"):
        art["inverse"]["engineTarget"] = dict(art["engineTarget"])
    return seal(art)


def next_revision(bp: dict) -> dict:
    bp = copy.deepcopy(bp)
    bp["meta"]["revision"] += 1
    return bp


# BPL-033 (Q-968): the six engine document types that hold their line list, written out from the engine (not derived with
# the adapter's mapper): {engine type: (engine field, line type)}. test_05 reads each on the bench and compares it with
# `CONTRACT_CHILD_LISTS`.
ENGINE_LINE_LISTS = {"Sales Order": ("items", "Sales Order Item"), "Delivery Note": ("items", "Delivery Note Item"),
                     "Sales Invoice": ("items", "Sales Invoice Item"), "Purchase Order": ("items", "Purchase Order Item"),
                     "Purchase Receipt": ("items", "Purchase Receipt Item"),
                     "Purchase Invoice": ("items", "Purchase Invoice Item")}
# BPL-033: a single reference added later by `relation.add` to a mapped type (price_list, the engine's Price List).
HELD_REFERENCE = {"id": "bench_owner_ref", "target": "customer", "cardinality": "one", "kind": "reference",
                  "labels": {"en": "Owner (bench)", "ar": "المالك"}}


def held_reference_removal(base_art: dict, bp: dict, digits: tuple[str, str] = ("c", "d")) -> tuple[dict, dict]:
    """Two sealed artifacts on the site at ``base_art``'s target (``bp`` applied): (v2) ``relation.add`` of
    ``HELD_REFERENCE`` on price_list, inverse its ``relation.quarantine``; (v3) the ``entity.quarantine`` of price_list
    carrying that reference, with the compiler's phases, as it emits a type's removal (test_bpl_033_mapped_relations),
    inverse the ``entity.add`` of the same definition. Built by hand: ``relation.add`` needs a type whose record holds a
    relations list, and the fixture's other entities link to each such mapped type, so the compiler refuses to remove
    one. Used on the bench (test_22) and offline (test_bpl_033_mapped_relations)."""
    v1 = base_art["blueprint"]["target"]
    v2, v3 = ({"hash": "sha256:" + d * 64, "revision": v1["revision"] + n} for n, d in ((1, digits[0]), (2, digits[1])))
    ref = copy.deepcopy(HELD_REFERENCE)
    held = copy.deepcopy(next(e for e in bp["entities"] if e["id"] == "price_list"))
    held["relations"] = [*held["relations"], copy.deepcopy(ref)]
    rel_ptr, ent_ptr = "/entities/price_list/relations/" + ref["id"], "/entities/price_list"
    parents = [{"kind": "entity", "id": "price_list"}]

    def step(kind: str, phase: int, pointer: str, subject: dict, definition: dict, impact: str, ddl: str) -> dict:
        return {"seq": 1, "phase": phase, "kind": kind, "pointer": pointer, "impact": impact, "ddlImpact": ddl,
                "reversible": True, "params": {"definition": definition}, "sourceOps": [pointer], "subject": subject}

    rel_subject = {"kind": "relation", "id": ref["id"], "parents": parents}
    ent_subject = {"kind": "entity", "id": "price_list", "parents": []}
    add_back = one_step_artifact(base_art, "inverse", v2, v1, step("relation.quarantine", 15, rel_ptr, rel_subject, ref,
                                                                   "destructive", "none"), "quarantined")
    art_b = one_step_artifact(base_art, "forward", v1, v2, step("relation.add", 5, rel_ptr, rel_subject, ref, "data_shape",
                                                                "additive"), "exists", add_back)
    put_back = one_step_artifact(base_art, "inverse", v3, v2, step("entity.add", 4, ent_ptr, ent_subject, held,
                                                                   "data_shape", "additive"), "exists")
    art_c = one_step_artifact(base_art, "forward", v2, v3, step("entity.quarantine", 16, ent_ptr, ent_subject, held,
                                                                "destructive", "none"), "quarantined", put_back)
    return art_b, art_c


# Engine rows that show what an apply left (BPL-027 test_09 to test_12), keyed so that a row saved again with the same
# content keeps its key: child rows (report roles, permission rules) by their content, the rest by name.
_VOLATILE = {"modified", "creation", "modified_by", "owner", "_user_tags", "_comments", "_assign", "_liked_by", "idx"}
_ROW_KEYS = {"Custom Field": ("name",), "Property Setter": ("name",), "Report": ("name",),
             "Has Role": ("parenttype", "parent", "role"), "Custom DocPerm": ("parent", "role", "permlevel", "if_owner")}


def engine_rows() -> dict:
    with site_db() as f:
        out = {}
        for table, key in _ROW_KEYS.items():
            filters = {"parenttype": "Report"} if table == "Has Role" else None
            for row in f.get_all(table, filters=filters, fields=["*"]):
                k = (table,) + tuple(str(row.get(x)) for x in key)
                out[k] = tuple(sorted((c, str(v)) for c, v in row.items() if c not in _VOLATILE and (table != "Has Role" or c != "name")))
        return out


def rows_changed(before: dict, after: dict) -> dict:
    return {"added": sorted(set(after) - set(before)), "removed": sorted(set(before) - set(after)),
            "changed": sorted(k for k in set(before) & set(after) if before[k] != after[k])}


def column_on_engine(f, doctype: str, column: str) -> bool:
    """Read from the database's own catalogue, not the engine's cached table description."""
    return bool(f.db.sql("select count(*) from information_schema.columns where table_schema = database() "
                         "and table_name = %s and column_name = %s", (f"tab{doctype}", column))[0][0])


class TestBpl027Offline(unittest.TestCase):
    """Runs everywhere: the skip is explicit and the expected read-back is derived from the fixture."""

    def test_skip_reason_names_what_is_missing(self) -> None:
        reason = bench_skip_reason()
        if BENCH_SITE:
            self.skipTest("bench configured")
        self.assertIn("BPL027_BENCH_SITE", reason or "")

    def test_expected_config_covers_the_fixture(self) -> None:
        exp = expected_engine_config(load_fixture())
        self.assertEqual(len(exp["roles"]), 8)
        self.assertEqual(sorted(exp["workflows"]), ["purchase_order_flow", "sales_invoice_flow", "sales_order_flow", "stock_transfer_flow"])
        self.assertEqual(exp["warehouses"], ["wh_jeddah", "wh_riyadh"])
        self.assertEqual(exp["workflows"]["sales_order_flow"]["doctype"], "Sales Order")
        self.assertIn(("warehouse_keeper", "Delivery Note", "submit"), exp["permissions"])


    def _apply_fixture_offline(self):
        """Apply the fixture's entities, role grants (mapped, purchasing and custom), workflows and reports through the real backend on a
        simulated engine whose names match without case, like the bench (no compiler needed)."""
        from change_engine.adapter import FrappeRuntimeBackend
        from change_engine.tests.ci_engine_fake import CaseInsensitiveEngine

        bp = apply_ready(load_fixture())
        engine = CaseInsensitiveEngine("bpl027.localhost")
        backend = FrappeRuntimeBackend(site_resolver=FrappeSiteResolver(site_map={TENANT: "bpl027.localhost"}),
                                       frappe_factory=lambda: engine, offline_ddl_simulator=True)
        auditor_before = engine.db.get_value("Role", "Auditor", ["name", "disabled"])
        for section, kind in (("entities", "entity.add"), ("roles", "role.upsert"), ("workflows", "workflow.upsert"),
                              ("reports", "report.upsert")):
            for elem in bp[section]:
                backend.execute_step(TENANT, {"seq": 1, "kind": kind, "pointer": f"/{section}/{elem['id']}",
                                              "subject": {"kind": section[:-1], "id": elem["id"]}, "params": {"definition": elem}})
        self.assertEqual(engine.db.get_value("Role", "Auditor", ["name", "disabled"]), auditor_before)
        return bp, engine

    def test_04b_offline_records_carry_adapter_owned_names(self) -> None:
        """SEC-022: the same read-back as bench test_04b, on a case-insensitive simulated engine."""
        bp, engine = self._apply_fixture_offline()
        self.assertEqual(name_clashes(engine, expected_engine_config(bp)), [])

    def test_06_offline_mapped_grants_reach_the_engine(self) -> None:
        """BPL-032: the same read-back as bench test_06, on a case-insensitive simulated engine."""
        bp, engine = self._apply_fixture_offline()
        self.assertEqual(grant_gaps(engine, bp), {"missing": [], "extra": [], "levels": []})
        granted = expected_grants(engine, bp)
        self.assertIn(("bp-owner", "Sales Order"), granted)  # the check is not vacuous
        self.assertIn(("bp-owner", "Delivery Note"), granted)  # delivery_note is in the reviewed mapping (PR #235 r2)
        self.assertEqual(granted[("bp-sales_rep", "Sales Order")]["if_owner"], 1)
        self.assertNotIn(("bp-warehouse_keeper", "Delivery Note"), granted)  # warehouse scope: withheld

    def test_06c_offline_literal_grants_and_untouched_engine_rules(self) -> None:
        """Review round 1 (item 6) & round 2 (item 4): literal expectations written by hand from the fixture and the
        ADR-0051 table, with no adapter helper; built-in roles' rules, seeded built-in DocTypes, and non-owned field
        levels stay exactly as they were."""
        from change_engine.adapter import FrappeRuntimeBackend
        from change_engine.tests.ci_engine_fake import CaseInsensitiveEngine

        bp = apply_ready(load_fixture())
        engine = CaseInsensitiveEngine("bpl027.localhost")
        engine.add_field("Item", "valuation_secret", permlevel=2)  # an engine field on a level the adapter never owns
        engine.add_field("Customer", "credit_hold", permlevel=1)
        backend = FrappeRuntimeBackend(site_resolver=FrappeSiteResolver(site_map={TENANT: "bpl027.localhost"}),
                                       frappe_factory=lambda: engine, offline_ddl_simulator=True)
        for section, kind in (("entities", "entity.add"), ("roles", "role.upsert")):
            for elem in bp[section]:
                backend.execute_step(TENANT, {"seq": 1, "kind": kind, "pointer": f"/{section}/{elem['id']}",
                                              "subject": {"kind": section[:-1], "id": elem["id"]}, "params": {"definition": elem}})
        rules = {(r["role"], r["parent"], int(r.get("permlevel") or 0)): (
                     {k for k in ("read", "write", "create", "delete", "submit", "cancel", "amend", "report", "export", "import",
                                  "share", "print", "email", "set_user_permissions") if int(r.get(k) or 0)}, int(r.get("if_owner") or 0))
                 for r in engine.rows("Custom DocPerm")}
        self.assertEqual(rules[("bp-owner", "Sales Order", 0)], ({"read", "create", "write", "export"}, 0))
        self.assertEqual(rules[("bp-owner", "Delivery Note", 0)], ({"read", "export"}, 0))
        self.assertEqual(rules[("bp-accountant", "Sales Invoice", 0)], ({"read", "create", "write", "submit", "cancel", "amend", "export"}, 0))
        self.assertEqual(rules[("bp-accountant", "Sales Order", 0)], ({"read", "export"}, 0))  # submit without update: dropped
        self.assertEqual(rules[("bp-accountant", "Delivery Note", 0)], ({"read", "export"}, 0))
        self.assertEqual(rules[("bp-sales_rep", "Sales Order", 0)], ({"read", "create", "write", "submit", "cancel", "amend"}, 1))
        self.assertEqual(rules[("bp-sales_rep", "Delivery Note", 0)], ({"read"}, 1))
        self.assertEqual(rules[("bp-auditor", "Payment", 0)], ({"read", "export"}, 0))  # a document type the adapter made
        # BPL-031: entity.add now gives Customer its credit_limit, so the grant that hides it applies (read only, level 2).
        self.assertEqual(rules[("bp-sales_rep", "Customer", 0)], ({"read"}, 1))
        # BPL-031 review: the contract stores cost_price in the native valuation_rate, which sits on level 0 here (no tenant
        # provisioning ran), so masking the custom twin protects nothing and the sales rep's Item grant is withheld.
        self.assertNotIn(("bp-sales_rep", "Item", 0), rules)
        self.assertFalse([k for k in rules if k[0] in ("bp-warehouse_keeper", "bp-branch_sales_manager")])  # location scopes
        # Field levels are used only where the fixture hides a field the engine now holds (BPL-031): Customer and Item.
        self.assertEqual({(k[1], k[2]) for k in rules if k[0].startswith("bp-") and k[2] != 0}, {("Customer", 2)})
        # BPL-032 after BPL-034: the purchasing and price-list built-ins are in the reviewed mapping and hold the fixture's grants.
        self.assertEqual(rules[("bp-owner", "Supplier", 0)], ({"read", "create", "write", "export"}, 0))
        self.assertEqual(rules[("bp-owner", "Purchase Order", 0)], ({"read", "create", "write", "export"}, 0))  # cancel without submit: dropped
        self.assertEqual(rules[("bp-accountant", "Purchase Order", 0)], ({"read", "export"}, 0))  # submit without update: dropped
        self.assertEqual(rules[("bp-accountant", "Purchase Invoice", 0)], ({"read", "create", "write", "submit", "export"}, 0))
        self.assertEqual(rules[("bp-purchasing_officer", "Purchase Order", 0)],
                         ({"read", "create", "write", "submit", "cancel", "amend", "export"}, 0))
        self.assertEqual(rules[("bp-sales_rep", "Price List", 0)], ({"read"}, 1))
        # Seeded built-in DocTypes remain custom=0 (never overwritten by entity.add).
        doctypes = {d["name"]: d for d in engine.rows("DocType")}
        for dt in ("Delivery Note", "Supplier", "Price List", "Purchase Order", "Purchase Receipt", "Purchase Invoice"):
            self.assertEqual(doctypes[dt]["custom"], 0, dt)
        builtin = {k: v for k, v in rules.items() if not k[0].startswith("bp-")}
        self.assertEqual(builtin, {("Auditor", "Customer", 0): ({"read"}, 0),
                                   ("Sales User", "Customer", 0): ({"read", "write", "create"}, 0),
                                   ("Sales User", "Item", 0): ({"read"}, 0)})
        levels = {fn: int(getattr(engine.get_meta(dt).get_field(fn), "permlevel", 0) or 0)
                  for dt, fn in (("Item", "valuation_secret"), ("Customer", "credit_hold"))}
        self.assertEqual(levels, {"valuation_secret": 2, "credit_hold": 1})
        # The only Property Setter is the field level of the hidden field entity.add created on Customer (BPL-031), placed on
        # the free level (Customer.credit_hold holds 1).
        self.assertEqual({(r["doc_type"], r["field_name"], r["property"], int(r["value"])) for r in engine.rows("Property Setter")},
                         {("Customer", "custom_credit_limit", "permlevel", 2)})

    def test_06d_offline_purchasing_grants_plan_and_unmapped_builtins_are_still_refused(self) -> None:
        """ADR-0051 item 3 after BPL-034 and BPL-032: Supplier, Price List and the purchase documents are in the reviewed
        mapping, so the fixture roles that grant them apply and plan like the sales ones; a built-in engine document type
        outside the mapping (Payment Entry) is still refused at both plan and apply time."""
        from change_engine.adapter import FrappeRuntimeBackend
        from change_engine.tests.ci_engine_fake import CaseInsensitiveEngine

        bp, engine = self._apply_fixture_offline()
        backend = FrappeRuntimeBackend(site_resolver=FrappeSiteResolver(site_map={TENANT: "bpl027.localhost"}),
                                       frappe_factory=lambda: engine, offline_ddl_simulator=True)
        granted = expected_grants(engine, bp)
        for doctype in ("Supplier", "Price List", "Purchase Order", "Purchase Receipt", "Purchase Invoice"):
            self.assertIn(("bp-owner", doctype), granted)

        bp_x = with_unmapped_builtin_role(bp)
        clerk = next(r for r in bp_x["roles"] if r["id"] == "payment_clerk")
        with self.assertRaises(FrappeBackendError) as err:
            backend.execute_step(TENANT, {"seq": 1, "kind": "role.upsert", "pointer": "/roles/payment_clerk",
                                          "subject": {"kind": "role", "id": "payment_clerk"}, "params": {"definition": clerk}})
        self.assertEqual(err.exception.details.get("reasonCode"), "protected_subject")
        self.assertTrue(err.exception.side_effect_free)
        self.assertIsNone(engine.db.get_value("Role", "bp-payment_clerk", "name"))

        # Plan time on the compiled trading fixture: every role plans (gated, never blocked); with the Payment Entry
        # grant added, only that one role.upsert step is blocked, with no writes. On a fresh engine: the one above
        # holds the fixture's workflows outside any adapter record, which a plan refuses (M1 of the first read of #1222).
        engine = CaseInsensitiveEngine("bpl027.localhost")
        adapter = make_frappe_adapter(
            site_resolver=FrappeSiteResolver(site_map={TENANT: "bpl027.localhost"}),
            frappe_factory=lambda: engine,
            offline_ddl_simulator=True,
            test_hooks=False,
        )
        art = compile_for_adapter(bp)
        prov = adapter.call("provision_site", ctx(), {
            "idempotencyKey": "idemp_bpl027_06d_prov", "engineTarget": art["engineTarget"],
            "blueprintId": art["blueprint"]["id"], "siteClass": "sandbox", "countryPack": "sa",
        })
        self.assertTrue(prov["ok"], prov)
        planned = adapter.call("plan", ctx(), {"artifact": art})
        self.assertTrue(planned["ok"], planned)
        self.assertEqual(planned["result"]["verdict"], "needs_gate_approval")
        self.assertFalse([s for s in planned["result"]["steps"] if s["disposition"] in ("blocked", "unsupported")])

        art_x = compile_for_adapter(bp_x)
        planned_x = adapter.call("plan", ctx(), {"artifact": art_x})
        self.assertTrue(planned_x["ok"], planned_x)
        self.assertEqual(planned_x["result"]["verdict"], "rejected")
        blocked = [s for s in planned_x["result"]["steps"] if s["disposition"] == "blocked"]
        by_seq = {s["seq"]: s for s in art_x["steps"]}
        self.assertEqual([by_seq[s["seq"]]["pointer"] for s in blocked], ["/roles/payment_clerk"])
        self.assertEqual(blocked[0].get("reasonCode"), "protected_subject")
        self.assertIsNone(engine.db.get_value("Role", "bp-payment_clerk", "name"))

    @staticmethod
    def _two_warehouse_artifact(target: dict) -> dict:
        steps = [
            {"seq": i, "phase": 3, "kind": "location.upsert", "subject": {"kind": "location", "id": wid, "parents": []},
             "pointer": f"/locations/{wid}", "impact": "config", "ddlImpact": "none", "reversible": True,
             "params": {"definition": {"id": wid, "kind": "warehouse", "labels": {"en": wid, "ar": wid}}},
             "sourceOps": [f"/locations/{wid}"]}
            for i, wid in ((1, "wh_a"), (2, "wh_b"))
        ]
        counts = dict.fromkeys(("cosmetic", "config", "data_shape", "destructive", "compliance", "access", "branding"), 0)
        counts["config"] = 2
        return seal({"artifactSchema": "0.1.0", "kind": "forward", "compiler": {"name": "bpl-compiler", "version": "0.1.0"},
                     "blueprint": {"id": "bp-offline", "base": None, "target": {"hash": "sha256:" + "1" * 64, "revision": 1},
                                   "diffHash": None},
                     "engineTarget": target, "components": [], "steps": steps, "skippedOps": [], "postConditions": [],
                     "risk": {"counts": counts, "total": 2, "maxImpact": "config", "needsDdlPlanGate": False,
                              "touchesCompliance": False, "touchesAccess": False, "touchesLedgerOrTax": False,
                              "requiresTeamReview": False, "irreversibleSteps": 0},
                     "inverse": None})

    def test_engine_failure_mid_apply_compensates_when_proven_side_effect_free(self) -> None:
        """A proven pre-write failure (side_effect_free=True) compensates prior steps cleanly without mutating or aliasing site.config."""
        adapter = make_frappe_adapter(simulated=True, test_hooks=False)
        target = {"adapter": ADAPTER_ID, "versionSet": "set-example"}
        res = adapter.call("provision_site", ctx(), {"idempotencyKey": "idemp_bpl027_off_prov", "engineTarget": target,
                                                    "blueprintId": "bp-offline", "siteClass": "sandbox", "countryPack": "sa"})
        self.assertTrue(res["ok"], res)
        art = self._two_warehouse_artifact(target)
        backend = adapter.frappe_backend
        real = backend.execute_step

        def failing_pre_write(tenant_id, step):
            if step["seq"] == 2 and step["kind"] == "location.upsert":
                raise FrappeBackendError("site_not_ready", stage="execute", side_effect_free=True)
            return real(tenant_id, step)

        backend.execute_step = failing_pre_write
        plan = adapter.call("plan", ctx(), {"artifact": art})["result"]
        out = adapter.call("apply", ctx(), {"idempotencyKey": "idemp_bpl027_off_apply", "artifact": art,
                                            "planToken": plan["planToken"],
                                            "approvals": {"changeApproved": "01J00000000000000000000010"}})["result"]
        self.assertEqual(out["status"], "compensated", out)
        self.assertEqual(out["site"]["state"], "ready", out)

    def test_engine_failure_after_db_write_rolls_back_and_enters_recovery_required(self) -> None:
        """Fail closed: if execute_step raises after a DB write, rollback runs and the site enters recovery_required."""
        adapter = make_frappe_adapter(simulated=True, test_hooks=False)
        target = {"adapter": ADAPTER_ID, "versionSet": "set-example"}
        res = adapter.call("provision_site", ctx(), {"idempotencyKey": "idemp_bpl027_off_prov_rr", "engineTarget": target,
                                                    "blueprintId": "bp-offline", "siteClass": "sandbox", "countryPack": "sa"})
        self.assertTrue(res["ok"], res)
        art = self._two_warehouse_artifact(target)
        backend = adapter.frappe_backend
        sim_frappe = backend._acquire_frappe()

        rollbacks = []
        orig_rollback = sim_frappe.db.rollback

        def spy_rollback():
            rollbacks.append(True)
            return orig_rollback()

        sim_frappe.db.rollback = spy_rollback

        writes = []
        orig_get_doc = sim_frappe.get_doc

        def partial_write_then_fail(payload, *args, **kwargs):
            doc = orig_get_doc(payload, *args, **kwargs)
            if isinstance(payload, dict) and payload.get("doctype") == "Warehouse" and payload.get("warehouse_name") == "wh_b":
                orig_insert = doc.insert

                def insert_then_boom(*iargs, **ikwargs):
                    orig_insert(*iargs, **ikwargs)
                    writes.append(payload["warehouse_name"])
                    raise RuntimeError("simulated crash after DB write")

                object.__setattr__(doc, "insert", insert_then_boom)
            return doc

        sim_frappe.get_doc = partial_write_then_fail
        plan = adapter.call("plan", ctx(), {"artifact": art})["result"]
        out = adapter.call("apply", ctx(), {"idempotencyKey": "idemp_bpl027_off_apply_rr", "artifact": art,
                                            "planToken": plan["planToken"],
                                            "approvals": {"changeApproved": "01J00000000000000000000010"}})["result"]
        self.assertEqual(writes, ["wh_b"], "test precondition: DB write must have happened before raising")
        self.assertEqual(out["status"], "recovery_required", out)
        self.assertEqual(out["site"]["state"], "recovery_required", out)
        self.assertTrue(rollbacks, "execute_step must call f.db.rollback() when a step raises")

    def test_warehouse_lookup_fails_closed_on_zero_or_multiple_companies_and_disable_noops_without_company(self) -> None:
        """Fail closed on 0 or >1 companies unless named; location.disable is a documented no-op when 0 companies exist."""
        calls = []
        meta = SimpleNamespace(get_field=lambda name: SimpleNamespace(fieldname=name) if name == "company" else None)

        def stub(companies, existing, default_company=None):
            db = SimpleNamespace(
                get_value=lambda dt, flt, field: calls.append(flt) or existing,
                set_value=lambda *a, **kw: calls.append(("set_value", a)),
                commit=lambda: None,
                rollback=lambda: None,
                sql=lambda *a, **kw: [(1,)],
            )
            return SimpleNamespace(
                get_meta=lambda dt: meta,
                get_all=lambda dt, **kw: list(companies),
                defaults=SimpleNamespace(get_global_default=lambda key: default_company),
                db=db,
            )

        backend = make_frappe_adapter(simulated=True).frappe_backend

        # 0 companies: upsert fails closed (site_not_ready, side_effect_free=True)
        with self.assertRaises(FrappeBackendError) as err:
            backend._find_warehouse(stub([], None), "wh_riyadh", require_company=True)
        self.assertEqual(err.exception.code, "site_not_ready")
        self.assertTrue(err.exception.side_effect_free)

        # 0 companies: location.disable is a safe no-op (no company-scoped warehouse can exist)
        self.assertEqual(backend._find_warehouse(stub([], None), "wh_riyadh", require_company=False), (None, None))
        zero_co_backend = make_frappe_adapter(simulated=True).frappe_backend
        zero_co_backend._frappe_factory = lambda: stub([], None)
        zero_co_backend.execute_step(
            TENANT,
            {"kind": "location.disable", "pointer": "/locations/wh_riyadh", "subject": {"kind": "location", "id": "wh_riyadh"},
             "params": {"definition": {"id": "wh_riyadh", "kind": "warehouse"}}},  # BPL-033: a disable names its kind
        )

        # >1 companies without explicit company: fails closed even if global default is set
        with self.assertRaises(FrappeBackendError) as err_multi:
            backend._find_warehouse(stub(["Alpha Co", "Beta Co"], None, default_company="Alpha Co"), "wh_riyadh", require_company=True)
        self.assertEqual(err_multi.exception.code, "site_not_ready")
        self.assertTrue(err_multi.exception.side_effect_free)

        with self.assertRaises(FrappeBackendError) as err_multi_dis:
            backend._find_warehouse(stub(["Alpha Co", "Beta Co"], None, default_company="Alpha Co"), "wh_riyadh", require_company=False)
        self.assertEqual(err_multi_dis.exception.code, "site_not_ready")

        # >1 companies WITH explicit company: selects the named company (or fails closed if unknown)
        self.assertEqual(
            backend._find_warehouse(stub(["Alpha Co", "Beta Co"], "wh_riyadh - BC"), "wh_riyadh", company_name="Beta Co"),
            ("wh_riyadh - BC", "Beta Co"),
        )
        self.assertEqual(calls[-1], {"warehouse_name": "wh_riyadh", "company": "Beta Co"})
        with self.assertRaises(FrappeBackendError) as err_unknown:
            backend._find_warehouse(stub(["Alpha Co", "Beta Co"], None), "wh_riyadh", company_name="Gamma Co")
        self.assertEqual(err_unknown.exception.code, "site_not_ready")

        # Exactly 1 company: uses that sole company
        self.assertEqual(backend._find_warehouse(stub(["Synthetic Co"], "wh_riyadh - SC"), "wh_riyadh"),
                         ("wh_riyadh - SC", "Synthetic Co"))
        self.assertEqual(calls[-1], {"warehouse_name": "wh_riyadh", "company": "Synthetic Co"})


@unittest.skipIf(live_skip_reason(os.environ) is not None, live_skip_reason(os.environ) or "")
class TestBpl027FixtureRealAdapter(unittest.TestCase):
    """End to end on a real bench site. Tests run in name order and share one site."""

    state: dict = {}

    @classmethod
    def setUpClass(cls) -> None:
        problem = live_config_problem(os.environ)
        if problem:  # REQUIRE_BPL027_LIVE=1 without a usable bench: a failure, never a skip (BPL-041)
            raise AssertionError(f"{REQUIRE_LIVE_ENV}=1 but the bench is not usable: {problem}")
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db_path = os.path.join(cls.tmp.name, "adapter.sqlite")
        cls.bp_raw = load_fixture()
        cls.bp_full = apply_ready(cls.bp_raw)
        cls.bp = cls.bp_full
        cls.art_raw = compile_for_adapter(cls.bp_raw)
        cls.art = compile_for_adapter(cls.bp)
        cls.art_builtin = compile_for_adapter(with_unmapped_builtin_role(cls.bp))
        cls.expected = expected_engine_config(cls.bp)
        cls.adapter = new_adapter(cls.db_path)
        ensure_synthetic_company()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def need(self, key: str) -> None:
        missing_prerequisite(os.environ, self.state, key)

    def call(self, op: str, inp: dict, adapter: ChangeEngineAdapter | None = None) -> dict:
        return (adapter or self.adapter).call(op, ctx(), inp)

    def plan(self, art: dict) -> dict:
        res = self.call("plan", {"artifact": art})
        self.assertTrue(res["ok"], res)
        return res["result"]

    def _plan_preview_and_refuse_without_gate(self) -> None:
        plan = self.plan(self.art)
        self.assertEqual(plan["verdict"], "needs_gate_approval", plan)
        gated = {(s["seq"], s.get("reasonCode")) for s in plan["steps"] if s["disposition"] == "gated"}
        reasons = {r for _, r in gated}
        self.assertIn("unique_or_index", reasons)  # item_code, customer_code, supplier_code are unique
        self.assertIn("protected_subject", reasons)  # role.upsert is gated by the adapter
        self.assertFalse([s for s in plan["steps"] if s["disposition"] in ("blocked", "unsupported")], plan)
        preview = self.call("preview", {"artifact": self.art})
        self.assertTrue(preview["ok"], preview)
        self.assertEqual(preview["result"]["verdict"], "needs_gate_approval")
        before = fingerprint()
        refused = self.call("apply", {
            "idempotencyKey": "idemp_bpl027_apply_nogate",
            "artifact": self.art,
            "planToken": plan["planToken"],
            "approvals": {"changeApproved": "01J00000000000000000000010", "teamReviewed": "01J00000000000000000000012"},
        })
        self.assertEqual(refused["result"]["status"], "rejected", refused)
        self.assertEqual(refused["result"]["error"]["code"], "approval_missing")
        self.assertIn("/approvals/gateApproved", refused["result"]["error"]["details"]["fields"])
        self.assertEqual(fingerprint(), before, "a refused apply changed the site")
        self.state.update(plan=plan, predicted=preview["result"]["predictedExportHash"])

    def _apply_planned_artifact(self) -> None:
        res = self.call("apply", {
            "idempotencyKey": "idemp_bpl027_apply_v1",
            "artifact": self.art,
            "planToken": self.state["plan"]["planToken"],
            "approvals": {
                "changeApproved": "01J00000000000000000000010",
                "gateApproved": "01J00000000000000000000011",
                "teamReviewed": "01J00000000000000000000012",
            },
        })
        self.assertTrue(res["ok"], res)
        out = res["result"]
        failed = [s for s in out["steps"] if s["status"] != "applied"]
        self.assertEqual(out["status"], "applied", {"error": out.get("error"), "failed": failed[:3]})
        self.assertEqual(out["exportHash"], self.state["predicted"])
        self.state.update(applied=out)

    def test_01_provision_fresh_site_and_raw_fixture_is_refused(self) -> None:
        res = self.call("provision_site", {
            "idempotencyKey": "idemp_bpl027_provision",
            "engineTarget": self.art["engineTarget"],
            "blueprintId": self.art["blueprint"]["id"],
            "siteClass": "sandbox",
            "countryPack": "sa",
        })
        self.assertTrue(res["ok"], f"provision failed (is the site fresh?): {res}")
        raw = self.plan(self.art_raw)
        self.assertEqual(raw["verdict"], "rejected")
        bad = [s for s in raw["steps"] if s["disposition"] != "ok" and s.get("reasonCode") == "unsupported_value_type"]
        seqs = {s["seq"]: s["pointer"] for s in self.art_raw["steps"]}
        self.assertEqual([seqs[s["seq"]] for s in bad], RAW_FIXTURE_REFUSED)
        self.state["provisioned"] = True

    def test_01b_plan_allows_mapped_purchasing_grants_and_refuses_unmapped_builtins(self) -> None:
        """SEC-022 / BPL-032 after BPL-034: on a real site, plan lets role.upsert grants on Supplier, Price List and the
        purchase documents through (gated, never blocked), and still refuses a grant on a built-in DocType outside the
        reviewed mapping (Payment Entry) with protected_subject, before any write."""
        self.need("provisioned")
        before = fingerprint()
        mapped_plan = self.plan(self.art)
        self.assertEqual(mapped_plan["verdict"], "needs_gate_approval", mapped_plan)
        self.assertFalse([s for s in mapped_plan["steps"] if s["disposition"] in ("blocked", "unsupported")], mapped_plan)
        self.assertEqual(fingerprint(), before, "plan modified the site")

        plan = self.plan(self.art_builtin)
        self.assertEqual(plan["verdict"], "rejected", plan)
        blocked = [s for s in plan["steps"] if s["disposition"] == "blocked"]
        by_seq = {s["seq"]: s for s in self.art_builtin["steps"]}
        self.assertEqual([by_seq[s["seq"]]["pointer"] for s in blocked], ["/roles/payment_clerk"])
        self.assertEqual(blocked[0].get("reasonCode"), "protected_subject")
        self.assertEqual(fingerprint(), before, "plan modified the site")

    def test_02_plan_preview_and_ddl_gate_refuses_without_gate_approval(self) -> None:
        self.need("provisioned")
        self._plan_preview_and_refuse_without_gate()

    def test_03_apply_through_real_adapter(self) -> None:
        self.need("plan")
        self._apply_planned_artifact()

    def test_04_readback_roles_workflows_reports_locations_settings(self) -> None:
        """Compared case-insensitively: the engine matches record names without case (see test_04b)."""
        self.need("applied")
        exp, low = self.expected, (lambda items: sorted(tuple(str(x).lower() for x in i) if isinstance(i, tuple) else str(i).lower() for i in items))
        with site_db() as f:
            for role in exp["roles"]:
                self.assertEqual(f.db.get_value("Role", role, "disabled"), 0, role)
            for wf_id, want in exp["workflows"].items():
                wf = f.get_doc("Workflow", wf_id)
                self.assertEqual((wf.document_type, int(wf.is_active)), (want["doctype"], 1), wf_id)
                self.assertEqual(low(s.state for s in wf.states), low(want["states"]), wf_id)
                got = [(t.state, t.action, t.next_state, t.allowed) for t in wf.transitions]
                self.assertEqual(low(got), low(want["transitions"]), wf_id)
            for rep_id, want in exp["reports"].items():
                rep = f.get_doc("Report", rep_id)
                self.assertEqual(int(rep.disabled), 0, rep_id)
                if want["doctype"]:  # a report without an entity (stock_on_hand) has no Blueprint-defined doctype
                    self.assertEqual(rep.ref_doctype, want["doctype"], rep_id)
                self.assertEqual(low(r.role for r in rep.roles), low(want["roles"]), rep_id)
            for wh in exp["warehouses"]:
                rows = f.get_all("Warehouse", filters={"warehouse_name": wh}, fields=["name", "disabled"])
                self.assertEqual([int(r.disabled) for r in rows], [0], wh)
            sys_settings = f.get_doc("System Settings")
            self.assertEqual(
                (sys_settings.language, sys_settings.country, sys_settings.time_zone),
                ("ar", "Saudi Arabia", "Asia/Riyadh"),
            )

    def test_04b_engine_records_carry_adapter_owned_names(self) -> None:
        """SEC-022 (was BPL-027 finding 1): Blueprint role 'auditor' must become the managed 'bp-auditor', never the
        built-in 'Auditor', and state 'approved' 'bp-approved', never the built-in 'Approved' (ADR-0051). Fails only
        on a name that resolves to another record; existence of the records is checked in test_04."""
        self.need("applied")
        with site_db() as f:
            self.assertEqual(name_clashes(f, self.expected), [])

    def test_05_readback_entities_and_fields(self) -> None:
        """BPL-031 (was BPL-027 finding 2): every Blueprint entity is on the engine under the document type the
        mapping contract names (an entity without a mapping is an adapter-owned custom type), every Blueprint field
        is a native or custom field on it, and the adapter made no custom twin of a built-in type. Expected values
        come from contracts/examples/engine-mapping-*.json, not from the adapter's mapper. Fails only on a gap.
        BPL-033 (Q-968): each of the six document types whose list the mapping names holds it on the engine as a Table
        field `items` of the named line type (``ENGINE_LINE_LISTS``, written out), as `CONTRACT_CHILD_LISTS` says."""
        self.need("applied")
        with site_db() as f:
            self.assertEqual(entity_gaps(f, self.expected), {"missing": [], "duplicates": []})
            # BPL-033 (Q-968): each of the six document types holds its line list as a Table of the named line type.
            lists = {}
            for doctype, (field, _) in ENGINE_LINE_LISTS.items():
                df = f.get_meta(doctype).get_field(field)
                lists[doctype] = (field, getattr(df, "fieldtype", None), getattr(df, "options", None))
        self.assertEqual(lists, {dt: (fld, "Table", line) for dt, (fld, line) in ENGINE_LINE_LISTS.items()})
        self.assertEqual({entity_to_doctype(p): (fld, entity_to_doctype(c)) for (p, _), (c, fld) in CONTRACT_CHILD_LISTS.items()},
                         ENGINE_LINE_LISTS)

    def test_06_readback_role_permissions(self) -> None:
        """BPL-032 (was BPL-027 finding 3): every grant the ADR-0051 table derives from the Blueprint is a rule on the
        managed role, nothing more, and hidden fields sit on levels the hiding role cannot read. Fails only on a
        missing, extra or mis-levelled managed rule."""
        self.need("applied")
        with site_db() as f:
            self.assertEqual(grant_gaps(f, self.bp), {"missing": [], "extra": [], "levels": []})

    def test_07_reapply_is_a_noop(self) -> None:
        self.need("applied")
        before = fingerprint()
        inp = {
            "idempotencyKey": "idemp_bpl027_apply_v1",
            "artifact": self.art,
            "planToken": self.state["plan"]["planToken"],
            "approvals": {"changeApproved": "01J00000000000000000000010", "gateApproved": "01J00000000000000000000011",
                          "teamReviewed": "01J00000000000000000000012"},
        }
        replay = self.call("apply", inp)
        self.assertEqual(replay["result"]["operationId"], self.state["applied"]["operationId"], replay)
        # A restarted adapter (empty local store) hydrates from the site and reports already_applied.
        fresh = new_adapter(os.path.join(self.tmp.name, "restarted.sqlite"))
        again = self.call("apply", {**inp, "idempotencyKey": "idemp_bpl027_apply_v1_again"}, adapter=fresh)
        self.assertEqual(again["result"]["status"], "already_applied", again)
        self.assertEqual(again["result"]["exportHash"], self.state["applied"]["exportHash"])
        self.assertEqual(fingerprint(), before, "re-apply changed the site")

    def test_08_incremental_change_rolls_back_to_prior_state(self) -> None:
        self.need("applied")
        v1_rev = self.art["blueprint"]["target"]
        v2_rev = {"hash": "sha256:" + "2" * 64, "revision": v1_rev["revision"] + 1}
        field = {"id": "delivery_notes", "type": "string", "labels": {"en": "Delivery notes", "ar": "ملاحظات التسليم"}}
        subject = {"kind": "field", "id": "delivery_notes", "parents": [{"kind": "entity", "id": "customer"}]}
        pointer = "/entities/customer/fields/delivery_notes"

        def art(kind, base, target, step_kind, phase, impact, ddl, check, inverse=None):
            step = {"seq": 1, "phase": phase, "kind": step_kind, "subject": subject, "pointer": pointer, "impact": impact,
                    "ddlImpact": ddl, "reversible": True, "params": {"definition": field}, "sourceOps": [pointer]}
            counts = dict.fromkeys(("cosmetic", "config", "data_shape", "destructive", "compliance", "access", "branding"), 0)
            counts[impact] = 1
            return seal({
                "artifactSchema": "0.1.0", "kind": kind, "compiler": self.art["compiler"],
                "blueprint": {"id": self.art["blueprint"]["id"], "base": base, "target": target, "diffHash": "sha256:" + "3" * 64},
                "engineTarget": self.art["engineTarget"], "components": self.art["components"], "steps": [step],
                "skippedOps": [], "postConditions": [{"id": "pc_001", "check": check, "pointer": pointer}],
                "risk": {"counts": counts, "total": 1, "maxImpact": impact, "needsDdlPlanGate": ddl != "none",
                         "touchesCompliance": False, "touchesAccess": False, "touchesLedgerOrTax": False,
                         "requiresTeamReview": False, "irreversibleSteps": 0},
                "inverse": inverse,
            })

        inverse = art("inverse", v2_rev, v1_rev, "field.quarantine", 15, "destructive", "none", "quarantined")
        fwd = art("forward", v1_rev, v2_rev, "field.add", 5, "data_shape", "additive", "exists", inverse)
        plan = self.plan(fwd)
        self.assertEqual(plan["verdict"], "auto_approved", plan)
        res = self.call("apply", {"idempotencyKey": "idemp_bpl027_apply_v2", "artifact": fwd,
                                  "planToken": plan["planToken"], "approvals": {"changeApproved": "01J00000000000000000000020"}})
        self.assertEqual(res["result"]["status"], "applied", res)
        with site_db() as f:
            cf = f.db.get_value("Custom Field", {"dt": "Customer", "fieldname": "custom_delivery_notes"}, "name")
            self.assertTrue(cf, "custom field not created")
            self.assertIn("custom_delivery_notes", f.db.get_table_columns("Customer"))
            self.assertFalse(f.get_meta("Customer").get_field("custom_delivery_notes").hidden)
        rb = self.call("rollback", {"idempotencyKey": "idemp_bpl027_rollback_v2", "forwardArtifact": fwd,
                                    "reason": "owner_request", "approvals": {"rollbackApproved": "01J00000000000000000000060"}})
        self.assertEqual(rb["result"]["status"], "applied", rb)
        self.assertEqual(rb["result"]["exportHash"], self.state["applied"]["exportHash"])
        self.assertEqual(rb["result"]["site"]["applied"], {"artifactId": self.art["artifactId"], "revision": v1_rev})
        with site_db() as f:
            meta_field = f.get_meta("Customer").get_field("custom_delivery_notes")
            self.assertTrue(meta_field.hidden, "rolled-back field still visible")
            self.assertFalse(meta_field.reqd)
            self.assertIn("custom_delivery_notes", f.db.get_table_columns("Customer"))  # soft quarantine keeps data

    # ------------------------------------------------------------------ BPL-027 c245: a failed apply, the owner's diff, a report
    FWD_APPROVALS = {"changeApproved": "01J00000000000000000000010", "gateApproved": "01J00000000000000000000011",
                     "teamReviewed": "01J00000000000000000000012"}
    BACK_APPROVALS = {"rollbackApproved": "01J00000000000000000000060", "gateApproved": "01J00000000000000000000061"}

    def _field_adds(self, fields: list[tuple[str, str]], rev_digit: str) -> dict:
        """A hand-built forward artifact from the applied v1 (like test_08) adding each (entity, field) as a text field, with
        its inverse quarantining them in reverse order."""
        v1_rev = self.art["blueprint"]["target"]
        v2_rev = {"hash": "sha256:" + rev_digit * 64, "revision": v1_rev["revision"] + 1}

        def step(seq, ent, fid, kind, phase, impact, ddl):
            pointer = f"/entities/{ent}/fields/{fid}"
            return {"seq": seq, "phase": phase, "kind": kind, "pointer": pointer, "impact": impact, "ddlImpact": ddl,
                    "subject": {"kind": "field", "id": fid, "parents": [{"kind": "entity", "id": ent}]}, "reversible": True,
                    "params": {"definition": {"id": fid, "type": "string", "labels": {"en": fid, "ar": "حقل تجريبي"}}},
                    "sourceOps": [pointer]}

        def art(kind, base, target, steps, check, inverse=None):
            impact = steps[0]["impact"]
            counts = dict.fromkeys(("cosmetic", "config", "data_shape", "destructive", "compliance", "access", "branding"), 0)
            counts[impact] = len(steps)
            return seal({
                "artifactSchema": "0.1.0", "kind": kind, "compiler": self.art["compiler"],
                "blueprint": {"id": self.art["blueprint"]["id"], "base": base, "target": target, "diffHash": "sha256:" + "3" * 64},
                "engineTarget": self.art["engineTarget"], "components": self.art["components"], "steps": steps,
                "skippedOps": [], "postConditions": [{"id": f"pc_{i:03d}", "check": check, "pointer": s["pointer"]}
                                                     for i, s in enumerate(steps, 1)],
                "risk": {"counts": counts, "total": len(steps), "maxImpact": impact, "needsDdlPlanGate": False,
                         "touchesCompliance": False, "touchesAccess": False, "touchesLedgerOrTax": False,
                         "requiresTeamReview": False, "irreversibleSteps": 0},
                "inverse": inverse,
            })

        back = [step(i, e, fid, "field.quarantine", 15, "destructive", "none") for i, (e, fid) in enumerate(reversed(fields), 1)]
        fwd = [step(i, e, fid, "field.add", 5, "data_shape", "additive") for i, (e, fid) in enumerate(fields, 1)]
        return art("forward", v1_rev, v2_rev, fwd, "exists", art("inverse", v2_rev, v1_rev, back, "quarantined"))

    def _run(self, art: dict, key: str, approvals: dict | None = None) -> dict:
        plan = self.plan(art)
        self.assertIn(plan["verdict"], ("auto_approved", "needs_gate_approval"), plan)
        res = self.call("apply", {"idempotencyKey": key, "artifact": art, "planToken": plan["planToken"],
                                  "approvals": approvals or self.FWD_APPROVALS})
        self.assertTrue(res["ok"], res)
        return res["result"]

    def _rollback(self, fwd: dict, key: str) -> dict:
        rb = self.call("rollback", {"idempotencyKey": key, "forwardArtifact": fwd, "reason": "owner_request",
                                    "approvals": self.BACK_APPROVALS})
        self.assertTrue(rb["ok"], rb)
        self.assertEqual(rb["result"]["status"], "applied", rb)
        self.assertEqual(rb["result"]["exportHash"], self.state["applied"]["exportHash"], "rollback did not reach v1")
        return rb["result"]

    def test_09_engine_refuses_the_second_step_first_is_put_back_and_the_site_stays_usable(self) -> None:
        """Probe section 3, steps 1 to 4, with the engine's own refusal: a hand-made Supplier field whose default is not
        one of its choices (written straight to the table, as a migration that skips the check would) makes the engine
        refuse every new Supplier field at its own validation (frappe CustomField.on_update, validate_fields_for_doctype),
        after the row insert and before any DDL (the error is `engine_unavailable`, not our DDL gate's `plan_rejected`). Step 1 (Customer) applied, step 2 (Supplier) refused: the guarded writer
        rolls the row back and verifies the baseline (ABSENT_ABSENT_BASELINE_VERIFIED, BPL-033 slice 1), so the apply
        compensates step 1. The site is ready, the export hash and the engine rows are as before apart from the hidden
        field step 1 left (quarantine, as test_08), and once the hand field is fixed a new change applies and rolls back.
        What proves that the engine itself refused: the error code here is only the generic `engine_unavailable`; the proof
        is the engine's own message in the kept traceback of the run log, and the counterfactual that the same kind of
        field applies on Supplier once the hand field is deleted. The last rollback is read back on the engine."""
        self.need("applied")
        hand = "Supplier-custom_hand_stage"
        with site_db() as f:
            doc = f.get_doc({"doctype": "Custom Field", "dt": "Supplier", "fieldname": "custom_hand_stage", "label": "Hand stage",
                             "fieldtype": "Select", "options": "open\nwon", "default": "lead"})
            doc.set_new_name()
            doc.db_insert()  # no validation: the hand-made state the engine itself then refuses to save past
            f.db.commit()
            # with its column as the engine would define it, so the DDL plan of the next Supplier field is that field alone
            # and passes our gate (without it the gate refuses first, storage_not_additive: our refusal, not the engine's)
            f.db.sql_ddl("alter table `tabSupplier` add column `custom_hand_stage` varchar(140) default 'lead'")
            f.clear_cache(doctype="Supplier")
            self.assertEqual(doc.name, hand)
        before, hash_before = engine_rows(), self.state["applied"]["exportHash"]
        fwd = self._field_adds([("customer", "fail_a"), ("supplier", "fail_b")], "4")
        out = self._run(fwd, "idemp_bpl027_c245_fail_native")
        self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
        self.assertEqual([s["status"] for s in out["steps"]], ["compensated", "failed"], out)
        self.assertEqual(out["error"]["code"], "engine_unavailable", out)
        self.assertEqual(out["exportHash"], hash_before)
        changed = rows_changed(before, engine_rows())
        self.assertEqual((changed["removed"], changed["changed"]), ([], []), changed)
        self.assertTrue(changed["added"] and all(k[0] in ("Custom Field", "Property Setter") and k[1].startswith("Customer-custom_fail_a")
                                                 for k in changed["added"]), changed)
        with site_db() as f:
            self.assertTrue(f.get_meta("Customer").get_field("custom_fail_a").hidden, "step 1 was not put back")
            self.assertTrue(column_on_engine(f, "Customer", "custom_fail_a"))  # soft quarantine keeps the column
            self.assertFalse(f.db.exists("Custom Field", "Supplier-custom_fail_b"))
            self.assertFalse(column_on_engine(f, "Supplier", "custom_fail_b"))
            # the owner fixes the hand field; the next change applies on the same type and rolls back to v1
            f.db.delete("Custom Field", {"name": hand})
            f.db.commit()
            f.clear_cache(doctype="Supplier")
        good = self._field_adds([("supplier", "fail_c")], "5")
        before_good = engine_rows()
        out = self._run(good, "idemp_bpl027_c245_after_fail")
        self.assertEqual((out["status"], out["site"]["state"]), ("applied", "ready"), out)
        with site_db() as f:
            self.assertTrue(column_on_engine(f, "Supplier", "custom_fail_c"))
        self._rollback(good, "idemp_bpl027_c245_after_fail_back")
        # #977 round 1 (Low 2): the way back read on the engine. A field add goes back by soft quarantine (test_08): the
        # field and its column stay, hidden; no other row of `engine_rows()` moved.
        changed = rows_changed(before_good, engine_rows())
        self.assertEqual((changed["removed"], changed["changed"]), ([], []), changed)
        self.assertTrue(changed["added"] and all(k[1].startswith("Supplier-custom_fail_c") for k in changed["added"]), changed)
        with site_db() as f:
            self.assertTrue(f.get_meta("Supplier").get_field("custom_fail_c").hidden, "the rollback did not hide the field")
            self.assertTrue(column_on_engine(f, "Supplier", "custom_fail_c"))

    def test_09b_a_refusal_injected_at_the_engine_insert_call_compensates_the_same_way(self) -> None:
        """Probe section 3 as written: the engine's own `get_doc` (the real one, in this process) raises for the second
        Custom Field before its row is written. Injected, so this proves the adapter's handling of a refusal at that call,
        not an engine rule; test_09 is the engine's own refusal. Not exercised here: the guarded writer's rollback of a
        written row (the raise comes before the row exists) and a later apply on the same type (none is run)."""
        self.need("applied")
        import frappe  # type: ignore[import-not-found]

        target = ("Customer", _sanitize_custom_fieldname("fail_e"))
        real, fired = frappe.get_doc, []

        def get_doc(*args, **kwargs):
            payload = args[0] if args else None
            if isinstance(payload, dict) and payload.get("doctype") == "Custom Field" and (payload.get("dt"), payload.get("fieldname")) == target:
                fired.append(target)
                raise RuntimeError("injected engine refusal")
            return real(*args, **kwargs)

        before, hash_before = engine_rows(), self.state["applied"]["exportHash"]
        fwd = self._field_adds([("customer", "fail_d"), ("customer", "fail_e")], "6")
        with mock.patch.object(frappe, "get_doc", get_doc):
            out = self._run(fwd, "idemp_bpl027_c245_fail_injected")
        self.assertEqual(fired, [target], "the refusal did not fire exactly once")
        self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
        self.assertEqual(out["exportHash"], hash_before)
        changed = rows_changed(before, engine_rows())
        self.assertEqual((changed["removed"], changed["changed"]), ([], []), changed)
        self.assertTrue(changed["added"] and all(k[1].startswith("Customer-custom_fail_d") for k in changed["added"]), changed)
        with site_db() as f:
            self.assertTrue(f.get_meta("Customer").get_field("custom_fail_d").hidden)
            self.assertFalse(f.db.exists("Custom Field", "Customer-custom_fail_e"))
            self.assertFalse(column_on_engine(f, "Customer", "custom_fail_e"))

    def test_10_the_owner_sees_the_change_the_blueprint_diff_names_and_the_engine_rows_differ_by_it(self) -> None:
        """Owner diff on the bench: a compiled second revision (customer.city becomes required). The preview's `delta`,
        the Blueprint diff (services/blueprint/diff) and the compiled steps name the same change. These three are not
        independent of each other: the delta restates the artifact's steps, which the compiler builds with the same diff
        code, and `exportHash` and `predictedExportHash` both come from the adapter's own record. The independent proof is
        on the engine: `engine_rows()` (Custom Field, Property Setter, Report, the reports' Has Role and Custom DocPerm rows,
        without times, owner, modified_by, idx and tags) differ by the one new property setter, the field reads
        `reqd == 1`, and after the compiled inverse those rows are as before."""
        self.need("applied")
        from bpdiff import diff as blueprint_diff  # type: ignore[import-not-found]  # on the path via _import_compiler

        v2 = next_revision(self.bp)
        next(f for e in v2["entities"] if e["id"] == "customer" for f in e["fields"] if f["id"] == "city")["required"] = True
        fwd = compile_revision(v2, self.bp)
        self.assertEqual(fwd["blueprint"]["base"], self.art["blueprint"]["target"])
        ops = blueprint_diff(self.bp, v2)["ops"]
        self.assertEqual([(o["op"], o["code"], o["pointer"]) for o in ops],
                         [("add", "BPD-FIELD-REQUIRED-CHANGED", "/entities/customer/fields/city/required"),
                          ("replace", "BPD-META-CHANGED", "/meta/revision")])
        self.assertEqual(fwd["skippedOps"], [{"pointer": "/meta/revision", "reason": "meta"}])  # no step for the revision
        self.assertEqual([(s["kind"], s["pointer"], s["sourceOps"]) for s in fwd["steps"]],
                         [("field.set_property", "/entities/customer/fields/city", ["/entities/customer/fields/city/required"])])
        preview = self.call("preview", {"artifact": fwd})
        self.assertTrue(preview["ok"], preview)
        delta = preview["result"]["delta"]
        self.assertEqual(delta, [{"change": "replace", "pointer": "/entities/customer/fields/city", "property": "/required"}])
        self.assertEqual([r["pointer"] + r["property"] for r in delta], [o["pointer"] for o in ops if o["subject"]["kind"] != "meta"])
        before = engine_rows()
        out = self._run(fwd, "idemp_bpl027_c245_owner_diff", self.FWD_APPROVALS)
        self.assertEqual((out["status"], out["site"]["state"]), ("applied", "ready"), out)
        self.assertEqual(out["exportHash"], preview["result"]["predictedExportHash"])
        after = engine_rows()
        changed = rows_changed(before, after)
        self.assertEqual(changed, {"added": [("Property Setter", "Customer-custom_city-reqd")], "removed": [], "changed": []})
        setter = dict(after[("Property Setter", "Customer-custom_city-reqd")])
        self.assertEqual((setter["doc_type"], setter["field_name"], setter["property"], setter["value"]), ("Customer", "custom_city", "reqd", "1"))
        with site_db() as f:
            self.assertEqual(int(f.get_meta("Customer").get_field("custom_city").reqd), 1)
        self._rollback(fwd, "idemp_bpl027_c245_owner_diff_back")
        self.assertEqual(engine_rows(), before, "the compiled inverse left the engine different from v1")

    def test_11_a_report_made_by_hand_is_refused_and_left_as_it_was(self) -> None:
        """A compiled revision that adds a report under an id the engine already holds as a report this adapter did not
        make (in another module, or in ours with no deployment of ours) is refused before any write; the hand report keeps
        every value, `modified` and its roles included."""
        self.need("applied")
        for rid, module in (("hand_margin", "Selling"), ("hand_margin_ce", "Change Engine")):
            with self.subTest(module=module):
                with site_db() as f:
                    f.get_doc({"doctype": "Report", "report_name": rid, "ref_doctype": "Sales Invoice", "report_type": "Report Builder",
                               "is_standard": "No", "module": module, "roles": [{"role": "Accounts User"}]}).insert(ignore_permissions=True)
                    f.db.commit()
                    held = f.get_doc("Report", rid).as_dict()
                before = engine_rows()
                v4 = next_revision(self.bp)
                v4["reports"].append({**copy.deepcopy(next(r for r in v4["reports"] if r["id"] == "receivables_aging")), "id": rid})
                fwd = compile_revision(v4, self.bp)
                self.assertEqual([(s["kind"], s["pointer"]) for s in fwd["steps"]], [("report.upsert", f"/reports/{rid}")])
                # BPL-033 slice B: refused at plan now (it was refused at the write, then compensated)
                plan = self.plan(fwd)
                blocked = [(s["seq"], s.get("reasonCode")) for s in plan["steps"] if s["disposition"] == "blocked"]
                self.assertEqual((plan["verdict"], blocked), ("rejected", [(1, "protected_subject")]), plan)
                res = self.call("apply", {"idempotencyKey": f"idemp_bpl027_c245_hand_report_{rid}", "artifact": fwd,
                                          "planToken": plan["planToken"], "approvals": self.FWD_APPROVALS})
                self.assertTrue(res["ok"], res)
                out = res["result"]
                self.assertEqual((out["status"], out["site"]["state"]), ("rejected", "ready"), out)
                self.assertEqual((out["error"]["code"], out["error"].get("details")), ("plan_rejected", {"stepSeq": 1, "reasonCode": "protected_subject"}), out)
                self.assertEqual(engine_rows(), before, "a refused report changed the engine")
                with site_db() as f:
                    self.assertEqual(f.get_doc("Report", rid).as_dict(), held)

    def test_12_an_update_of_our_report_by_a_second_revision_applies_and_reads_back(self) -> None:
        """Slice 4's report compare on the real engine: the report row read at the start and read again under a lock just
        before the write must compare equal, or every update of an existing report is refused (`report_changed`). Both raw
        reads are printed, so a refusal names its values in the same run. Last in the class: a failed update can leave the
        site held for recovery."""
        self.need("applied")
        rid = "receivables_aging"
        with site_db() as f:
            first = f.get_doc("Report", rid).as_dict()["modified"]
            locked = f.db.get_value("Report", rid, ["name", "modified"], for_update=True)[1]
            f.db.rollback()
        reads = f"as_dict modified={first!r} ({type(first).__name__}); for_update modified={locked!r} ({type(locked).__name__})"
        print(f"BPL-027 c245 report compare: {reads}")
        v3 = next_revision(self.bp)
        rep = next(r for r in v3["reports"] if r["id"] == rid)
        rep["visibleToRoles"] = [r for r in rep["visibleToRoles"] if r != "auditor"]
        fwd = compile_revision(v3, self.bp)
        self.assertEqual([(s["kind"], s["pointer"]) for s in fwd["steps"]], [("report.upsert", f"/reports/{rid}")])
        before = engine_rows()
        out = self._run(fwd, "idemp_bpl027_c245_report_update", self.FWD_APPROVALS)
        self.assertEqual((out["status"], out["site"]["state"]), ("applied", "ready"), {"out": out, "reads": reads})
        want = sorted(engine_role_name(r) for r in rep["visibleToRoles"])
        with site_db() as f:
            self.assertEqual(sorted(r.role for r in f.get_doc("Report", rid).roles), want)
        changed = rows_changed(before, engine_rows())
        self.assertEqual(changed["added"], [])
        self.assertEqual(changed["removed"], [("Has Role", "Report", rid, engine_role_name("auditor"))])
        self.assertTrue(all(k == ("Report", rid) for k in changed["changed"]), changed)
        self._rollback(fwd, "idemp_bpl027_c245_report_update_back")
        with site_db() as f:
            self.assertEqual(sorted(r.role for r in f.get_doc("Report", rid).roles), self.expected["reports"][rid]["roles"])
        self.assertEqual(engine_rows(), before, "the way back left the engine rows different")  # #977 round 1 (Low 2)

    def test_09_an_existing_report_is_changed_and_put_back(self) -> None:
        """BPL-033 slice 3 fix round 2 (Eldon's change 1 on #953): a change of an existing report keeps the old report in
        its audit row, whose `creation` and `modified` the engine returns as datetimes; before the fix that row could not
        be stored after the report was written (`recovery_required`). The change applies, and its rollback (a change of
        an existing report too) puts the report back as it was: type, columns, readers and state."""
        self.need("applied")
        v1_rev = self.art["blueprint"]["target"]  # test_08 rolled the site back to v1
        v3_rev = {"hash": "sha256:" + "4" * 64, "revision": v1_rev["revision"] + 1}
        fwd, _, _ = report_change_artifacts(self.art, v1_rev, v3_rev)

        def row() -> tuple:
            with site_db() as f:
                rep = f.get_doc("Report", "my_orders")
                return rep.ref_doctype, json.loads(rep.json), sorted(r.role for r in rep.roles), int(rep.disabled)

        before = row()
        plan = self.plan(fwd)
        self.assertEqual(plan["verdict"], "auto_approved", plan)
        res = self.call("apply", {"idempotencyKey": "idemp_bpl027_apply_v3", "artifact": fwd,
                                  "planToken": plan["planToken"], "approvals": {"changeApproved": "01J00000000000000000000030"}})
        self.assertEqual(res["result"]["status"], "applied", res)
        changed = row()
        self.assertNotEqual(changed[1]["columns"], before[1]["columns"], "the column changed")
        self.assertEqual((changed[0], changed[2], changed[3]), (before[0], before[2], before[3]))
        rb = self.call("rollback", {"idempotencyKey": "idemp_bpl027_rollback_v3", "forwardArtifact": fwd,
                                    "reason": "owner_request", "approvals": {"rollbackApproved": "01J00000000000000000000061"}})
        self.assertEqual(rb["result"]["status"], "applied", rb)
        self.assertEqual(rb["result"]["exportHash"], self.state["applied"]["exportHash"])
        self.assertEqual(row(), before)

    # BPL-033 slice 5 A, then #979 M3: our update of an existing report and the revert endpoint
    # (`revert_configuration_change`), which now refuses it (`adapter_rollback_only`). Run after test_12, which leaves
    # receivables_aging at v1.
    REPORT = "receivables_aging"

    @staticmethod
    def _report_deployments(rid: str) -> dict:
        """Every report deployment's status whose outcome names `rid`, read from the audit table on the engine."""
        with site_db() as f:
            rows = f.db.sql("select deployment_id, status, outcome_json from `tabChange Engine Audit` where deployment_id like %s",
                            ("dep\\_rep\\_%",))
        out = {}
        for dep, status, outcome in rows:
            stored = json.loads(outcome or "null")
            if isinstance(stored, dict) and stored.get("report_name") == rid:
                out[dep] = status
        return out

    def _forward_report(self, bp: dict, base: dict, drop: list[str], key: str) -> tuple[dict, str]:
        """A compiled revision of `bp` from `base` without the readers in `drop`, applied through the adapter; returns the
        artifact and the id of the one new report deployment it recorded (APPLIED)."""
        rid = self.REPORT
        rep = next(r for r in bp["reports"] if r["id"] == rid)
        rep["visibleToRoles"] = [r for r in rep["visibleToRoles"] if r not in drop]
        fwd = compile_revision(bp, base)
        self.assertEqual([(s["kind"], s["pointer"]) for s in fwd["steps"]], [("report.upsert", f"/reports/{rid}")])
        known = self._report_deployments(rid)
        out = self._run(fwd, key, self.FWD_APPROVALS)
        self.assertEqual((out["status"], out["site"]["state"]), ("applied", "ready"), out)
        new = {d: s for d, s in self._report_deployments(rid).items() if d not in known}
        self.assertEqual(list(new.values()), ["APPLIED"], new)
        return fwd, next(iter(new))

    @staticmethod
    def _endpoint_revert(dep_id: str) -> dict:
        """The revert endpoint as a desk caller runs it: on the site, as a user with the System Manager role."""
        from change_engine.api.endpoints import revert_configuration_change

        with site_db() as f:
            f.set_user("Administrator")
            return revert_configuration_change(dep_id)

    def _report_row(self) -> tuple:
        with site_db() as f:
            rep = f.get_doc("Report", self.REPORT)
            return rep.ref_doctype, json.loads(rep.json), sorted(r.role for r in rep.roles), int(rep.disabled)

    def _assert_refused(self, dep_id: str, code: str) -> None:
        rows = engine_rows()
        out = self._endpoint_revert(dep_id)
        self.assertEqual((out["status"], out.get("reason_code")), ("REJECTED", code), out)
        self.assertEqual(engine_rows(), rows, "a refused revert changed the engine")
        self.assertEqual(self._report_deployments(self.REPORT)[dep_id], "APPLIED", "a refused revert left a hold")

    def test_13_our_update_of_an_existing_report_is_refused_by_the_revert_endpoint_and_goes_back_by_our_rollback(self) -> None:
        """#979 M3 (Eldon, 2026-12-24, option 1): a report change the adapter made is taken back only by the adapter's own
        rollback, which asks for approval. The revert endpoint refuses it before any hold (`adapter_rollback_only`): the
        engine keeps every row and the deployment stays APPLIED. The adapter's rollback then brings the report back to v1.
        (Until this slice the endpoint took back this adapter's change; its revert of a report the direct endpoint made
        is run by test_15b, #1042 round 1.)"""
        self.need("applied")
        before, v1 = engine_rows(), self._report_row()
        fwd, dep = self._forward_report(next_revision(self.bp), self.bp, ["auditor"], "idemp_bpl033_c252_sa_one")
        self.assertNotEqual(self._report_row(), v1)
        self._assert_refused(dep, "adapter_rollback_only")
        self._rollback(fwd, "idemp_bpl033_c252_sa_one_back")
        self.assertEqual((self._report_row(), engine_rows()), (v1, before))

    def test_14_two_updates_of_one_report_in_a_row_are_both_refused_by_the_revert_endpoint(self) -> None:
        """Two forward changes of one report in a row (auditor, then accountant taken off its readers): the revert endpoint
        refuses both, the older and the newer, with the same code and no change on the engine (#979 M3). The adapter's own
        way back, newest first, brings the report and its record to v1."""
        self.need("applied")
        before, v1 = engine_rows(), self._report_row()
        bp_a = next_revision(self.bp)
        fwd_a, dep_a = self._forward_report(bp_a, self.bp, ["auditor"], "idemp_bpl033_c252_sa_two_a")
        fwd_b, dep_b = self._forward_report(next_revision(bp_a), bp_a, ["auditor", "accountant"], "idemp_bpl033_c252_sa_two_b")
        for dep in (dep_a, dep_b):
            self._assert_refused(dep, "adapter_rollback_only")
        rb = self.call("rollback", {"idempotencyKey": "idemp_bpl033_c252_sa_two_b_back", "forwardArtifact": fwd_b,
                                    "reason": "owner_request", "approvals": self.BACK_APPROVALS})
        self.assertEqual(rb["result"]["status"], "applied", rb)
        self._rollback(fwd_a, "idemp_bpl033_c252_sa_two_a_back")
        self.assertEqual((self._report_row(), engine_rows()), (v1, before))

    def test_15_a_report_a_person_changed_after_our_write_is_refused_by_the_revert_endpoint_and_left_as_it_was(self) -> None:
        """A person adds a reader to our report after our update. The revert endpoint refuses before any write
        (`adapter_rollback_only`, #979 M3, checked before the report is read): the report keeps every value (`modified`
        and readers included) and the deployment stays APPLIED, with no hold. Once the person takes the hand change back,
        the adapter's own rollback brings v1 back."""
        self.need("applied")
        before = engine_rows()
        fwd, dep = self._forward_report(next_revision(self.bp), self.bp, ["auditor"], "idemp_bpl033_c252_sa_hand")
        with site_db() as f:
            rep = f.get_doc("Report", self.REPORT)
            rep.append("roles", {"role": "Sales User"})
            rep.save(ignore_permissions=True)
            f.db.commit()
            held = f.get_doc("Report", self.REPORT).as_dict()
        self._assert_refused(dep, "adapter_rollback_only")
        with site_db() as f:
            self.assertEqual(f.get_doc("Report", self.REPORT).as_dict(), held)
            rep = f.get_doc("Report", self.REPORT)
            rep.set("roles", [r for r in rep.roles if r.role != "Sales User"])
            rep.save(ignore_permissions=True)
            f.db.commit()
        self._rollback(fwd, "idemp_bpl033_c252_sa_hand_back")
        self.assertEqual(engine_rows(), before)

    # #1042 round 1 (Medium 2): the direct report endpoint on the real engine, with the site-mapped adapter. Its own report
    # on Sales Invoice (later tests use Customer); both reports are deleted at the end.
    DIRECT, HAND, NEW = "n1_direct_report", "n1_hand_report", "n1_direct_new_report"

    @staticmethod
    def _direct_status(dep_id: str) -> str | None:
        with site_db() as f:
            rows = f.db.sql("select status from `tabChange Engine Audit` where deployment_id = %s", (dep_id,))
        return rows[0][0] if rows else None

    @staticmethod
    def _direct_row(rid: str) -> tuple:
        with site_db() as f:
            rep = f.get_doc("Report", rid)
            return rep.ref_doctype, json.loads(rep.json), sorted(r.role for r in rep.roles), int(rep.disabled)

    @staticmethod
    def _direct(call: str, **kw) -> dict:
        """`apply_report_change` or `revert_configuration_change` as a desk caller runs them on the site (Administrator),
        with the adapter the runtime backend builds: mapped to this tenant id (`site_resolver`)."""
        from change_engine.api import endpoints

        with site_db() as f:
            f.set_user("Administrator")
            adapter = endpoints.FrappeDeploymentAdapter(site_resolver=FrappeSiteResolver(site_map={TENANT: BENCH_SITE}))
            if call == "revert":
                return endpoints.revert_configuration_change(kw.pop("dep"), adapter=adapter, **kw)
            return endpoints.apply_report_change(adapter=adapter, site_id=TENANT, **kw)

    def _direct_apply(self, roles: list[str], rid: str | None = None, doctype: str = "Sales Invoice") -> dict:
        return self._direct("apply", doctype=doctype, report_def={
            "report_name": rid or self.DIRECT, "ref_doctype": doctype, "columns": [{"fieldname": "name"}], "roles": roles})

    def test_15b_the_direct_endpoint_changes_and_reverts_its_own_report_and_refuses_what_it_did_not_make(self) -> None:
        """Its report is made, changed (the ownership read runs its SQL on the real audit table, and the locked re-read
        runs before the write) and the change reverted (`written_report`, under a row lock): the first version reads
        back. A change a person made after our write is refused by the revert (`report_changed`), the report kept as it
        is and the deployment left APPLIED. A report a person made in our module is refused (`report_not_ours`), and a
        call naming another record type for our report too (`report_other_record_type`); neither writes anything.
        #1042 round 2: the third change, after the revert put the first version back, compares the restored row with the
        first deployment's `written_report` (the engine's normalising); a direct change after the person's change is
        refused (`report_changed`); a new report made, undone (`REPORT_DISABLED`) and made again applies."""
        self.need("applied")
        started = time.perf_counter()
        try:
            first = self._direct_apply(["Accounts User"])
            self.assertEqual(first["status"], "APPLIED", first)
            v1 = self._direct_row(self.DIRECT)
            second = self._direct_apply(["Accounts User", "Accounts Manager"])
            self.assertEqual(second["status"], "APPLIED", second)
            self.assertEqual(self._direct_row(self.DIRECT)[2], ["Accounts Manager", "Accounts User"])
            rb = self._direct("revert", dep=second["deployment_id"])
            self.assertEqual((rb["status"], rb.get("disposition")), ("ROLLED_BACK", "PREVIOUS_REPORT_RESTORED"), rb)
            self.assertEqual((self._direct_row(self.DIRECT), self._direct_status(second["deployment_id"])),
                             (v1, "ROLLED_BACK"))

            third = self._direct_apply(["Accounts User", "Sales Manager"])
            self.assertEqual(third["status"], "APPLIED", third)
            with site_db() as f:
                rep = f.get_doc("Report", self.DIRECT)
                rep.append("roles", {"role": "Sales User"})
                rep.save(ignore_permissions=True)
                f.db.commit()
                held = f.get_doc("Report", self.DIRECT).as_dict()
            rows = engine_rows()
            refused = self._direct("revert", dep=third["deployment_id"])
            self.assertEqual((refused["status"], refused.get("reason_code")), ("REJECTED", "report_changed"), refused)
            with site_db() as f:
                self.assertEqual(f.get_doc("Report", self.DIRECT).as_dict(), held)
            self.assertEqual((engine_rows(), self._direct_status(third["deployment_id"])), (rows, "APPLIED"))
            changed = self._direct_apply(["Accounts User"])
            self.assertEqual((changed["status"], changed.get("reason_code")), ("REJECTED", "report_changed"), changed)
            with site_db() as f:
                self.assertEqual(f.get_doc("Report", self.DIRECT).as_dict(), held)
            self.assertEqual((engine_rows(), self._direct_status(changed["deployment_id"])), (rows, None))

            other = self._direct_apply(["Accounts User"], doctype="Customer")
            self.assertEqual((other["status"], other.get("reason_code")), ("REJECTED", "report_other_record_type"), other)
            self.assertEqual((engine_rows(), self._direct_status(other["deployment_id"])), (rows, None))
            with site_db() as f:
                f.get_doc({"doctype": "Report", "report_name": self.HAND, "ref_doctype": "Sales Invoice",
                           "report_type": "Report Builder", "is_standard": "No", "module": "Change Engine",
                           "roles": [{"role": "Accounts User"}]}).insert(ignore_permissions=True)
                f.db.commit()
                hand = f.get_doc("Report", self.HAND).as_dict()
            rows = engine_rows()
            not_ours = self._direct_apply(["Accounts Manager"], rid=self.HAND)
            self.assertEqual((not_ours["status"], not_ours.get("reason_code")), ("REJECTED", "report_not_ours"), not_ours)
            with site_db() as f:
                self.assertEqual(f.get_doc("Report", self.HAND).as_dict(), hand)
            self.assertEqual((engine_rows(), self._direct_status(not_ours["deployment_id"])), (rows, None))

            # ADR-0161: a new report on another type than the call, and the adapter's own report, are refused
            mismatch = self._direct("apply", doctype="Customer", report_def={
                "report_name": self.NEW, "ref_doctype": "Sales Invoice", "columns": [{"fieldname": "name"}],
                "roles": ["Accounts User"]})
            self.assertEqual(mismatch.get("reason_code"), "report_other_record_type", mismatch)
            with site_db() as f:
                adapters = f.get_doc("Report", "my_orders").as_dict()
            plan_only = self._direct_apply(["Accounts User"], rid="my_orders")
            self.assertEqual((plan_only["status"], plan_only.get("reason_code")), ("REJECTED", "report_plan_only"), plan_only)
            with site_db() as f:
                self.assertEqual((f.db.exists("Report", self.NEW), f.get_doc("Report", "my_orders").as_dict()),
                                 (None, adapters))
            self.assertEqual((engine_rows(), self._direct_status(plan_only["deployment_id"])), (rows, None))

            made = self._direct_apply(["Accounts User"], rid=self.NEW)
            self.assertEqual(made["status"], "APPLIED", made)
            undone = self._direct("revert", dep=made["deployment_id"])
            self.assertEqual((undone["status"], undone.get("disposition")), ("ROLLED_BACK", "REPORT_DISABLED"), undone)
            again = self._direct_apply(["Accounts Manager"], rid=self.NEW)
            self.assertEqual(again["status"], "APPLIED", again)
        finally:
            with site_db() as f:
                for rid in (self.DIRECT, self.HAND, self.NEW):
                    if f.db.exists("Report", rid):
                        f.delete_doc("Report", rid, force=True, ignore_permissions=True)
                f.db.commit()
            print(f"BPL-033 n1 test_15b took {time.perf_counter() - started:.1f} s")

    # ------------------------------------------------------------------ BPL-033 slice 5 B: the owner adds a field
    # A compiled field add is a `field.add` and the derived `field.reorder` of the entity's list (contract 9.4), schema
    # 0.3.0 at contract 0.3.0 (the adapter lists 0.1 and 0.3; a 0.2.0 artifact is refused by design). The reorder writes
    # the type's whole field order as the engine's own type-level setter and moves only fields this adapter placed. Its
    # inverse gives the base revision's Blueprint order, not the engine's earlier order (v1's fields carry no
    # `insert_after`, so the engine sorts them its own way until the first reorder), and our setter row stays.
    def _field_revision(self, base: dict, fid: str, at: int) -> dict:
        bp = next_revision(base)
        cust = next(e for e in bp["entities"] if e["id"] == "customer")
        cust["fields"].insert(at, {"id": fid, "type": "string", "labels": {"en": fid.replace("_", " ").title(), "ar": "حقل"}})
        return bp

    def _field_add(self, bp: dict, base: dict) -> dict:
        from change_engine.adapter.engine import ARTIFACT_SCHEMA_VERSIONS

        fwd = compile_revision(bp, base, list(ARTIFACT_SCHEMA_VERSIONS))
        self.assertEqual((fwd["artifactSchema"], [s["kind"] for s in fwd["steps"]], [s["kind"] for s in fwd["inverse"]["steps"]]),
                         ("0.3.0", ["field.add", "field.reorder"], ["field.reorder", "field.quarantine"]), fwd["steps"])
        return fwd

    def _apply3(self, art: dict, key: str) -> dict:
        res = self.adapter.call("plan", ctx("0.3.0"), {"artifact": art})
        self.assertTrue(res["ok"], res)
        plan = res["result"]
        self.assertEqual([s["disposition"] for s in plan["steps"]], ["ok"] * len(plan["steps"]), plan)
        out = self.adapter.call("apply", ctx("0.3.0"), {"idempotencyKey": key, "artifact": art, "planToken": plan["planToken"],
                                                         "approvals": self.FWD_APPROVALS})
        self.assertTrue(out["ok"], out)
        return out["result"]

    def _back3(self, fwd: dict, key: str) -> dict:
        rb = self.adapter.call("rollback", ctx("0.3.0"), {"idempotencyKey": key, "forwardArtifact": fwd,
                                                           "reason": "owner_request", "approvals": self.BACK_APPROVALS})
        self.assertTrue(rb["ok"], rb)
        self.assertEqual(rb["result"]["status"], "applied", rb)
        return rb["result"]

    @staticmethod
    def _customer(bp: dict) -> list[str]:
        return [f["id"] for f in next(e for e in bp["entities"] if e["id"] == "customer")["fields"]]

    @staticmethod
    def _engine_order() -> tuple[list[str], str | None, set[str], tuple]:
        """Read on the engine: Customer's field names in the order its form shows them, the type's field order setter
        (value), the hidden fields, and the setter row (name, value, modified, is_system_generated) or ()."""
        with site_db() as f:
            f.clear_cache(doctype="Customer")
            meta = f.get_meta("Customer")
            row = f.db.get_value("Property Setter", {"doc_type": "Customer", "property": "field_order"},
                                 ["name", "value", "modified", "is_system_generated"]) or ()
            return ([df.fieldname for df in meta.fields], row[1] if row else None,
                    {df.fieldname for df in meta.fields if int(df.hidden or 0)}, tuple(str(v) for v in row))

    def _assert_blueprint_order(self, keys: list[str]) -> None:
        names = self._engine_order()[0]
        # a key the engine holds as its own field (customer_name, customer_type, customer_group, disabled) binds to it;
        # every other key is our custom field. Each must be on the engine.
        want = [_sanitize_custom_fieldname(k) if _sanitize_custom_fieldname(k) in names else k for k in keys]
        self.assertTrue(set(want) <= set(names), (want, names))
        self.assertEqual([n for n in names if n in want], want, names)

    def test_16_a_compiled_field_add_in_the_middle_applies_reads_back_and_goes_back(self) -> None:
        """The owner adds `delivery_zone` after `customer_group`. Before: no field order setter, v1's fields not in
        Blueprint order on the engine (printed for the log). After the apply: the engine shows the v2 Blueprint order,
        the setter holds the whole order and our audit row stamps it. After the compiled inverse: the v1 Blueprint order,
        the field hidden (soft quarantine, as test_08), the adapter's record back at v1."""
        self.need("applied")
        names, held, _, _ = self._engine_order()
        print("BPL-033 5B v1 engine order of Customer:", names, "setter:", held)
        self.assertIsNone(held)
        v2 = self._field_revision(self.bp, "delivery_zone", 4)
        fwd = self._field_add(v2, self.bp)
        out = self._apply3(fwd, "idemp_bpl033_c253_sb_add")
        self.assertEqual((out["status"], out["site"]["state"]), ("applied", "ready"), out)
        self._assert_blueprint_order(self._customer(v2))
        names, held, hidden, _ = self._engine_order()
        self.assertEqual(json.loads(held), names)
        self.assertNotIn("custom_delivery_zone", hidden)
        with site_db() as f:
            stamps = [json.loads(o).get("value") for d, s, o in f.db.sql(
                "SELECT deployment_id, status, outcome_json FROM `tabChange Engine Audit` WHERE doctype = %s",
                ("Customer",)) if str(d).startswith("dep_fo_") and s == "APPLIED"]
        self.assertIn(held, stamps)
        back = self._back3(fwd, "idemp_bpl033_c253_sb_add_back")
        self.assertEqual(back["exportHash"], self.state["applied"]["exportHash"], "rollback did not reach v1")
        self._assert_blueprint_order(self._customer(self.bp))
        self.assertIn("custom_delivery_zone", self._engine_order()[2])

    def test_17_two_field_adds_in_a_row_go_back_newest_first_and_the_first_comes_back_again(self) -> None:
        self.need("applied")
        v2 = self._field_revision(self.bp, "zone_b", 1)
        v3 = self._field_revision(v2, "route_b", 7)
        fwd2, fwd3 = self._field_add(v2, self.bp), self._field_add(v3, v2)
        self.assertEqual(self._apply3(fwd2, "idemp_bpl033_c253_sb_two_a")["status"], "applied")
        self.assertEqual(self._apply3(fwd3, "idemp_bpl033_c253_sb_two_b")["status"], "applied")
        self._assert_blueprint_order(self._customer(v3))
        self._back3(fwd3, "idemp_bpl033_c253_sb_two_b_back")
        self._assert_blueprint_order(self._customer(v2))
        self.assertIn("custom_route_b", self._engine_order()[2])
        self._back3(fwd2, "idemp_bpl033_c253_sb_two_a_back")
        self._assert_blueprint_order(self._customer(self.bp))
        # the hidden field of ours comes back (restore), then its reorder
        self.assertEqual(self._apply3(fwd2, "idemp_bpl033_c253_sb_two_a_again")["status"], "applied")
        self._assert_blueprint_order(self._customer(v2))
        self.assertNotIn("custom_zone_b", self._engine_order()[2])
        self._back3(fwd2, "idemp_bpl033_c253_sb_two_a_again_back")
        self._assert_blueprint_order(self._customer(self.bp))

    def test_18_a_refused_field_order_write_puts_the_add_back_and_leaves_the_setter_as_it_was(self) -> None:
        """The second step is refused at the engine call that writes the setter (injected, as test_09b: this proves the
        adapter's handling of a refusal there, not an engine rule). The guarded writer reads the setter back unchanged,
        so the add is compensated (hidden), the site is ready, the record is v1 and the setter row is identical."""
        self.need("applied")
        from change_engine.adapter.frappe_backend import _FieldDeploymentAdapter

        before = self._engine_order()
        real, fired = _FieldDeploymentAdapter.apply_property_setter, []

        def refuse(dep, doctype, fieldname, property_name, value, property_type="Data"):
            if property_name == "field_order":
                fired.append(doctype)
                raise RuntimeError("injected engine refusal")
            return real(dep, doctype, fieldname, property_name, value, property_type)

        fwd = self._field_add(self._field_revision(self.bp, "fail_order", 2), self.bp)
        with mock.patch.object(_FieldDeploymentAdapter, "apply_property_setter", refuse):
            out = self._apply3(fwd, "idemp_bpl033_c253_sb_refused")
        self.assertEqual(fired, ["Customer"])
        self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
        self.assertEqual([s["status"] for s in out["steps"]], ["compensated", "failed"], out)
        self.assertEqual(out["exportHash"], self.state["applied"]["exportHash"])
        after = self._engine_order()
        self.assertEqual(after[3], before[3], "the setter row changed")
        self.assertIn("custom_fail_order", after[2])
        self.assertEqual([n for n in after[0] if n != "custom_fail_order"], before[0])

    def test_18b_a_hand_made_field_inserted_after_one_of_ours_stays_with_it_when_a_field_is_added(self) -> None:
        """After our writes a person adds `custom_hand_note` with the engine's own call, inserted after `custom_phone`
        (no field order row is written: the engine's custom field code never touches it). The next field add goes right
        after the phone in the Blueprint: only the new field moves, the note stays right after the phone and every other
        field keeps its place. The rollback hides the new field; the hand field is then deleted (the engine's own call)."""
        self.need("applied")
        with site_db() as f:
            f.get_doc({"doctype": "Custom Field", "dt": "Customer", "fieldname": "custom_hand_note", "label": "Hand note",
                       "fieldtype": "Data", "insert_after": "custom_phone"}).insert(ignore_permissions=True)
            f.db.commit()
        before = self._engine_order()
        self.assertEqual(before[0][before[0].index("custom_phone") + 1], "custom_hand_note", before[0])
        keys = self._customer(self.bp)
        v2 = self._field_revision(self.bp, "after_phone", keys.index("phone") + 1)
        fwd = self._field_add(v2, self.bp)
        self.assertEqual(self._apply3(fwd, "idemp_bpl033_c253_sb_hand_field")["status"], "applied")
        names = self._engine_order()[0]
        self._assert_blueprint_order(self._customer(v2))
        self.assertEqual(names[names.index("custom_phone") + 1], "custom_hand_note", names)
        self.assertEqual([n for n in names if n != "custom_after_phone"], before[0])
        self._back3(fwd, "idemp_bpl033_c253_sb_hand_field_back")
        self._assert_blueprint_order(keys)
        with site_db() as f:
            f.delete_doc("Custom Field", "Customer-custom_hand_note", ignore_permissions=True, force=True)
            f.db.commit()
            f.clear_cache(doctype="Customer")
            self.assertFalse(f.db.exists("Custom Field", "Customer-custom_hand_note"))

    def test_18c_two_fields_removed_and_one_added_in_one_change_go_back_with_compiled_lists(self) -> None:
        """#985 H1 on the engine. The compiler writes the fields a change adds, restores or removes at the end of the
        reorder's lists in two different orders (forward in list order, the inverse's `previousOrder` sorted). v2 adds
        `zone_c` and `area_c` (list order not sorted), v3 removes both and adds `route_c`; then v3 goes back (refused
        before the fix: our write left zone_c before area_c, the inverse lists area_c first), v2 goes back, v2 applies
        again (its `previousOrder` lists them sorted, our undo left them in list order) and goes back again."""
        self.need("applied")
        from change_engine.adapter.engine import ARTIFACT_SCHEMA_VERSIONS

        def revise(base: dict, edit) -> dict:
            bp = next_revision(base)
            edit(next(e for e in bp["entities"] if e["id"] == "customer")["fields"])
            return bp

        def new(fid: str) -> dict:
            return {"id": fid, "type": "string", "labels": {"en": fid.replace("_", " ").title(), "ar": "حقل"}}

        def two(fields: list) -> None:
            fields.insert(3, new("zone_c"))
            fields.insert(4, new("area_c"))

        def swap(fields: list) -> None:
            fields[:] = [x for x in fields if x["id"] not in ("zone_c", "area_c")]
            fields.insert(3, new("route_c"))

        v2 = revise(self.bp, two)
        v3 = revise(v2, swap)
        fwd2 = compile_revision(v2, self.bp, list(ARTIFACT_SCHEMA_VERSIONS))
        fwd3 = compile_revision(v3, v2, list(ARTIFACT_SCHEMA_VERSIONS))
        ro3 = [st["params"] for st in fwd3["steps"] + fwd3["inverse"]["steps"] if st["kind"] == "field.reorder"]
        self.assertEqual((ro3[0]["order"][-2:], ro3[1]["previousOrder"][-2:]), (["zone_c", "area_c"], ["area_c", "zone_c"]), ro3)
        self.assertEqual([st["kind"] for st in fwd3["steps"]], ["field.add", "field.reorder", "field.quarantine", "field.quarantine"])
        self.assertEqual(self._apply3(fwd2, "idemp_bpl033_c255_h1_v2")["status"], "applied")
        out = self._apply3(fwd3, "idemp_bpl033_c255_h1_v3")
        self.assertEqual((out["status"], out["site"]["state"]), ("applied", "ready"), out)
        self._assert_blueprint_order(self._customer(v3))
        self.assertTrue({"custom_zone_c", "custom_area_c"} <= self._engine_order()[2])
        self._back3(fwd3, "idemp_bpl033_c255_h1_v3_back")
        self._assert_blueprint_order(self._customer(v2))
        hidden = self._engine_order()[2]
        self.assertIn("custom_route_c", hidden)
        self.assertFalse({"custom_zone_c", "custom_area_c"} & hidden, hidden)
        self._back3(fwd2, "idemp_bpl033_c255_h1_v2_back")
        self._assert_blueprint_order(self._customer(self.bp))
        self.assertEqual(self._apply3(fwd2, "idemp_bpl033_c255_h1_v2_again")["status"], "applied")
        self._assert_blueprint_order(self._customer(v2))
        self.assertFalse({"custom_zone_c", "custom_area_c"} & self._engine_order()[2])
        back = self._back3(fwd2, "idemp_bpl033_c255_h1_v2_again_back")
        self.assertEqual(back["exportHash"], self.state["applied"]["exportHash"], "rollback did not reach v1")
        self._assert_blueprint_order(self._customer(self.bp))

    def test_18d_a_person_s_save_inside_the_field_order_write_ends_clean_with_no_hold(self) -> None:
        """#985 L2 on the engine. A person's form layout save (a second real session) commits after the guarded writer read
        its `target_before` and before the write's own locking read. The target read before the intent and the setter row
        read after the run differ: before the fix that alone held the type (`RECOVERY_REQUIRED`, no tool clears it).
        Now the write stops before writing: FAILED_CLEAN, the step is refused `definition_conflict`, the add is
        compensated, the site is ready, nothing is held and the person's order stays. Our last order is put back at the
        end (by hand, as the runbook's way out)."""
        self.need("applied")
        import frappe.database  # type: ignore[import-not-found]
        from change_engine.adapter.frappe_backend import _FieldDeploymentAdapter

        name = "Customer-main-field_order"
        ours = self._engine_order()[1]
        self.assertIsNotNone(ours)
        listed = json.loads(ours)
        i, j = listed.index("custom_vat_number"), listed.index("custom_phone")
        listed[i], listed[j] = listed[j], listed[i]
        person = json.dumps(listed)
        fwd = self._field_add(self._field_revision(self.bp, "race_d", 2), self.bp)
        real_apply, real_target = _FieldDeploymentAdapter.apply_property_setter, _FieldDeploymentAdapter.read_apply_target
        targets: list = []

        def target(dep, kind, doctype, name_, fieldname=None, property_name=None):
            out = real_target(dep, kind, doctype, name_, fieldname, property_name)
            if property_name == "field_order":
                targets.append(out)
            return out

        def a_person_saves_first(dep, doctype, fieldname, property_name, value, property_type="Data"):
            if property_name == "field_order":
                conf = dep._frappe.conf
                other = frappe.database.get_db(host=conf.db_host, port=conf.db_port, user=conf.db_user or conf.db_name,
                                               password=conf.db_password, cur_db_name=conf.db_name, socket=conf.db_socket)
                try:
                    other.sql("UPDATE `tabProperty Setter` SET value = %s, modified = NOW(6) WHERE name = %s", (person, name))
                    other.commit()
                finally:
                    other.close()
            return real_apply(dep, doctype, fieldname, property_name, value, property_type)

        def held_rows() -> set:
            with site_db() as f:
                return {(d, s) for d, s in f.db.sql("SELECT deployment_id, status FROM `tabChange Engine Audit` "
                                                    "WHERE doctype = %s", ("Customer",)) if s in ("RECOVERY_REQUIRED", "PREPARED")}

        held_before = held_rows()
        res = self.adapter.call("plan", ctx("0.3.0"), {"artifact": fwd})
        self.assertEqual([st["disposition"] for st in res["result"]["steps"]], ["ok", "ok"], res)
        try:
            with mock.patch.object(_FieldDeploymentAdapter, "apply_property_setter", a_person_saves_first), \
                    mock.patch.object(_FieldDeploymentAdapter, "read_apply_target", target):
                out = self.adapter.call("apply", ctx("0.3.0"), {"idempotencyKey": "idemp_bpl033_c255_l2", "artifact": fwd,
                                                                 "planToken": res["result"]["planToken"],
                                                                 "approvals": self.FWD_APPROVALS})["result"]
            with site_db() as f:  # the setter row as `read_apply_target` reads it (name, value, modified as text)
                now = tuple(tuple(str(v) for v in row) for row in f.db.sql(
                    "SELECT name, value, modified FROM `tabProperty Setter` WHERE doc_type = %s AND (field_name IS NULL OR "
                    "field_name = '') AND property = %s ORDER BY name", ("Customer", "field_order")) or ())
            print("BPL-033 #985 L2 target before the intent:", targets, "setter row after the run:", now)
            # one read: the writer knows nothing was written and does not compare again; the old rule compared it with
            # `now` and held the type
            self.assertEqual(len(targets), 1, targets)
            self.assertNotEqual(targets[0], now)
            self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
            self.assertEqual(out["error"]["details"], {"stepSeq": 2, "reasonCode": "definition_conflict"}, out)
            self.assertEqual(out["exportHash"], self.state["applied"]["exportHash"])
            self.assertEqual(held_rows(), held_before, "a deployment on Customer is held")
            after = self._engine_order()
            self.assertEqual(after[1], person)
            self.assertIn("custom_race_d", after[2])
        finally:
            with site_db() as f:
                f.db.sql("UPDATE `tabProperty Setter` SET value = %s WHERE name = %s", (ours, name))
                f.db.commit()
        self.assertEqual(self._engine_order()[1], ours)

    def test_18e_a_swap_of_two_of_ours_with_a_person_s_field_behind_one_applies_and_goes_back(self) -> None:
        """#985 item 28 on the engine (Eldon's Low on #1055). A person adds `custom_hand_note` after `custom_phone`; the
        owner then swaps phone and email in the Blueprint (a compiled reorder only). The phone, which carries the note,
        stays and the email moves around it: the swap applies, its undo applies, both clean, and the note stays right
        after the phone throughout. The hand field is then deleted (the engine's own call)."""
        self.need("applied")
        with site_db() as f:
            f.get_doc({"doctype": "Custom Field", "dt": "Customer", "fieldname": "custom_hand_note", "label": "Hand note",
                       "fieldtype": "Data", "insert_after": "custom_phone"}).insert(ignore_permissions=True)
            f.db.commit()
        try:
            from change_engine.adapter.engine import ARTIFACT_SCHEMA_VERSIONS

            keys = self._customer(self.bp)
            v2 = next_revision(self.bp)
            cust = next(e for e in v2["entities"] if e["id"] == "customer")
            i, j = keys.index("phone"), keys.index("email")
            cust["fields"][i], cust["fields"][j] = cust["fields"][j], cust["fields"][i]
            fwd = compile_revision(v2, self.bp, list(ARTIFACT_SCHEMA_VERSIONS))
            self.assertEqual(([s["kind"] for s in fwd["steps"]], [s["kind"] for s in fwd["inverse"]["steps"]]),
                             (["field.reorder"], ["field.reorder"]), fwd["steps"])
            out = self._apply3(fwd, "idemp_bpl033_c273_swap_hand")
            self.assertEqual((out["status"], out["site"]["state"]), ("applied", "ready"), out)
            names = self._engine_order()[0]
            self._assert_blueprint_order(self._customer(v2))
            self.assertEqual(names[names.index("custom_phone") + 1], "custom_hand_note", names)
            back = self._back3(fwd, "idemp_bpl033_c273_swap_hand_back")
            self.assertEqual((back["site"]["state"], back["exportHash"]), ("ready", self.state["applied"]["exportHash"]), back)
            names = self._engine_order()[0]
            self._assert_blueprint_order(keys)
            self.assertEqual(names[names.index("custom_phone") + 1], "custom_hand_note", names)
        finally:
            with site_db() as f:
                f.delete_doc("Custom Field", "Customer-custom_hand_note", ignore_permissions=True, force=True)
                f.db.commit()
                f.clear_cache(doctype="Customer")
        with site_db() as f:
            self.assertFalse(f.db.exists("Custom Field", "Customer-custom_hand_note"))

    def test_19_a_field_order_a_person_set_is_refused_and_left_as_it_was(self) -> None:
        """A person moves two of our fields in the form layout tool, which writes the type's field order the way the engine
        does it (frappe v15.131.0 custom/doctype/customize_form/customize_form.py:299-307: a type-level setter, not system
        generated). The next field add is blocked at plan (`definition_conflict`) and refused at apply with nothing run;
        the person's row keeps its value and `modified`, the record stays v1."""
        self.need("applied")
        names = self._engine_order()[0]
        i, j = names.index("custom_vat_number"), names.index("custom_phone")
        names[i], names[j] = names[j], names[i]
        with site_db() as f:
            f.make_property_setter({"doctype": "Customer", "doctype_or_field": "DocType", "property": "field_order",
                                    "value": json.dumps(names)}, is_system_generated=False)
            f.db.commit()
        person = self._engine_order()
        self.assertEqual(person[3][3], "0")
        fwd = self._field_add(self._field_revision(self.bp, "after_hand", 3), self.bp)
        plan = self.adapter.call("plan", ctx("0.3.0"), {"artifact": fwd})["result"]
        self.assertEqual((plan["verdict"], plan["steps"][1]["disposition"], plan["steps"][1]["reasonCode"]),
                         ("rejected", "blocked", "definition_conflict"), plan)
        out = self.adapter.call("apply", ctx("0.3.0"), {"idempotencyKey": "idemp_bpl033_c253_sb_hand", "artifact": fwd,
                                                         "planToken": plan["planToken"], "approvals": self.FWD_APPROVALS})
        self.assertEqual(out["result"]["status"], "rejected", out)
        self.assertEqual(self._engine_order(), person)
        self.assertEqual(self.adapter.call("site_status", ctx(), {})["result"]["applied"]["revision"],
                         self.art["blueprint"]["target"])

    def test_20_the_write_s_last_field_order_read_sees_a_row_committed_after_its_snapshot(self) -> None:
        """The guard `read_field_order(..., for_update=True)` runs inside the write's own transaction. On a type with no
        field order row (our first write there), a plain read is served from the transaction's snapshot and misses a row
        another session commits after it; the locking read must see it. Two real sessions on the bench database; the
        row is removed at the end. Supplier: no field order row in this class."""
        self.need("applied")
        import frappe.database  # type: ignore[import-not-found]
        from change_engine.adapter.frappe_backend import read_field_order

        name, value = "Supplier-main-field_order", json.dumps(["supplier_name"])
        with site_db() as f:
            self.assertIsNone(read_field_order(f, "Supplier"))  # the snapshot starts here
            conf = f.conf
            other = frappe.database.get_db(host=conf.db_host, port=conf.db_port, user=conf.db_user or conf.db_name,
                                           password=conf.db_password, cur_db_name=conf.db_name, socket=conf.db_socket)
            try:
                other.sql("INSERT INTO `tabProperty Setter` (name, creation, modified, owner, modified_by, doctype_or_field,"
                          " doc_type, property, property_type, value, is_system_generated) VALUES (%s, NOW(6), NOW(6),"
                          " 'Administrator', 'Administrator', 'DocType', 'Supplier', 'field_order', 'Data', %s, 0)",
                          (name, value))
                other.commit()
                self.assertIsNone(read_field_order(f, "Supplier"), "the plain read was expected to be the snapshot's")
                self.assertEqual(read_field_order(f, "Supplier", for_update=True), value)
            finally:
                f.db.rollback()
                other.sql("DELETE FROM `tabProperty Setter` WHERE name = %s", (name,))
                other.commit()
                other.close()
        with site_db() as f:
            self.assertFalse(f.db.exists("Property Setter", name))

    # ------------------------------------------------------------------ BPL-033 slice A: caller rights, a relation, an accent
    # The live twins of the simulated checks (test_erp_012_frappe_adapter.py:498-572, test_bpl_033_slice4_clean_refusal.py
    # :352) and ADR-0161's open accent question. Synthetic members and items only; the items are deleted at the end.
    REP, AUD, OFF = "m_bpl033a_rep", "m_bpl033a_aud", "m_bpl033a_off"
    ITEM_OWN, ITEM_ADMIN = "BPL033A-OWN", "BPL033A-ADMIN"

    def test_21_a_caller_reads_the_real_engine_with_its_own_user_s_rights_only(self) -> None:
        """Row item 7 (T36) on the real engine. `sync_members` makes one engine User per member (no password, the name
        given is not stored) holding exactly its managed role. `_execute_as_caller` binds the call to that User: a sales
        rep (`own_records`, so the rule is if-owner) gets only the item it owns, without `valuation_rate` (engine level 1:
        no managed role reads it) and without the hidden `cost_price` twin (level 2); an auditor gets both items with the
        level 2 field and still no level 1 field; a read without permission checks sees every value. The engine's own list
        leaves out `valuation_rate` for Administrator too, so that field alone proves no binding: the bound User, the row
        count, `cost_price` and GL Entry do. GL Entry, which no managed role reads, is `permission_denied`; a missing, an
        agent, an unknown and a disabled caller are refused before the call runs."""
        self.need("applied")
        from change_engine.adapter.frappe_backend import shadow_user_email

        rep, aud, off = (shadow_user_email(m) for m in (self.REP, self.AUD, self.OFF))
        identity = {**ctx(), "caller": {"service": "identity", "onBehalfOf": {"kind": "user", "id": "usr_owner"}}}
        res = self.adapter.call("sync_members", identity, {
            "idempotencyKey": "idemp_bpl033_a_sync_members", "mode": "full", "syncVersion": 1, "members": [
                {"memberRef": self.REP, "status": "active", "roleIds": ["sales_rep"], "displayName": "Synthetic Rep Name"},
                {"memberRef": self.AUD, "status": "active", "roleIds": ["auditor"]},
                {"memberRef": self.OFF, "status": "disabled", "roleIds": ["sales_rep"]}]})
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["result"]["created"], 3, res)
        try:
            with site_db() as f:
                for email, enabled, role in ((rep, 1, "sales_rep"), (aud, 1, "auditor"), (off, 0, "sales_rep")):
                    user = f.get_doc("User", email)
                    held = [engine_role_name(role)] if enabled else []  # ERP-008 S2, RM-007: a disabled user holds no role
                    self.assertEqual((int(user.enabled), [r.role for r in user.roles]), (enabled, held))
                    self.assertFalse(f.db.sql("select name from `__Auth` where doctype = 'User' and name = %s", (email,)))
                    self.assertNotIn("Synthetic Rep Name", json.dumps(user.as_dict(), default=str))
                group = f.get_all("Item Group", filters={"is_group": 0}, pluck="name", limit=1)[0]
                for code, owner in ((self.ITEM_OWN, rep), (self.ITEM_ADMIN, "Administrator")):
                    f.get_doc({"doctype": "Item", "item_code": code, "item_name": f"Synthetic {code}", "item_group": group,
                               "stock_uom": "Unit", "custom_unit": "piece", "is_stock_item": 0, "valuation_rate": 12.5,
                               "custom_cost_price": 7.25}).insert(ignore_permissions=True)
                    f.db.set_value("Item", code, "owner", owner, update_modified=False)
                f.db.commit()
                fields = ["name", "item_name", "valuation_rate", "custom_cost_price"]
                every = f.get_all("Item", filters={"name": ["in", [self.ITEM_OWN, self.ITEM_ADMIN]]}, fields=fields,
                                  order_by="name asc")
                self.assertEqual([(r.valuation_rate, r.custom_cost_price) for r in every], [(12.5, 7.25), (12.5, 7.25)])

            seen: list = []

            def items(f):
                seen.append(f.session.user)
                return [dict(r) for r in f.get_list("Item", filters={"name": ["in", [self.ITEM_OWN, self.ITEM_ADMIN]]},
                                                    fields=fields, order_by="name asc")]

            def as_member(member: str) -> dict:
                return {"service": "operate_gateway", "onBehalfOf": {"kind": "user", "id": member}}

            with self.subTest("the rep's own User, its own record, no level 1 or 2 field"):
                self.assertEqual(self.adapter._execute_as_caller(TENANT, as_member(self.REP), items),
                                 [{"name": self.ITEM_OWN, "item_name": f"Synthetic {self.ITEM_OWN}"}])
                self.assertEqual(seen[-1:], [rep])
            with self.subTest("the auditor reads both, level 2 yes, level 1 no"):
                self.assertEqual(self.adapter._execute_as_caller(TENANT, as_member(self.AUD), items),
                                 [{"name": c, "item_name": f"Synthetic {c}", "custom_cost_price": 7.25}
                                  for c in (self.ITEM_ADMIN, self.ITEM_OWN)])
                self.assertEqual(seen[-1:], [aud])
            with self.subTest("GL Entry is permission_denied"):
                with self.assertRaises(Exception) as denied:
                    self.adapter._execute_as_caller(TENANT, as_member(self.REP),
                                                    lambda f: f.get_list("GL Entry", fields=["account", "debit"]))
                self.assertEqual(getattr(denied.exception, "code", None), "permission_denied")
            for bad in (None, {"service": "operate_gateway", "onBehalfOf": {"kind": "agent", "id": "ag_bpl033a"}},
                        as_member("m_bpl033a_unknown"), as_member(self.OFF)):
                with self.subTest("refused before the call runs", caller=bad):
                    ran = len(seen)
                    with self.assertRaises(Exception) as refused:
                        self.adapter._execute_as_caller(TENANT, bad, items)
                    self.assertEqual((getattr(refused.exception, "code", None), len(seen)), ("permission_denied", ran))
            # ERP-008 S2 (#1207): a user the engine kept while the store lost the write (written here by the backend
            # alone, as when the store's commit fails after the engine commit) is switched off, with no role, by the next
            # `full` call that leaves it out. This also runs the one-query read of every shadow user on MariaDB.
            lost = "m_bpl033a_lost"
            self.adapter.frappe_backend.sync_members(TENANT, [{"memberRef": lost}], "delta",
                                                     {lost: {"status": "active", "roleIds": ["sales_rep"]}})
            self.assertEqual(self.adapter._execute_as_caller(TENANT, as_member(lost), lambda f: f.session.user),
                             shadow_user_email(lost), "the engine kept the user the store does not know")
            res = self.adapter.call("sync_members", identity, {
                "idempotencyKey": "idemp_erp008_gap_sync_members", "mode": "full", "syncVersion": 2, "members": [
                    {"memberRef": self.REP, "status": "active", "roleIds": ["sales_rep"]},
                    {"memberRef": self.AUD, "status": "active", "roleIds": ["auditor"]},
                    {"memberRef": self.OFF, "status": "disabled", "roleIds": ["sales_rep"]}]})
            self.assertTrue(res["ok"], res)
            with site_db() as f:
                user = f.get_doc("User", shadow_user_email(lost))
                self.assertEqual((int(user.enabled), [r.role for r in user.roles]), (0, []))
                self.assertEqual(int(f.get_doc("User", aud).enabled), 1)  # allowed control
            with self.assertRaises(Exception) as refused:
                self.adapter._execute_as_caller(TENANT, as_member(lost), items)
            self.assertEqual(getattr(refused.exception, "code", None), "permission_denied")
        finally:
            with site_db() as f:
                for code in (self.ITEM_OWN, self.ITEM_ADMIN):
                    if f.db.exists("Item", code):
                        f.delete_doc("Item", code, force=True, ignore_permissions=True)
                f.db.commit()

    def test_22_a_relation_add_is_a_link_field_on_the_engine_and_goes_back(self) -> None:
        """Row item 6 (live read-back of a relation): `relation.add` of a single reference from price_list (an entity the
        record holds a relations list for) to supplier is one Link field on the engine's Price List whose target is
        "Supplier" (the engine's own name, written out, not derived with the adapter's mapper), in the type's meta and as
        a database column. The rollback hides it (not mandatory, column and data kept: the soft quarantine) and the site
        is back at v1. BPL-033 (Q-968): then a live removal and rollback of a mapped type holding a reference
        (`_a_type_holding_a_reference_is_removed_and_rolled_back`); in this test because the live test count is pinned."""
        self.need("applied")
        v1 = self.art["blueprint"]["target"]
        v2 = {"hash": "sha256:" + "a" * 64, "revision": v1["revision"] + 1}
        rel = {"id": "default_supplier", "target": "supplier", "kind": "reference", "cardinality": "one",
               "labels": {"en": "Default supplier", "ar": "المورد الافتراضي"}}
        pointer, column = "/entities/price_list/relations/default_supplier", "custom_default_supplier"

        def step(kind: str, phase: int, impact: str, ddl: str) -> dict:
            return {"seq": 1, "phase": phase, "kind": kind, "pointer": pointer, "impact": impact, "ddlImpact": ddl,
                    "reversible": True, "params": {"definition": rel}, "sourceOps": [pointer],
                    "subject": {"kind": "relation", "id": rel["id"], "parents": [{"kind": "entity", "id": "price_list"}]}}

        inverse = one_step_artifact(self.art, "inverse", v2, v1, step("relation.quarantine", 15, "destructive", "none"),
                                    "quarantined")
        fwd = one_step_artifact(self.art, "forward", v1, v2, step("relation.add", 5, "data_shape", "additive"), "exists",
                                inverse)

        def held(f) -> tuple:
            meta = f.get_meta("Price List").get_field(column)
            rows = f.get_all("Custom Field", filters={"dt": "Price List", "fieldname": column}, fields=["fieldtype", "options"])
            return ([(r.fieldtype, r.options) for r in rows], meta.fieldtype, meta.options, int(meta.hidden or 0),
                    int(meta.reqd or 0), column_on_engine(f, "Price List", column))

        out = self._run(fwd, "idemp_bpl033_a_relation_add")
        self.assertEqual(out["status"], "applied", out)
        with site_db() as f:
            self.assertEqual(held(f), ([("Link", "Supplier")], "Link", "Supplier", 0, 0, True))
        self._rollback(fwd, "idemp_bpl033_a_relation_back")
        with site_db() as f:
            self.assertEqual(held(f), ([("Link", "Supplier")], "Link", "Supplier", 1, 0, True))
        self.assertEqual(self.call("site_status", {})["result"]["applied"], {"artifactId": self.art["artifactId"],
                                                                              "revision": v1})
        self._a_type_holding_a_reference_is_removed_and_rolled_back()

    def _a_type_holding_a_reference_is_removed_and_rolled_back(self) -> None:
        """BPL-033 (Q-968): price_list gets a single reference by `relation.add` (a Link on Price List), a stored value
        is put in that column, then price_list is removed (`entity.quarantine` carrying the reference) and the removal
        rolled back. After each run the Link's Custom Field row, its column and the stored value are as before, and the
        Link stays visible. Then the reference's own change is rolled back (the site at v1). The offline twin is
        test_bpl_033_mapped_relations (`test_the_bench_removal_...`)."""
        art_b, art_c = held_reference_removal(self.art, self.bp)
        column = _sanitize_custom_fieldname(HELD_REFERENCE["id"])
        out_b = self._run(art_b, "idemp_bpl033_held_ref_add")
        self.assertEqual(out_b["status"], "applied", out_b)
        with site_db() as f:
            names = f.get_all("Price List", pluck="name", order_by="name asc", limit=1)
            self.assertTrue(names, "the site holds no price list")
            f.db.sql(f"UPDATE `tabPrice List` SET `{column}` = %s WHERE name = %s", ("BPL033-CUSTOMER", names[0]))
            f.db.commit()

        def state() -> tuple:
            with site_db() as f:
                f.clear_cache(doctype="Price List")
                rows = f.get_all("Custom Field", filters={"dt": "Price List", "fieldname": column}, fields=["*"])
                df = f.get_meta("Price List").get_field(column)
                return ([sorted((k, str(v)) for k, v in r.items()) for r in rows], getattr(df, "fieldtype", None),
                        getattr(df, "options", None), int(getattr(df, "hidden", 0) or 0), column_on_engine(f, "Price List", column),
                        f.db.get_value("Price List", names[0], column))

        before = state()
        self.assertEqual(before[1:], ("Link", "Customer", 0, True, "BPL033-CUSTOMER"))
        try:
            out_c = self._run(art_c, "idemp_bpl033_held_ref_remove")
            self.assertEqual((out_c["status"], out_c["site"]["state"]), ("applied", "ready"), out_c)
            self.assertEqual(state(), before)
            back = self.call("rollback", {"idempotencyKey": "idemp_bpl033_held_ref_remove_back", "forwardArtifact": art_c,
                                          "reason": "owner_request", "approvals": self.BACK_APPROVALS})
            self.assertTrue(back["ok"], back)
            self.assertEqual((back["result"]["status"], back["result"]["exportHash"]), ("applied", out_b["exportHash"]), back)
            self.assertEqual(state(), before)
        finally:
            with site_db() as f:
                f.db.sql(f"UPDATE `tabPrice List` SET `{column}` = NULL WHERE name = %s", (names[0],))
                f.db.commit()
        self._rollback(art_b, "idemp_bpl033_held_ref_add_back")

    def test_23_the_report_door_and_the_engine_on_two_names_that_differ_only_by_an_accent(self) -> None:
        """BPL-033 (ADR-0161 "Not covered", accents; was pinned as a known gap until this slice): the engine's store says
        two report names are one by its report name column's collation, read here from information_schema
        (`utf8mb4_unicode_ci` on the pinned database), which folds accents, width and hidden characters as well as
        letter case. Our refusing compare (`same_report_names`) asks the store, so it is never narrower, and no wider
        than the fold we had (letter case and outer spaces):
        1. on a set of pairs (accents, sharp s, ligature, full width, digits, Arabic vowel marks and letter forms, a
           sign outside the basic plane), `same_report_names` gives exactly the store's answer, joined with letter case
           and outer spaces folded: one where the store says one, two where it says two (Arabic letter forms included);
        2. the door's own report `bpl033a_cafe`, asked as `bpl033a_caf\u00e9`: the engine finds the stored report; the
           door refuses (`report_not_ours`, its answer names both spellings) and writes nothing;
        3. the plan's `my_orders`, asked as `my_ord\u00e9rs`: refused `report_plan_only` (naming both), left as it was;
        4. once a person deleted `my_orders`, every spelling the store counts as `my_orders` (accent, case and trailing
           space, full width, a zero-width space, a combining accent) is refused `report_plan_only` and makes nothing.
        `my_orders` is put back at the end."""
        from change_engine.guarded_apply.report_engine import REPORT_NAME_COLLATION_SQL, same_report_names

        self.need("applied")
        cafe, accented = "bpl033a_cafe", "bpl033a_caf\u00e9"
        twins = ["my_ord\u00e9rs", "MY_ORDERS ", "\uff4d\uff59_orders", "my\u200b_orders", "my_orde\u0301rs"]
        pairs = [("cafe", "caf\u00e9"), ("strasse", "stra\u00dfe"), ("fi", "\ufb01"), ("abc", "\uff41\uff42\uff43"),
                 ("report1", "report\u0661"), ("ab", "a\u200bb"), ("\u0643\u062a\u0628", "\u0643\u064e\u062a\u064e\u0628\u064e"),
                 ("\u0627\u062d\u0645\u062f", "\u0623\u062d\u0645\u062f"), ("\u0639\u0644\u064a", "\u0639\u0644\u0649"),
                 ("\u0645\u062f\u0631\u0633\u0629", "\u0645\u062f\u0631\u0633\u0647"), ("x\U0001f4ca", "x\U0001f4c8"),
                 ("r\u06de", "r"), ("strase", "stra\u00dfe"), ("a  b", "a b")]
        with site_db() as f:
            self.assertEqual(f.db.sql(REPORT_NAME_COLLATION_SQL), (("utf8mb4", "utf8mb4_unicode_ci"),))
            side = "CONVERT(%s USING utf8mb4) COLLATE utf8mb4_unicode_ci"
            for a, b in pairs + [("my_orders", t) for t in twins]:
                store = f.db.sql(f"SELECT {side} = {side}", (a, b))[0][0] == 1
                self.assertEqual(same_report_names(a, [b], f.db.sql) == {b},
                                 store or a.strip().casefold() == b.strip().casefold(), f"not the store's answer: {a!r} {b!r}")
            self.assertTrue(all(f.db.sql(f"SELECT {side} = {side}", ("my_orders", t))[0][0] == 1 for t in twins))
            plan_report = f.get_doc("Report", "my_orders").as_dict()
            self.assertEqual((f.db.exists("Report", accented), f.db.exists("Report", "my_ord\u00e9rs")), (None, "my_orders"))
        doctype = plan_report["ref_doctype"]
        try:
            first = self._direct_apply(["Accounts User"], rid=cafe)
            self.assertEqual(first["status"], "APPLIED", first)
            with site_db() as f:
                self.assertEqual(f.db.exists("Report", accented), cafe)  # the engine: one name
            v1, rows = self._direct_row(cafe), engine_rows()
            twin = self._direct_apply(["Accounts Manager"], rid=accented)
            self.assertEqual((twin["status"], twin.get("reason_code")), ("REJECTED", "report_not_ours"), twin)
            self.assertIn(f'"{cafe}"', twin["reason"])
            self.assertIn(f'"{accented}"', twin["reason"])
            self.assertEqual((self._direct_row(cafe), engine_rows()), (v1, rows))

            plan_twin = self._direct_apply(["Accounts User"], rid="my_ord\u00e9rs", doctype=doctype)
            self.assertEqual((plan_twin["status"], plan_twin.get("reason_code")), ("REJECTED", "report_plan_only"), plan_twin)
            self.assertIn('"my_orders"', plan_twin["reason"])
            self.assertIn('"my_ord\u00e9rs"', plan_twin["reason"])
            with site_db() as f:
                self.assertEqual(f.get_doc("Report", "my_orders").as_dict(), plan_report)

            with site_db() as f:  # a person deletes the plan's report
                f.delete_doc("Report", "my_orders", force=True, ignore_permissions=True)
                f.db.commit()
            rows = engine_rows()
            for spelling in twins:
                with self.subTest(spelling=spelling):
                    out = self._direct_apply(["Accounts User"], rid=spelling, doctype=doctype)
                    self.assertEqual((out["status"], out.get("reason_code")), ("REJECTED", "report_plan_only"), out)
                    with site_db() as f:
                        self.assertIsNone(f.db.exists("Report", "my_orders"))
                    self.assertEqual(engine_rows(), rows)
        finally:
            with site_db() as f:
                for rid in [cafe, *twins]:
                    name = f.db.exists("Report", rid)
                    if name and name != "my_orders":
                        f.delete_doc("Report", name, force=True, ignore_permissions=True)
                if not f.db.exists("Report", "my_orders"):
                    back = f.get_doc(copy.deepcopy(plan_report))
                    back.flags.ignore_links = True
                    back.insert(ignore_permissions=True)
                f.db.commit()
        with site_db() as f:
            back = f.get_doc("Report", "my_orders")
            self.assertEqual((back.ref_doctype, json.loads(back.json), sorted(r.role for r in back.roles), int(back.disabled)),
                             (doctype, json.loads(plan_report["json"]), sorted(r["role"] for r in plan_report["roles"]),
                              int(plan_report["disabled"])))

    def test_24_a_plan_never_writes_over_a_person_s_change_of_our_report_and_our_disable_is_stamped(self) -> None:
        """BPL-033 slice B (Q-960 option 1) on the real engine: a person adds a reader to our report; the next plan of it
        is blocked (`protected_subject`), the engine rows unchanged. Once the person takes
        the change back, a plan that removes the report applies (`report.disable`, which now writes its own deployment
        row), and its rollback (the report put back) is not read as a person's change: the real engine row after the
        switch-off equals the stamp. The engine rows end as they began."""
        self.need("applied")
        before, rid = engine_rows(), self.REPORT
        v3 = next_revision(self.bp)
        next(r for r in v3["reports"] if r["id"] == rid)["visibleToRoles"].remove("auditor")
        update = compile_revision(v3, self.bp)
        with site_db() as f:  # a person adds a reader by hand
            rep = f.get_doc("Report", rid)
            rep.append("roles", {"role": "Sales User"})
            rep.save(ignore_permissions=True)
            f.db.commit()
        held = engine_rows()
        try:
            plan = self.plan(update)
            self.assertEqual([s["kind"] for s in update["steps"]], ["report.upsert"])
            blocked = [(s["seq"], s.get("reasonCode")) for s in plan["steps"] if s["disposition"] == "blocked"]
            self.assertEqual((plan["verdict"], blocked), ("rejected", [(1, "protected_subject")]), plan)
            self.assertEqual(engine_rows(), held, "the person's reader was written over")
        finally:
            with site_db() as f:  # the person takes the change back
                rep = f.get_doc("Report", rid)
                rep.set("roles", [r for r in rep.roles if r.role != "Sales User"])
                rep.save(ignore_permissions=True)
                f.db.commit()
        removal = next_revision(self.bp)
        removal["reports"] = [r for r in removal["reports"] if r["id"] != rid]
        for role in removal["roles"]:  # the roles' home views name it too (BP-REF-001)
            home = role.get("homeView")
            if isinstance(home, dict) and isinstance(home.get("reports"), list):
                home["reports"] = [x for x in home["reports"] if x != rid]
        fwd = compile_revision(removal, self.bp)
        # the roles whose home view named it are upserted too; the report's only step is the disable
        self.assertEqual([s["kind"] for s in fwd["steps"] if s["kind"].startswith("report.")], ["report.disable"])
        stamps = self._report_deployments(rid)

        from change_engine.adapter.frappe_backend import _FieldDeploymentAdapter

        def failed_update(dep, name, disabled=1):  # #1115 M1: the one UPDATE raises before it reaches the engine
            raise RuntimeError("lock wait timeout")

        with mock.patch.object(_FieldDeploymentAdapter, "set_report_disabled", failed_update):
            out = self._run(fwd, "idemp_bpl033b_bench_disable_fails", self.FWD_APPROVALS)
        self.assertEqual((out["status"], out["site"]["state"], self._report_row()[3]), ("compensated", "ready", 0), out)
        failed = [s for d, s in self._report_deployments(rid).items() if d not in stamps]
        self.assertEqual(failed, ["FAILED_CLEAN"], "nothing was written, yet a hold was left")
        stamps = self._report_deployments(rid)
        out = self._run(fwd, "idemp_bpl033b_bench_disable", self.FWD_APPROVALS)
        self.assertEqual((out["status"], self._report_row()[3]), ("applied", 1), out)
        new = {d: s for d, s in self._report_deployments(rid).items() if d not in stamps}
        self.assertEqual(list(new.values()), ["APPLIED"], "the disable wrote no deployment row")
        self._rollback(fwd, "idemp_bpl033b_bench_disable_back")
        self.assertEqual(engine_rows(), before)


if __name__ == "__main__":
    unittest.main()
