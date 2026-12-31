"""Documents of a module in the in-memory fake adapter (contracts/engine-adapter.md 5.6.6): which unfinished ones block a switch-off,
and which ones an undo that leaves their module off counts for a person. Nothing here changes or removes a document."""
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


def left_behind(site: _Site, off: dict) -> dict[str, list[str]]:
    """module -> the ids of its unfinished documents. `off`: the modules that the undo switched off, each as the run had it on."""
    left: dict[str, list[str]] = {}
    for (kind, document_id), document in sorted(site.documents.items()):
        if MODULE_OF[kind] in off and _unfinished(document, off):
            left.setdefault(MODULE_OF[kind], []).append(document_id)
    return left
