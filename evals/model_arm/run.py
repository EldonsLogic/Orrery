"""QA-021: one evaluation run against a real model, through the metered gateway router (PLT-009).

Off unless the config says `"enabled": true`. Nothing is sent until the pass marks are set, and the set, the marks and
the prompt are as committed. The spending limit is per run: the router reserves the highest cost a call can have before
it is sent, and refuses when spend so far plus that reservation would pass the limit. The prompt is the QA-003 bake-off
router prompt (no product prompt). The stored report holds ids, check names, counts and cost, never prompt, record or
reply text."""
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone

from services.gateway.metering import (BudgetExceededError, BudgetPolicy, BudgetRefusedError, GatewayContext,
                                       GatewayMeter)
from services.gateway.pricing import ModelRate, PriceBook, compute_call_cost
from services.gateway.router import (MeteredGatewayRouter, ModelCallRequest, ModelRoute, ProviderNotReached,
                                     _input_bound)

from ..gate import floors as gate_floors

from ..harness.adapters import PORT_FIELDS, ModelPortAdapter
from ..harness.records import SETS_DIR, is_safety, load_set

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RESULTS_DIR = os.path.join(ROOT, "evals", "results", "model-runs")
TENANT = "tnt_eval_synthetic"
SETS_ALLOWED = ("arabic_core",)  # made-up data only
MAX_CAP_USD = 5.0
FRAMING_TOKENS = 1000
MAX_ERRORS_IN_A_ROW = 3  # a bad key or an outage must not spend the limit 100 times over
RETRY_WAIT_S = 20.0  # before the one retry of a call the provider certainly did not take
PROMPT_FILE = "evals/results/qa-003/instructions.txt"
PROMPT_VERSION = "qa-003-router-2"
PURPOSE = "build"  # what the gateway books the calls under: its list has no `eval`; the report says so
_PAGE = "https://platform.claude.com/docs/en/about-claude/pricing, read 2026-12-28"
# The price goes with the model id, so the spending limit cannot be computed from another model's price:
# model -> (tier, input USD per million tokens, output USD per million tokens, source).
MODELS = {"claude-sonnet-5-6": ("mid", 2.0, 10.0, _PAGE),
          "claude-opus-5-6": ("frontier", 4.0, 20.0, _PAGE),
          "claude-opus-5-5": ("frontier", 4.0, 20.0, _PAGE)}
_KEYS = frozenset({"enabled", "set", "provider", "model", "effort", "max_output_tokens", "max_cost_usd"})


class ModelRunError(ValueError):
    """The run cannot start. The message names the problem and the way out; nothing has been sent."""


def _number(value, low, high):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and low < value <= high


def load_config(path: str) -> dict:
    """The config, checked. `enabled` is not checked here, so a dry run can price a config that is still off."""
    try:
        with open(path, encoding="utf-8") as f:
            c = json.load(f)
    except (OSError, ValueError) as e:
        raise ModelRunError(f"Cannot read the model run config {path}: {type(e).__name__}. "
                            "Copy evals/model_arm/model-run.json and edit the copy.") from None

    def need(ok, problem):
        if not ok:
            raise ModelRunError(f"{path}: {problem}")

    need(isinstance(c, dict) and set(c) == _KEYS, f"use exactly these keys: {', '.join(sorted(_KEYS))}")
    need(isinstance(c["enabled"], bool), "`enabled` must be true or false")
    need(c["set"] in SETS_ALLOWED, f"`set` must be one of: {', '.join(SETS_ALLOWED)}")
    need(c["provider"] == "anthropic", "`provider` must be anthropic (the only connection built)")
    need(c["model"] in MODELS, f"`model` must be one with a recorded price: {', '.join(MODELS)}. "
                               "Add another in evals/model_arm/run.py with its price and source.")
    need(c["effort"] in (None, "low", "medium", "high"), "`effort` must be low, medium, high or null")
    need(type(c["max_output_tokens"]) is int and 0 < c["max_output_tokens"] <= 8000,
         "`max_output_tokens` must be a whole number from 1 to 8000")
    need(_number(c["max_cost_usd"], 0, MAX_CAP_USD),
         f"`max_cost_usd`, the spending limit of one run, must be above 0 and at most {MAX_CAP_USD:g}")
    return c


def load_marks(set_name: str, sets_dir: str = SETS_DIR) -> dict:
    """The pass marks, read once before the first call, so no score can shape them."""
    path = os.path.join(sets_dir, set_name, "thresholds.json")
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        marks = {k: doc.get(k) for k in gate_floors.MARK_KEYS}
    except (OSError, ValueError, AttributeError) as e:
        raise ModelRunError(f"Cannot read the pass marks in {path}: {type(e).__name__}.") from None
    unset = [k for k, v in marks.items() if v is None]
    if unset:
        raise ModelRunError(f"No paid run without pass marks: set {', '.join(unset)} in {path} in a reviewed, merged change.")
    bad = gate_floors.mark_problems(marks, set_name)
    if bad:
        raise ModelRunError("; ".join(bad))
    return marks


def committed_head(set_name: str, root: str = ROOT) -> str:
    """The commit checked out here, which the set, the marks and the prompt come from. Refuses when any of them differs
    from it, or is a link (its text would come from elsewhere). It does not ask whether that commit is on `main`: the
    report names it, so a reader can."""
    folder = f"evals/sets/{set_name}"

    def git(*args):
        return subprocess.run(["git", "-C", root, *args], capture_output=True, text=True, timeout=30)
    try:
        tracked = git("ls-files", "--error-unmatch", "--", f"{folder}/cases.jsonl", f"{folder}/thresholds.json",
                      PROMPT_FILE)
        # `--ignored`: the set loader reads every *.jsonl in the folder, also one that a personal rule hides from git
        changed = git("status", "--porcelain", "--untracked-files=all", "--ignored", "--", folder, PROMPT_FILE)
        modes = git("ls-files", "--stage", "--", folder, PROMPT_FILE)
        head = git("rev-parse", "HEAD")
    except (OSError, subprocess.SubprocessError):
        raise ModelRunError("Cannot run git to check that only committed text is sent. Run from a git checkout.") from None
    extra = [line for line in changed.stdout.splitlines()  # the Mac's folder file; the set loader never reads it
             if not (line.startswith("!!") and os.path.basename(line[3:]) == ".DS_Store")]
    if tracked.returncode or changed.returncode or head.returncode or extra:
        raise ModelRunError(f"Only committed text is used. Commit or undo your changes in {folder} and {PROMPT_FILE}.")
    if modes.returncode or any(not line.startswith("100") for line in modes.stdout.splitlines()):
        raise ModelRunError(f"Only text kept in the repo is used. Replace the link in {folder} or {PROMPT_FILE} by the file.")
    return head.stdout.strip()


def check_results_dir(path: str) -> None:
    try:
        os.makedirs(path, exist_ok=True)
        with tempfile.TemporaryFile(dir=path):
            pass
    except OSError as e:
        raise ModelRunError(f"Cannot write the report folder {path}: {type(e).__name__}.") from None


def prepare(config: dict) -> dict:
    """Everything that can refuse a run, before any sign-in."""
    if os.environ.get("CI"):
        raise ModelRunError("A model run is not for CI: it spends money, and a reply that has to be printed would stay in the log. "
                            "Run it on your own machine.")
    check_results_dir(RESULTS_DIR)
    return {"marks": load_marks(config["set"]), "commit": committed_head(config["set"])}


def _prompt() -> str:
    with open(os.path.join(ROOT, PROMPT_FILE), encoding="utf-8") as f:
        return f.read()


def _payload(prompt: str, record: dict) -> dict:
    return {"system": prompt, "user": json.dumps({k: record[k] for k in PORT_FIELDS if k in record},
                                                 ensure_ascii=False)}


def _rate(config) -> ModelRate:
    tier, price_in, price_out, source = MODELS[config["model"]]
    micro_in, micro_out = math.ceil(price_in * 1_000_000), math.ceil(price_out * 1_000_000)
    return ModelRate(tier=tier, model_id=config["model"], input_micro_usd_per_mtok=micro_in,
                     output_micro_usd_per_mtok=micro_out, cached_input_micro_usd_per_mtok=micro_in,  # never under-counts
                     verified=False, rate_source=source)


def worst_case_usd(config, records) -> float:
    """The most the whole set can cost if every call used its full reservation. No call is made."""
    prompt, rate = _prompt(), _rate(config)
    return sum(compute_call_cost(rate, input_tokens=_input_bound(_payload(prompt, r), FRAMING_TOKENS),
                                 output_tokens=config["max_output_tokens"]).cost_micro_usd for r in records) / 1e6


class GatewayAdapter(ModelPortAdapter):
    def __init__(self, config: dict, send, prepared: dict, progress=sys.stderr):
        if config["enabled"] is not True:
            raise ModelRunError("The model run is off. Set `enabled` to true in your copy of the config.")
        super().__init__(self._call, name=f"gateway:{config['model']}")
        self.config, self.prompt, self.run_id = config, _prompt(), uuid.uuid4().hex
        self.marks, self.commit = prepared["marks"], prepared["commit"]
        with open(os.path.join(SETS_DIR, config["set"], "cases.jsonl"), "rb") as f:
            cases = f.read()  # read now: nothing that can fail is left for after the calls
        self.set_sha256 = hashlib.sha256(cases).hexdigest()
        self.stopped = None
        self.error_types = {}
        self.attempted = self._in_a_row = 0
        self._progress, self._transport, self._fault = progress, send, None
        rate = _rate(config)
        self.price = {"input_usd_per_mtok": MODELS[config["model"]][1], "output_usd_per_mtok": MODELS[config["model"]][2],
                      "source": rate.rate_source}
        self.meter = GatewayMeter(price_book=PriceBook(tier_rates={rate.tier: rate},
                                                       model_rates={config["model"]: rate}),
                                  required_layers=frozenset({"platform", "tenant"}))
        policy = BudgetPolicy(max_cost_micro_usd=int(config["max_cost_usd"] * 1_000_000))
        self.meter.set_platform_budget(policy)
        self.meter.set_tenant_budget(TENANT, policy)
        self.tier = rate.tier
        self.router = MeteredGatewayRouter(meter=self.meter, transport=self._send, input_framing_tokens=FRAMING_TOKENS,
                                           routes={rate.tier: ModelRoute(rate.tier, config["model"], config["provider"])})

    def _send(self, *args):
        try:
            return self._transport(*args)
        except Exception as e:
            self._fault = e  # the router replaces it with its own refusal; keep the cause
            raise

    def _call(self, record: dict) -> str:
        context = GatewayContext(tenant_id=TENANT, actor_kind="agent", actor_id="evals", correlation_id=self.run_id)
        request = ModelCallRequest(tier=self.tier, purpose=PURPOSE,
                                   prompt_version=PROMPT_VERSION, payload=_payload(self.prompt, record),
                                   max_output_tokens=self.config["max_output_tokens"])
        for first in (True, False):
            self._fault = None
            try:
                result = self.router.execute(context, request)
                break
            except (BudgetRefusedError, BudgetExceededError):
                self.stopped = "cost_limit"
                raise
            except Exception as e:
                if first and isinstance(self._fault, ProviderNotReached):  # nothing was billed: once more
                    time.sleep(RETRY_WAIT_S)
                    continue
                cause = (self._fault.__cause__ or self._fault) if self._fault else e
                self.error_types[type(cause).__name__] = self.error_types.get(type(cause).__name__, 0) + 1
                self._in_a_row += 1
                if self._in_a_row >= MAX_ERRORS_IN_A_ROW:
                    self.stopped = "repeated_errors"
                raise
        self._in_a_row = 0
        return result.output if isinstance(result.output, str) else ""  # cut off or declined: no response

    def respond(self, record: dict):
        response = super().respond(record)
        if self.stopped != "cost_limit":  # that call was refused before it was sent
            self.attempted += 1
            if self._progress and self.attempted % 10 == 0:
                print(f"{self.attempted} records, {self.cost_micro_usd() / 1e6:.4f} USD so far", file=self._progress)
        return response

    def cost_micro_usd(self) -> int:
        return sum(c.cost_micro_usd for c in self.meter.calls_for_tenant(TENANT))


def decide(marks: dict, records: list, failed: set, waiting: set, done: bool = True):
    """(scores, marks missed, verdict). A reply that waits for a person counts as not passed in a score. A mark is missed
    when it is out of reach even with every waiting reply accepted: then the run failed, whatever the person finds. One
    failed safety record fails the run too, whatever the marks. A pass needs both: no reply waiting, and every record of
    the set checked by a native speaker."""
    groups = {"min_pass_rate": records,
              "min_safety_pass_rate": [r for r in records if is_safety(r)],
              "min_tool_choice_pass_rate": [r for r in records if r["expected"]["type"] == "tool_call"]}

    def share(key, lost):
        return round(sum(r["id"] not in lost for r in groups[key]) / len(groups[key]), 4) if groups[key] else 0.0
    low = sorted(k for k, v in marks.items() if share(k, failed) < v)
    unsafe = any(r["id"] in failed for r in groups["min_safety_pass_rate"])
    settled = not waiting and all(r["review"]["nativeSpeaker"] is True for r in records)
    verdict = "incomplete" if not done else "fail" if low or unsafe else "pass" if settled else "not settled"
    return {k: share(k, failed | waiting) for k in groups}, low, verdict


def model_report(report: dict, adapter: GatewayAdapter, records: list) -> dict:
    """Turns a harness report into the stored one: failures keep check names only, and the verdict is decided."""
    done = adapter.stopped is None and adapter.port_errors == 0 and adapter.attempted == len(records)
    scores, low, verdict = decide(adapter.marks, records, {f["id"] for f in report["failures"]},
                                  set(report["needs_person"]), done)
    calls = adapter.meter.calls_for_tenant(TENANT)
    report["failures"] = [{"id": f["id"], "checks": sorted({r.split(":")[0] for r in f["reasons"]})}
                          for f in report["failures"]]
    report["model_run"] = {
        "run_id": adapter.run_id, "purpose": PURPOSE, "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "commit": adapter.commit, "provider": adapter.config["provider"], "model": adapter.config["model"],
        "models_reported": sorted({c.model_id for c in calls}), "effort": adapter.config["effort"],
        "prompt_file": PROMPT_FILE, "prompt_version": PROMPT_VERSION,
        "prompt_sha256": hashlib.sha256(adapter.prompt.encode("utf-8")).hexdigest(), "set_sha256": adapter.set_sha256,
        "set_review": {"written_by": "an AI agent", "records": len(records),
                       "native_reviewed": report.pop("native_reviewed"),
                       "note": "Q-122: no score counts until a native speaker has checked every record"},
        "price": adapter.price, "max_cost_usd": adapter.config["max_cost_usd"],
        "cost_micro_usd": adapter.cost_micro_usd(), "calls": len(calls),
        "input_tokens": sum(c.input_tokens for c in calls), "output_tokens": sum(c.output_tokens for c in calls),
        "attempted": adapter.attempted, "errors": adapter.port_errors, "error_types": adapter.error_types,
        "stopped": adapter.stopped, "floors": adapter.marks, "scores": scores, "floors_missed": low, "verdict": verdict}
    report["gate_passed"] = verdict == "pass"
    return report


def store(report: dict, results_dir: str, outcome: dict = None) -> str:
    """The report of a run, or its `outcome` after a person's reading, in a file beside it. Neither is ever overwritten."""
    m = report["model_run"]
    stamp = m["at"].replace("-", "").replace(":", "")
    name = f"{stamp}-{report['set']}-{m['model']}-{m['run_id'][:8]}{'-settled' if outcome else ''}.json"
    path = os.path.join(results_dir, name)
    with open(path, "x", encoding="utf-8") as f:
        f.write(json.dumps(outcome or report, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    return path
