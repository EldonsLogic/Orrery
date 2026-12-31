"""Module steps of the in-memory fake adapter (contracts/engine-adapter.md 9.3 to 9.7 and 9.4 item 8, artifact schema 0.5.0).
A site holds its modules as the Blueprint does, by key; one that is off is kept in `retained` as `disabled`."""
from __future__ import annotations

import copy
import json
from functools import lru_cache

from validator.versions import load_versions

from .contract import canon, validator_for
from .fake_documents import any_of, in_use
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


def known(key: str, node: dict) -> bool:
    """What the adapter knows of a module node, at every depth: its own list of settings and the module part of the current
    Blueprint schema."""
    schema = list(load_versions().values())[-1]["$id"]
    return set(node) <= {*EXPORTED_MODULE, "provenance"} and _fits(f"{schema}#/$defs/{key}Module", canon(node))


@lru_cache(maxsize=500)
def _fits(ref: str, node: bytes) -> bool:
    """Whether the schema takes the node with this very text. A plan, a run and its undo each ask again for the same nodes."""
    return validator_for(ref).is_valid(json.loads(node))


def certified_only(key: str, node: dict) -> bool:
    """Whether the node has a setting that a certified component writes, never the adapter: every one of `manufacturing` (until
    BPL-058), and `projects` that bills hours (until BPL-057)."""
    sheet = node.get("timesheets", {})
    return key == "manufacturing" or (key == "projects" and (sheet.get("billable") is True or "invoicingComponent" in sheet))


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


def mended(site: _Site, step: dict) -> bool:
    """5.6: whether this switch-on may bring other settings than the site holds of the module. Only while every run that switched it
    on was undone to its end, and nothing on the site can hold what their settings meant: no document of the module in any
    state, and no value that one of them defines, on any entity: a customer can name a lead source too. Never `marketing`, whose sends
    and consent are records of their own, nor a node with what a certified component writes."""
    key, tried = step["subject"]["id"], site.tried.get(step["subject"]["id"], [])
    if step["kind"] != "module.enable" or not tried or key == "marketing" or any(
            certified_only(key, node) for node in [*tried, step["params"]["definition"]]) or any_of(site, key):
        return False
    meant = {v for node in tried for v in _defined(node)}
    return not any(_holds(value, meant) for value in site.data.values())


def _defined(node: dict) -> set[str]:
    """What a record can name of a node: the id of each entry of its lists, its stages included, and each plain word in them."""
    lists = [v for part in (node, node.get("pipeline") or {}) for v in part.values() if isinstance(v, list)]
    return {e["id"] if isinstance(e, dict) else e for entries in lists for e in entries if not isinstance(e, dict) or "id" in e}


def _holds(value, meant: set[str]) -> bool:
    if isinstance(value, (list, dict)):
        return any(_holds(v, meant) for v in (value.values() if isinstance(value, dict) else value))
    return isinstance(value, str) and value in meant


def after(on: dict, step: dict) -> dict:
    p, rest = step["params"], {k: v for k, v in on.items() if k != step["subject"]["id"]}
    return rest if step["kind"] == "module.disable" else {**rest, step["subject"]["id"]: p.get("after", p.get("definition"))}


def judge(site: _Site, step: dict, steps: list[dict], certified_only) -> tuple[str, str | None, str]:
    """Disposition, reason code and storage impact of one module step on the site as it finds it."""
    on, ddl, kind, key = site.config["modules"], step["ddlImpact"], step["kind"], step["subject"]["id"]
    if not all(known(key, node) for node in step["params"].values()) or (
            (kind != "module.disable" and certified_only(key, step["params"].get("after", step["params"].get("definition"))))):
        return "blocked", "unsupported_value_type", ddl
    reason = refusal(on, step, steps) or ("subject_in_use" if in_use(site, step) else None)
    if reason is None:
        held = _retained(site, step) if kind == "module.enable" else on[key]
        if held is not None and not same(held, step["params"].get("before", step["params"].get("definition"))) and not mended(site, step):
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


def exactly_undone(step: dict) -> bool:
    """9.5: whether the undo of a module step gives back the exact state from before. Written from the contract and kept apart
    from the compiler's own rule: an adapter does not trust the flag it is sent."""
    if step["kind"] != "module.configure":
        return True
    before, after = step["params"]["before"], step["params"]["after"]
    if before["component"] != after["component"] or any(after["entities"].get(c) != e for c, e in before["entities"].items()):
        return False
    for entries, value in ((lambda n: n.get("pipeline", {}).get("stages", []), "kind"), (lambda n: n.get("taskStatuses", []), "engineStatus")):
        now = {e["id"]: e[value] for e in entries(after)}
        if any(now.get(e["id"], e[value]) != e[value] for e in entries(before)):
            return False
    return True


def undo_faults(artifact: dict) -> list[str]:
    """"Checks the undo" (9.4 item 8, 9.6): the pointers of the module steps whose `reversible` is not what their two nodes
    give, whose step in the embedded inverse is not the step itself turned round, word for word, or that come out of the order of
    9.4 on either side: on before off, and by pointer (15.3). An undo in another order would be refused only when it is needed."""
    inverse, faults = artifact.get("inverse"), set()
    for part in (artifact, inverse or {"steps": []}):
        last = (False, "")
        for s in filter(is_module, part["steps"]):
            place = (s["kind"] == "module.disable", s["pointer"])
            if place < last:
                faults.add(s["pointer"])
            last = max(last, place)
            try:
                if s["reversible"] is not exactly_undone(s):
                    faults.add(s["pointer"])
            except (AttributeError, KeyError, TypeError):  # a node of a shape no compiler makes: `known` refuses it in the plan
                pass
    if inverse:
        there = {s["pointer"]: canon([s["kind"], s["params"]]) for s in filter(is_module, inverse["steps"])}
        turned = {s["pointer"]: canon(_turned_round(s)) for s in filter(is_module, artifact["steps"])}
        faults |= {p for p in there.keys() | turned.keys() if there.get(p) != turned.get(p)}
    return sorted(faults)


def _turned_round(step: dict) -> list:
    p = step["params"]
    if step["kind"] == "module.configure":
        return [step["kind"], {"before": p["after"], "after": p["before"]}]
    return ["module.disable" if step["kind"] == "module.enable" else "module.enable", p]


def _retained(site: _Site, step: dict) -> dict | None:
    return site.retained.get(step["pointer"], {}).get("definition")
