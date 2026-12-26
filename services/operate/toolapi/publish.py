"""Publishing a plan's tool set (OPR-021; Q-157, Q-162; ADR-0116 items 6 and 7, Proposed): the `tool_sets` port of the build
state machine, which asks before it builds a sandbox and before it goes live.

`publish`: every check that needs no tools -> compile the plan here, for production when it goes live -> the artifact is
whole and made from exactly this plan -> make the tools with the manifests of the components it resolved -> validate the
plan with those tools and the instruction catalogue -> sign the set, store it with everything it was made from and read it
back (`releases.py`). A draft only sees the codes in `MUST_RUN` as warnings ("this check did not run"); here they refuse
like an error. The compiler has no rule for `assistants` yet (CMP-ART-001), so it still refuses a plan with a sound
assistant; the first checks name what is wrong before that. `verify`: the same checks on the stored set before an apply is
sent again. An error on the way refuses, with no set signed.

Two checks run only when the context brings what they need, and otherwise stay a warning: metrics and connectors
(BP-REF-002; the metric registry lacks metrics that today's plans use, and there is no connector registry) and brand
pictures (BP-ASSET-003)."""
from __future__ import annotations

import copy
import dataclasses
from typing import Callable

from .generate import generate_tool_api
from .releases import PlanRefused, Releases, blueprint_hash, codes_of  # puts services/blueprint on the import path
from .signing import SetRefused, sign_set

from compiler import compile_blueprint  # type: ignore  # noqa: E402
from compiler.artifact import check as check_artifact  # type: ignore  # noqa: E402
from registry import manifest_digest  # type: ignore  # noqa: E402
from validator import validate  # type: ignore  # noqa: E402

ENVIRONMENT = {"sandbox": "sandbox", "live": "production"}
# As a warning each of these says that a check did not run: no tool set, no instruction catalogue, no component registry,
# no engine target.
MUST_RUN = frozenset({"BP-AST-014", "BP-AST-015", "BP-CMP-005", "BP-CMP-006", "BP-FN-002", "BP-MOD-003", "BP-MOD-011",
                      "BP-MOD-012", "BP-MOD-017"})
_INSTRUCTIONS = frozenset({"BP-AST-012", "BP-AST-015"})


def plan_issues(plan: dict, tool_set, context) -> list:
    """What keeps this plan from being used: every error, and every check in `MUST_RUN` that could not run."""
    report = validate(plan, dataclasses.replace(context, tool_set=tool_set))
    return [*report.errors, *(w for w in report.warnings if w.code in MUST_RUN)]


def _refused(plan: dict, issues) -> PlanRefused:
    """Which sentence a person reads: an assistant's set-up first, then its instructions, then the plan as a whole."""
    about = [i for i in issues if i.code.startswith("BP-AST-") and i.code != "BP-AST-014"]
    wrong = [i for i in about if i.code not in _INSTRUCTIONS]
    reason = "assistant_tools" if wrong else "assistant_instructions" if about else "tools"
    at = {i.path.split("/")[2] for i in wrong or about if i.path.startswith("/assistants/")}
    ids = [a.get("id") for n, a in enumerate(plan.get("assistants") or []) if str(n) in at and isinstance(a, dict)]
    return PlanRefused(reason, codes_of(issues), sorted({i for i in ids if isinstance(i, str)}))


def _manifests(artifact: dict, registry, live: bool) -> list:
    """The manifest of every component the artifact resolved. One that is missing could hide a higher risk class (ADR-0037).
    What goes live names each manifest by digest. A sandbox artifact of schema 0.1.0 or 0.2.0 names none and is taken by id
    and version: a sandbox holds no real data, and the go-live compiles again."""
    out = []
    for c in artifact["components"]:
        found = [m for m in (registry or {}).get(c["id"], ()) if m["version"] == c["version"]]
        if len(found) != 1 or ((live or "manifestDigest" in c) and manifest_digest(found[0]) != c.get("manifestDigest")):
            raise PlanRefused("tools", [f"manifest {c['id']}@{c['version']}"])
        out.append(found[0])
    return out


class Publisher:
    def __init__(self, *, releases: Releases, compile_inputs: Callable, context: Callable, signer, key_id: str,
                 tool_registry: dict | None = None):
        """`compile_inputs(plan, kind)` -> what `compile_blueprint` needs besides the plan: `registry`, `engine_mapping` and, from
        the target adapter's capabilities, `adapter_features` and `artifact_schemas`. The environment is not the host's to
        give: it follows from `kind`, so what goes live always passed a production compile (certified components, a
        verified mapping). `context(tenant_id)` -> the validator's context
        with the component registry and `instruction_keys`; no instruction catalogue exists yet, so a plan with an assistant
        that needs one is refused (Q-157). `signer` and `key_id`: the key service (ADR-0038). `tool_registry`
        is what `generate_tool_api` calls `registry`."""
        self._releases, self._inputs, self._context = releases, compile_inputs, context
        self._signer, self._key_id, self._tool_registry = signer, key_id, tool_registry

    def publish(self, tenant_id: str, kind: str, plan: dict) -> dict:
        return self._answer("publish", tenant_id, kind, plan,
                            lambda: self._releases.put(tenant_id, self._make(tenant_id, kind, plan)))

    def verify(self, tenant_id: str, kind: str, plan: dict, release: dict) -> dict:
        return self._answer("verify", tenant_id, kind, plan, lambda: self._again(tenant_id, plan, release))

    def _answer(self, step, tenant_id, kind, plan, work) -> dict:
        release, why = None, None
        try:
            release = work()
        except PlanRefused as e:
            why = e
        except SetRefused as e:
            why = PlanRefused("tools", codes_of(e.issues))
        except Exception as e:  # noqa: BLE001 - a compiler, key service or store that fails refuses the plan
            why = PlanRefused("tools", [f"failed {type(e).__name__}"])
        blueprint_id = plan["meta"]["id"]
        self._releases.record(f"toolset.{step}", tenant_id, blueprint=blueprint_id, kind=kind, release=release,
                              refusal=why and why.reason, codes=list(why.codes) if why else [])
        return {"tenantId": tenant_id, "blueprintId": blueprint_id, "kind": kind, "refusal": why and why.reason,
                "items": list(why.assistants) if why else [], "release": release}

    def _make(self, tenant_id, kind, plan) -> dict:
        context = self._context(tenant_id)
        issues = [i for i in plan_issues(plan, None, context) if i.code != "BP-AST-014"]  # the tools come below
        if issues:
            raise _refused(plan, issues)
        given = self._inputs(copy.deepcopy(plan), kind)
        made = compile_blueprint(plan, given["registry"], given["engine_mapping"], environment=ENVIRONMENT[kind],
                                 adapter_features=given.get("adapter_features"), artifact_schemas=given.get("artifact_schemas"))
        if not made.ok:
            raise _refused(plan, made.errors)
        artifact = made.artifact
        if check_artifact(artifact) or artifact["blueprint"]["target"]["hash"] != blueprint_hash(plan):
            raise PlanRefused("tools", ["artifact"])  # changed after it was compiled, or made from another plan
        manifests = _manifests(artifact, context.registry, kind == "live")
        made = generate_tool_api(plan, self._tool_registry, manifests, compiled=artifact)
        if not made.ok:
            raise _refused(plan, made.errors)
        tool_set = made.definition_set()
        issues = plan_issues(plan, tool_set, context)
        if issues:
            raise _refused(plan, issues)
        return {"blueprint": plan, "artifact": artifact, "registry": self._tool_registry, "manifests": manifests,
                "toolSet": sign_set(tool_set, self._signer, self._key_id, tenant_id, self._tool_registry, manifests, artifact)}

    def _again(self, tenant_id, plan, release) -> dict:
        stored = self._releases.open(tenant_id, release)
        if blueprint_hash(plan) != release["blueprintHash"]:
            raise PlanRefused("stored", ["plan"])
        issues = plan_issues(plan, stored["toolSet"]["set"], self._context(tenant_id))
        if issues:
            raise _refused(plan, issues)
        return release
