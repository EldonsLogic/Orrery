"""Module steps of the in-memory fake adapter (contracts/engine-adapter.md 9.3 to 9.7 and 9.4 item 8, artifact schema 0.5.0).
A site holds its modules as the Blueprint does, by key; one that is off is kept in `retained` as `disabled`."""
from __future__ import annotations

import copy

from .contract import canon
from .fake_model import _Site

# Always held for the gate (9.5): the storage a module needs is the adapter's own, and the artifact cannot know it.
MODULE_KINDS = {"module.configure": "gated", "module.disable": "gated", "module.enable": "gated"}
# exportedProperties.module (5.1): every setting that the Blueprint has for one of the four modules, never `provenance`.
EXPORTED_MODULE = ["abTests", "activityTypes", "batchFromWorkOrder", "bom", "campaignLink", "channels", "component", "consent",
                   "emailBlocks", "emailTemplates", "entities", "leadSources", "lostReasons", "materialTransfer", "operations",
                   "pipeline", "roles", "segments", "subcontracting", "taskStatuses", "timesheets", "views", "warehouses"]
WITH_PROVENANCE = ("emailTemplates", "abTests")  # their entries carry a provenance of their own


def is_module(step: dict) -> bool:
    return step["kind"] in MODULE_KINDS


def bare(node: dict) -> dict:
    """The node without its provenance and that of its entries: what two nodes are compared by, and what is exported."""
    return {k: [{n: v for n, v in e.items() if n != "provenance"} if isinstance(e, dict) else e for e in part]
            if k in WITH_PROVENANCE and isinstance(part, list) else part for k, part in node.items() if k != "provenance"}


def same(a: dict, b: dict) -> bool:
    return canon(bare(a)) == canon(bare(b))


def exported(on: dict) -> dict:
    return copy.deepcopy({key: {k: v for k, v in bare(node).items() if k in EXPORTED_MODULE} for key, node in on.items()})


def refusal(on: dict, step: dict, steps: list[dict]) -> str | None:
    """The reason code of "Refuses what cannot run", for the part that is about the modules themselves: `on` is what the site
    has on when the step runs, `steps` are those of its artifact."""
    key, kind = step["subject"]["id"], step["kind"]
    if kind == "module.enable":
        return "subject_exists" if key in on else "subject_missing" if key == "marketing" and "crm" not in on else None
    if key not in on:
        return "subject_missing"
    if kind == "module.disable" and key == "crm" and "marketing" in on:
        both = any(s["kind"] == kind and s["subject"]["id"] == "marketing" for s in steps)
        return None if both else "subject_in_use"
    return None


def after(on: dict, step: dict) -> dict:
    p, rest = step["params"], {k: v for k, v in on.items() if k != step["subject"]["id"]}
    return rest if step["kind"] == "module.disable" else {**rest, step["subject"]["id"]: p.get("after", p.get("definition"))}


def judge(site: _Site, step: dict, steps: list[dict]) -> tuple[str, str | None, str]:
    """Disposition, reason code and storage impact of one module step on the site as it finds it."""
    on, ddl = site.config["modules"], step["ddlImpact"]
    reason = refusal(on, step, steps)
    if reason is None:
        held = _retained(site, step) if step["kind"] == "module.enable" else on[step["subject"]["id"]]
        if held is not None and not same(held, step["params"].get("before", step["params"].get("definition"))):
            reason = "definition_conflict"
    return ("blocked", reason, ddl) if reason else ("gated", "storage_not_additive", ddl)


def run(site: _Site, step: dict) -> None:
    on, pointer = site.config["modules"], step["pointer"]
    if step["kind"] == "module.disable":
        site.retained[pointer] = {"state": "disabled", "definition": on[step["subject"]["id"]]}
    elif step["kind"] == "module.enable":
        site.retained.pop(pointer, None)
    site.config["modules"] = copy.deepcopy(after(on, step))


def not_as_ordered(site: _Site, steps: list[dict]) -> dict | None:
    """"Reads back": the first module step whose module the site does not hold as the step says. No post-condition proves it."""
    for step in filter(is_module, steps):
        key, off = step["subject"]["id"], step["kind"] == "module.disable"
        held = _retained(site, step) if off else site.config["modules"].get(key)
        wanted = step["params"].get("after", step["params"].get("definition"))
        if held is None or (off and key in site.config["modules"]) or not same(held, wanted):
            return step
    return None


def _retained(site: _Site, step: dict) -> dict | None:
    return site.retained.get(step["pointer"], {}).get("definition")
