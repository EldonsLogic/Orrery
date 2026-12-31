"""ADP-C-080 (since 0.5.0, engine-adapter.md 5.6.6 rule 3): no job that the adapter runs for a module starts while the module is off,
and one that already waits in the queue ends without effect. From the switch-on, or the rollback, jobs that fall due then run.

An adapter that lists 0.5.0 has to pass the first case itself, through the harness; the others run on `WithCertified`
(module_build.py), whatever ADAPTER_HARNESS names. Synthetic data only."""
import copy

import pytest

from adapter import testkit as t
from adapter.fake import FakeAdapter, HooksDisabled
from adapter.harness import AdapterHarness, FakeHarness
from conftest import CheckedHarness, optional
from module_build import WithCertified, apply, apply_call, compiled, gives_mapping, new_site, next_plan, revision, rollback, send, through

WAITING, DUE, LATER, AFTER = "waiting", "due", "later", "after"


def _jobs(h):
    return optional(h.jobs)


def _step(h, artifact):
    planned = send(h, "plan", artifact)
    assert planned["ok"], planned
    return apply(h, artifact)


def jobs_stop(h, back):
    """crm is on with one job in the queue and one due; it goes off, and comes back by the next plan or by a rollback."""
    none, on, off = revision((), 1), revision(("crm",), 2), revision((), 3)
    revisions = [none, on, off, revision(("crm",), 4)]
    for bp in revisions:
        gives_mapping(h, bp)
    build = compiled(none)
    assert t.provision(h, site_class="sandbox", target=build["engineTarget"], blueprint_id=build["blueprint"]["id"])["ok"]
    for artifact in (build, compiled(on, none)):
        assert _step(h, artifact)["status"] == "applied"
    optional(h.add_job, "crm", WAITING)  # in the queue already
    for name, seconds in ((DUE, 0), (LATER, 60), (AFTER, 600)):
        optional(h.add_job, "crm", name, seconds)
    gone = compiled(off, on)
    assert _step(h, gone)["status"] == "applied"
    optional(h.run_jobs)
    assert _jobs(h) == {WAITING: "ended", DUE: "ended", LATER: "scheduled", AFTER: "scheduled"}
    optional(h.advance_time, 120)  # LATER falls due while crm is off, and the worker is not there to see it
    out = rollback(h, gone) if back == "rollback" else _step(h, compiled(revisions[3], off))
    assert out["status"] == "applied"
    optional(h.run_jobs)
    assert _jobs(h) == {WAITING: "ended", DUE: "ended", LATER: "ended", AFTER: "scheduled"}
    optional(h.advance_time, 600)
    optional(h.run_jobs)
    assert _jobs(h)[AFTER] == "done"


@pytest.mark.usefixtures("module_steps")
@pytest.mark.parametrize("back", ["switch-on", "rollback"])
def test_adp_c_080_no_job_of_a_module_has_an_effect_while_it_is_off(h, back):
    jobs_stop(h, back)


@pytest.mark.parametrize("back", ["switch-on", "rollback"])
def test_adp_c_080_the_reference_passes(back):
    jobs_stop(CheckedHarness(FakeHarness(WithCertified())), back)


def _on(*keys):
    """(a site with these modules on, that revision)."""
    bp = revision(keys, 1)
    return through(bp)[0], bp


def test_adp_c_080_only_the_module_that_goes_off_loses_its_jobs():
    h, bp = _on("crm", "projects")
    for module in ("crm", "projects"):
        h.add_job(module, module)
        h.add_job(module, module + " due", 0)
    assert apply(h, next_plan(h, bp, revision(("projects",), 2)))["status"] == "applied"
    h.run_jobs()
    assert h.jobs() == {"crm": "ended", "crm due": "ended", "projects": "done", "projects due": "done"}


def test_adp_c_080_a_module_that_is_back_before_the_worker_came_does_not_release_what_waited():
    h, bp = _on("crm")
    h.add_job("crm", "waiting")
    h.add_job("crm", "due", 0)
    gone = next_plan(h, bp, revision((), 2))
    assert apply(h, gone)["status"] == rollback(h, gone)["status"] == "applied"
    h.add_job("crm", "new")
    h.run_jobs()
    assert h.jobs() == {"waiting": "ended", "due": "ended", "new": "done"}


def test_adp_c_080_a_job_that_falls_due_while_the_module_is_off_ends_when_the_worker_comes():
    h, _ = _on("projects")
    h.advance_time(100)
    h.add_job("crm", "late", 30)
    h.run_jobs()
    assert h.jobs() == {"late": "scheduled"}
    h.advance_time(30)
    h.run_jobs()
    assert h.jobs() == {"late": "ended"}


@pytest.mark.parametrize("stage", ["execute", "reconcile"])
def test_adp_c_080_a_switch_off_that_failed_takes_no_job_away(stage):
    """The module was never off (5.6.6 goes by the revision the site is on), and no job runs while the site changes."""
    h, bp = _on("crm", "projects")
    h.add_job("crm", "waiting")
    seen = []
    h.on_lock_held(lambda: (h.run_jobs(), seen.append(h.jobs())))
    h.fault(stage, step_seq=2 if stage == "execute" else None)
    assert apply(h, next_plan(h, bp, revision((), 2)))["status"] == "compensated"
    assert seen == [{"waiting": "queued"}] == [h.jobs()]
    h.run_jobs()
    assert h.jobs() == {"waiting": "done"}


def test_adp_c_080_no_job_runs_on_a_site_that_a_person_has_to_look_at_first():
    """A failed switch-on whose undo failed too: the module is still on in the engine, and off in the revision the site is on."""
    h, bp = _on("projects")
    h.add_job("crm", "waiting")
    h.fault("reconcile", during_compensation=True)
    assert apply(h, next_plan(h, bp, revision(("crm", "projects"), 2)))["status"] == "recovery_required"
    h.run_jobs()
    assert h.jobs() == {"waiting": "queued"}


def test_adp_c_080_a_job_is_held_while_the_site_is_being_changed_and_runs_after_it():
    """5.6.7: the worker comes by in the middle of a run. What waited for a module that stays on runs once the site is free."""
    h, bp = _on("crm")
    h.add_job("crm", "waiting")
    seen = []
    h.on_lock_held(lambda: (h.run_jobs(), seen.append(h.jobs())))
    assert apply(h, next_plan(h, bp, revision(("crm", "projects"), 2)))["status"] == "applied"
    assert seen == [{"waiting": "queued"}] and h.jobs() == {"waiting": "queued"}
    h.run_jobs()
    assert h.jobs() == {"waiting": "done"}


def test_adp_c_080_a_job_runs_once_and_stays_done():
    h, bp = _on("crm")
    h.add_job("crm", "waiting")
    h.run_jobs()
    assert apply(h, next_plan(h, bp, revision((), 2)))["status"] == "applied"
    h.run_jobs()
    assert h.jobs() == {"waiting": "done"}


def test_adp_c_080_a_job_shows_in_no_response_and_a_production_build_has_no_door_to_it():
    h, bp = _on("crm")
    h.add_job("crm", "Job of Huda")
    resp = apply_call(h, next_plan(h, bp, revision((), 2)))
    assert "Huda" not in str([resp, h.events(), h.audit_log(), t.export(h), t.status(h)])
    plain = FakeHarness(FakeAdapter(test_hooks=False))
    for call in (lambda: plain.add_job("crm", "x"), plain.run_jobs, plain.jobs, lambda: plain.use_mapping({}), lambda: plain.right_probe("owner", "bom"),
                 lambda: plain.open_document("task", "T-1", "open"), lambda: plain.kept_record("aud_000000000001")):
        with pytest.raises(HooksDisabled):
            call()


def test_adp_c_080_a_harness_that_predates_the_module_cases_still_loads():
    """The new doors have a default that says "not there", so the harness of an adapter without 0.5.0 stays as it is."""
    new = {"use_mapping", "right_probe", "open_document", "kept_record", "add_job", "run_jobs", "jobs"}
    assert not new & AdapterHarness.__abstractmethods__
    assert new_site(revision((), 1)).inner.__class__.__mro__[1] is AdapterHarness
    for name in new:
        with pytest.raises(NotImplementedError):
            getattr(AdapterHarness, name)(None, *[None] * {"use_mapping": 1, "right_probe": 2, "open_document": 3, "kept_record": 1, "add_job": 2}.get(name, 0))


@pytest.mark.parametrize("fault", ["finalize", "compensate"])
def test_adp_c_080_a_job_from_before_the_switch_on_ends_also_when_a_person_has_to_finish_the_run(fault):
    """crm came on and the run ended `recovery_required`. A person releases the site with it on: what waited is still from before."""
    h, bp = _on("projects")
    h.add_job("crm", "waiting")
    h.add_job("projects", "goes on")
    h.add_job("crm", "later", 60)
    h.fault("finalize") if fault == "finalize" else h.fault("reconcile", during_compensation=True)
    art = next_plan(h, bp, revision(("crm", "projects"), 2))
    assert apply(h, art)["status"] == "recovery_required"
    site = h.adapter.sites["t_alpha"]
    assert "crm" in site.config["modules"]
    site.state, site.applied = "ready", {"artifactId": art["artifactId"], "revision": copy.deepcopy(art["blueprint"]["target"])}
    h.advance_time(60)
    h.run_jobs()
    assert h.jobs() == {"waiting": "ended", "goes on": "done", "later": "done"}
