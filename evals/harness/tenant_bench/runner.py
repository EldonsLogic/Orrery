"""QA-018: stand up a pinned bench of its own and run the tenant acceptance test on the real engine.

  python3 -m evals.harness.tenant_bench.runner    # needs Docker; used by .github/workflows/tenant-acceptance-bench.yml

Every tenant of evals/sets/tenant_acceptance/tenants.json gets a fresh site: the engine's own company setup, then the
product's ledger settings step, then the scripted transactions. More fresh sites, one per entry of port.FAULTS, carry a
wrong setting each and must fail with the reason named there. Exit 1 on a tenant with a failure or without its full
books, a fault that passes or fails for another reason, a crash or a missing result. The compose, provisioning,
redaction, signal and teardown helpers are those of infra/dev/docker (imported, not copied); the stack is always removed.
"""
import json
import os
import secrets
import sys
import time
import traceback
import uuid
from pathlib import Path

from evals.harness.tenant_acceptance import load_tenants
from evals.harness.tenant_bench.port import FAULTS, MARK

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "infra" / "dev" / "docker"))
import run_erp_013_bench as erp013  # noqa: E402
import run_real_bench_ci as rb  # noqa: E402
from provision_tenant_site import LEDGER_SETTINGS_PY, ledger_settings_command  # noqa: E402

COMPOSE_FILE = rb.DEFAULT_COMPOSE_FILE
OVERLAY = Path(__file__).resolve().parent / "docker-compose.qa018-test.yml"
BOOKS = "change_engine/change_engine/tests/qa_018_bench_books.py"  # under apps/engine here, under apps in the bench
ENGINE_PROGRAM = REPO / "apps" / "engine" / BOOKS
IN_ENGINE = f'export PYTHONPATH="$HOME/frappe-bench/platform-repo"; exec env/bin/python apps/{BOOKS} "$@"'
STEP_TIMEOUT = 300
EXPECTED = {t["id"]: t["expected"] for t in load_tenants()}
RUNS = tuple((tenant, tenant, None) for tenant in EXPECTED) + tuple(
    (f"{f['tenant']} with {name}", f["tenant"], name) for name, f in FAULTS.items())


def read_result(stdout):
    lines = [line[len(MARK):] for line in stdout.splitlines() if line.startswith(MARK)]
    if len(lines) != 1:
        return {"error": f"{len(lines)} result lines, wanted 1"}
    try:
        return json.loads(lines[0])
    except ValueError:
        return {"error": "the result line is not JSON"}


def missing_books(result, expected):
    """An empty list of failures is no proof: a run that fell over could leave one too. A clean result must carry the
    postings, the trial balance and the stock of tenants.json; compared here once more, outside the engine."""
    return [f"no failure reported, but {part} is not that of tenants.json: {str(result.get(part))[:200]}"
            for part in ("postings", "trial_balance", "stock") if result.get(part) != expected[part]]


def judge(results):
    """What is wrong with the whole run; empty means every tenant matches and every fault was caught by name."""
    problems = []
    for name, tenant, fault in RUNS:
        result = results.get(name) or {}
        failures = result.get("failures")
        if result.get("error") or not isinstance(failures, list):
            problems.append(f"{name}: no result: {result.get('error', 'it did not run')}")
        elif fault is None:
            problems += [f"{name}: {f}" for f in failures or missing_books(result, EXPECTED[tenant])]
        elif FAULTS[fault]["reason"] not in failures:
            problems.append(f"{name}: not caught by name; wanted {FAULTS[fault]['reason']!r}, got {failures}")
    return problems


def _exec(project, env, *cmd):
    res = rb._run_compose(project, COMPOSE_FILE, env, "exec", "-T", "-e", "PYTHONUNBUFFERED=1", "engine", *cmd,
                          timeout=STEP_TIMEOUT)
    return res.returncode, rb.redact(res.stdout or "", env), rb.redact(res.stderr or "", env)


def run_site(project, env, tenant_id, tenant, fault):
    site = rb._site_for_tenant_id(tenant_id)
    rb._provision_site(project, COMPOSE_FILE, env, site, tenant_id)
    in_engine = ("sh", "-ec", IN_ENGINE, "qa_018")
    for step, cmd in (("company setup", (*in_engine, "setup", site, tenant)),
                      ("ledger settings", ledger_settings_command(site, ["frappe", "erpnext", "hrms", "change_engine"]))):
        code, out, err = _exec(project, env, *cmd)
        if code:
            return {"error": f"{step} ended with {code}\n{(out + err)[-6000:]}"}
    code, out, err = _exec(project, env, *in_engine, "run", site, tenant, *([fault] if fault else []))
    result = read_result(out)
    if code and "error" not in result:
        result["error"] = f"the run ended with {code}"
    if "error" in result:
        result["error"] += "\n" + err[-3000:]
    return result


def report(results, problems):
    lines = ["| Site | Wanted | Result |", "|---|---|---|"]
    bad = 0
    for name, _, fault in RUNS:
        mine = [p[len(name) + 2:] for p in problems if p.startswith(name + ": ")]
        bad += bool(mine)
        wanted = f"caught: {FAULTS[fault]['reason']}" if fault else "matches the hand-worked figures"
        lines.append(f"| {name} | {wanted} | {'FAILED: ' + '; '.join(mine).splitlines()[0] if mine else 'as wanted'} |")
    lines += ["", f"{len(RUNS) - bad} of {len(RUNS)} as wanted"]
    text = "\n".join(lines)
    print(text)
    for name, *_ in RUNS:
        print(f"\n--- {name}")
        for key, value in (results.get(name) or {"error": "it did not run"}).items():
            print(f"{key}: {value}" if key == "error" else f"{key}: {json.dumps(value, ensure_ascii=False)}")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            summary.write(text + "\n")


def run():
    run_id = uuid.uuid4().hex[:8]
    project, results, problems, started = f"qa018-bench-{run_id}", {}, ["the bench did not run"], time.monotonic()
    rb.BPL027_COMPOSE_FILE = OVERLAY  # the one overlay the borrowed compose helpers layer, in this process only
    env = rb._compose_env(
        db_root_password=secrets.token_urlsafe(24), admin_password=secrets.token_urlsafe(24),
        internal_token=secrets.token_urlsafe(32), redis_password=secrets.token_urlsafe(32),
        site_name=rb._site_for_tenant_id(f"t_qa018x0_{run_id}"), engine_port=rb._pick_free_port())
    try:
        for step, limit in ((("pull", "--ignore-buildable"), rb.IMAGE_TIMEOUT), (("build",), rb.IMAGE_TIMEOUT),
                            (("up", "-d"), rb.STARTUP_TIMEOUT)):
            if rb._run_compose(project, COMPOSE_FILE, env, *step, timeout=limit, stream=True).returncode:
                raise RuntimeError(f"docker compose {step[0]} failed")
        rb._wait_for_engine_ready(project, COMPOSE_FILE, env)
        for number, (name, tenant, fault) in enumerate(RUNS):
            print(f"Running {name} ({time.monotonic() - started:.0f} s)...", flush=True)
            try:  # a site that breaks must not hide the others: the judge fails the run for it
                results[name] = run_site(project, env, f"t_qa018x{number}_{run_id}", tenant, fault)
            except Exception:
                results[name] = {"error": rb.redact(traceback.format_exc(), env)[-3000:]}
        problems = judge(results)
        report(results, problems)
        print(f"\nThe bench run took {time.monotonic() - started:.0f} s in all.")
        return 1 if problems else 0
    finally:
        with erp013.signals_ignored():
            try:
                if problems:
                    rb._failure_diagnostics(project, COMPOSE_FILE, env)
            finally:
                erp013._teardown(project, COMPOSE_FILE, env)


if __name__ == "__main__":
    erp013.install_signal_handlers()
    sys.exit(run())
