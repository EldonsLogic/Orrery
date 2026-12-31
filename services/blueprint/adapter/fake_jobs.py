"""Jobs that the in-memory fake adapter runs for a module (contracts/engine-adapter.md 5.6.6, rule 3): none starts while the module is
off, and one that already waits in the queue ends without effect. Only `done` has had an effect."""
from __future__ import annotations

from .fake_model import _Site


def add(site: _Site, module: str, job_id: str, due: int | None) -> None:
    """`due`: the time on the adapter's clock; None: it is in the queue already."""
    site.jobs[job_id] = {"module": module, "due": due or 0, "state": "queued" if due is None else "scheduled"}


def _waits(job: dict, now: int) -> bool:
    return job["state"] == "queued" or (job["state"] == "scheduled" and job["due"] <= now)


def work(site: _Site, now: int) -> None:
    """The worker comes by. On a site that is being changed, or that a person has to look at first, nobody can say whether a module
    is on, so it leaves every job where it is."""
    if site.state != "ready":
        return
    for job in site.jobs.values():
        if _waits(job, now):
            job["state"] = "done" if job["module"] in site.config["modules"] and not job.get("over") else "ended"


def settle(site: _Site, before: dict, now: int) -> None:
    """A run ended and left a module on that it had found off, `applied` or for a person to look at. What still waits for that module is
    from the time before and ends: only jobs that fall due from then on run. On a site that a person has to look at first it is held like
    every job (5.6.7) and ends when the worker comes. `before`: the modules as the run found them."""
    came_on = site.config["modules"].keys() - before.keys()
    for job in site.jobs.values():
        if job["module"] in came_on and _waits(job, now):
            job.update({"over": True} if site.state == "recovery_required" else {"state": "ended"})
