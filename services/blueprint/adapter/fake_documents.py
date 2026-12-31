"""Documents of a module in the in-memory fake adapter (contracts/engine-adapter.md 5.6.6): which unfinished ones block a switch-off,
and which ones a run that leaves their module off counts for a person. Nothing here changes or removes a document."""
from __future__ import annotations

from .fake_model import _Site

MODULE_OF = {"work_order": "manufacturing", "timesheet": "projects", "task": "projects", "opportunity": "crm", "send": "marketing"}


def _bills(node: dict) -> bool:
    return (node.get("timesheets") or {}).get("billable") is True


def blocks(document: dict, on: dict) -> bool:
    """An open work order: submitted, and neither completed, stopped, closed nor cancelled. Or, while `projects` bills hours, a
    timesheet with a billable hour that is not billed yet, a draft too. Billed is only an hour on a submitted invoice: a draft or a
    cancelled one bills nothing, and hours that cannot be read or are on something else count as unbilled. `on`: the module
    nodes of the site."""
    if document["kind"] == "work_order":
        return document["status"] not in ("draft", "completed", "stopped", "closed", "cancelled")
    return document["kind"] == "timesheet" and _bills(on.get("projects", {})) and document["status"] != "cancelled" and (
        document["hours"] is None or any(h["billable"] and h["invoice"] != "submitted" for h in document["hours"]))


def _unfinished(document: dict, on: dict) -> bool:
    """What blocks, and three more that are only counted: an open task, an open opportunity, an approved send that has not gone out."""
    kind, status = document["kind"], document["status"]
    return (blocks(document, on) or (kind == "task" and status not in ("completed", "cancelled"))
            or (kind, status) in (("opportunity", "open"), ("send", "approved")))


def in_use(site: _Site, step: dict) -> bool:
    """Whether this step switches a module off that has a document which blocks it, or ends the billing of `projects` while hours
    are unbilled. Asked by a plan and by the forward part of a run, never by the undo of a failed run (9.4 item 8)."""
    key, params = step["subject"]["id"], step["params"]
    ends = step["kind"] == "module.disable" or (
        step["kind"] == "module.configure" and key == "projects" and _bills(params["before"]) and not _bills(params["after"]))
    return ends and any(MODULE_OF[d["kind"]] == key and blocks(d, site.config["modules"]) for d in site.documents.values())


def any_of(site: _Site, module: str) -> bool:
    """Whether the site has a document of this module, in whatever state."""
    return any(MODULE_OF[kind] == module for kind, _ in site.documents)


def ended(steps: list[dict], undone: bool) -> dict[str, tuple[dict, bool]]:
    """What these steps ended: module -> (its node while it was on, whether the module itself is off now). False: `projects` stays on
    and only its billing ended. `undone`: the steps were turned back."""
    out = {}
    for step in steps:
        key, params = step["subject"]["id"], step["params"]
        if step["kind"] == ("module.enable" if undone else "module.disable"):
            out[key] = params["definition"], True
        elif step["kind"] == "module.configure" and key == "projects":
            was, now = (params["after"], params["before"]) if undone else (params["before"], params["after"])
            if _bills(was) and not _bills(now):
                out[key] = was, False
    return out


def left_behind(site: _Site, over: dict[str, tuple[dict, bool]]) -> dict[str, list[str]]:
    """module -> the ids of the documents that stay in what is over (`ended`): the unfinished ones of a module that is off, and of
    `projects` without its billing the timesheets with hours that nobody bills any more."""
    left: dict[str, list[str]] = {}
    on = {key: node for key, (node, _) in over.items()}
    for (kind, document_id), document in sorted(site.documents.items()):
        module = MODULE_OF[kind]
        if module in over and (_unfinished if over[module][1] else blocks)(document, on):
            left.setdefault(module, []).append(document_id)
    return left
