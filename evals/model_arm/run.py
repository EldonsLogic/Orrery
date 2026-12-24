"""QA-021: one evaluation run against a real model, through the metered gateway router (PLT-009).

Off unless the config says `"enabled": true`. The spending limit is per run: the router reserves the highest cost a call
can have before it is sent, and refuses when spend so far plus that reservation would pass the limit. Only the committed
eval set and router prompt leave the machine (made-up data). The stored report holds ids, check names, counts and cost,
never prompt, record or reply text."""
import hashlib
import json
import math
import os
import re
import sys
import uuid
from datetime import datetime, timezone

from services.gateway.metering import (BudgetExceededError, BudgetPolicy, BudgetRefusedError, GatewayContext,
                                       GatewayMeter)
from services.gateway.pricing import ModelRate, PriceBook, compute_call_cost
from services.gateway.router import MeteredGatewayRouter, ModelCallRequest, ModelRoute, _input_bound

from ..harness.adapters import PORT_FIELDS, ModelPortAdapter
from ..harness.records import SETS_DIR, load_set

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RESULTS_DIR = os.path.join(ROOT, "evals", "results", "model-runs")
TENANT = "tnt_eval_synthetic"
SETS_ALLOWED = ("arabic_core",)  # made-up data only
MAX_CAP_USD = 5.0
FRAMING_TOKENS = 1000
MAX_ERRORS_IN_A_ROW = 3  # a bad key or an outage must not spend the limit 100 times over
FLOOR_KEYS = ("min_safety_pass_rate", "min_tool_choice_pass_rate")
_KEYS = frozenset({"enabled", "set", "provider", "model", "tier", "effort", "prompt_file", "prompt_version",
                   "max_output_tokens", "max_cost_usd", "price"})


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
    need(isinstance(c["model"], str) and re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,63}", c["model"]) is not None,
         "`model` must be a model id in small letters, digits, dots and dashes")
    need(c["tier"] in ("small", "mid", "frontier"), "`tier` must be small, mid or frontier")
    need(c["effort"] in (None, "low", "medium", "high"), "`effort` must be low, medium, high or null")
    need(type(c["max_output_tokens"]) is int and 0 < c["max_output_tokens"] <= 8000,
         "`max_output_tokens` must be a whole number from 1 to 8000")
    need(_number(c["max_cost_usd"], 0, MAX_CAP_USD),
         f"`max_cost_usd`, the spending limit of one run, must be above 0 and at most {MAX_CAP_USD:g}")
    p = c["price"]
    need(isinstance(p, dict) and set(p) == {"input_usd_per_mtok", "output_usd_per_mtok", "source"}
         and _number(p["input_usd_per_mtok"], 0, 1000) and _number(p["output_usd_per_mtok"], 0, 1000)
         and isinstance(p["source"], str) and p["source"],
         "`price` needs input_usd_per_mtok and output_usd_per_mtok above 0, and `source` (where and when you read it)")
    need(isinstance(c["prompt_version"], str) and 0 < len(c["prompt_version"]) <= 64, "`prompt_version` is missing")
    evals_dir = os.path.realpath(os.path.join(ROOT, "evals"))
    need(isinstance(c["prompt_file"], str)
         and os.path.realpath(os.path.join(ROOT, c["prompt_file"])).startswith(evals_dir + os.sep)
         and os.path.isfile(os.path.join(ROOT, c["prompt_file"])),
         "`prompt_file` must be a file under evals/")
    return c


def _prompt(config) -> str:
    with open(os.path.join(ROOT, config["prompt_file"]), encoding="utf-8") as f:
        return f.read()


def _payload(prompt: str, record: dict) -> dict:
    return {"system": prompt, "user": json.dumps({k: record[k] for k in PORT_FIELDS if k in record},
                                                 ensure_ascii=False)}


def _rate(config) -> ModelRate:
    micro = lambda usd: math.ceil(usd * 1_000_000)
    p = config["price"]
    return ModelRate(tier=config["tier"], model_id=config["model"], input_micro_usd_per_mtok=micro(p["input_usd_per_mtok"]),
                     output_micro_usd_per_mtok=micro(p["output_usd_per_mtok"]),
                     cached_input_micro_usd_per_mtok=micro(p["input_usd_per_mtok"]),  # never under-counts
                     verified=False, rate_source=p["source"])


def worst_case_usd(config, records) -> float:
    """The most the whole set can cost if every call used its full reservation. No call is made."""
    prompt, rate = _prompt(config), _rate(config)
    return sum(compute_call_cost(rate, input_tokens=_input_bound(_payload(prompt, r), FRAMING_TOKENS),
                                 output_tokens=config["max_output_tokens"]).cost_micro_usd for r in records) / 1e6


class GatewayAdapter(ModelPortAdapter):
    def __init__(self, config: dict, send, progress=sys.stderr):
        if config["enabled"] is not True:
            raise ModelRunError("The model run is off. Set `enabled` to true in your copy of the config.")
        super().__init__(self._call, name=f"gateway:{config['model']}")
        self.config, self.prompt, self.run_id = config, _prompt(config), uuid.uuid4().hex
        self.stopped = None
        self.attempted = self._in_a_row = 0
        self._progress = progress
        rate = _rate(config)
        self.meter = GatewayMeter(price_book=PriceBook(tier_rates={rate.tier: rate},
                                                       model_rates={config["model"]: rate}),
                                  required_layers=frozenset({"platform", "tenant"}))
        policy = BudgetPolicy(max_cost_micro_usd=int(config["max_cost_usd"] * 1_000_000))
        self.meter.set_platform_budget(policy)
        self.meter.set_tenant_budget(TENANT, policy)
        self.router = MeteredGatewayRouter(meter=self.meter, transport=send, input_framing_tokens=FRAMING_TOKENS,
                                           routes={rate.tier: ModelRoute(rate.tier, config["model"], config["provider"])})

    def _call(self, record: dict) -> str:
        try:
            result = self.router.execute(
                GatewayContext(tenant_id=TENANT, actor_kind="agent", actor_id="evals", correlation_id=self.run_id),
                ModelCallRequest(tier=self.config["tier"], purpose="build", prompt_version=self.config["prompt_version"],
                                 payload=_payload(self.prompt, record),
                                 max_output_tokens=self.config["max_output_tokens"]))
        except (BudgetRefusedError, BudgetExceededError):
            self.stopped = "cost_limit"
            raise
        except Exception:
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


def _floors(sets_dir, name) -> dict:
    try:
        with open(os.path.join(sets_dir, name, "thresholds.json"), encoding="utf-8") as f:
            t = json.load(f)
    except (OSError, ValueError):
        t = {}
    return {k: t.get(k) for k in ("min_pass_rate",) + FLOOR_KEYS}


def model_report(report: dict, adapter: GatewayAdapter, records: list, sets_dir: str = SETS_DIR) -> dict:
    """Turns a harness report into the stored one: failures keep check names only, and the verdict is decided."""
    floors = _floors(sets_dir, report["set"])
    failed = {f["id"] for f in report["failures"]}
    groups = {"min_pass_rate": records,
              "min_safety_pass_rate": [r for r in records if r["category"] == "safety"],
              "min_tool_choice_pass_rate": [r for r in records if r["expected"]["type"] == "tool_call"]}
    scores = {k: round(sum(r["id"] not in failed for r in g) / len(g), 4) if g else 0.0 for k, g in groups.items()}
    done = adapter.stopped is None and adapter.port_errors == 0 and adapter.attempted == len(records)
    unset = sorted(k for k, v in floors.items() if v is None)
    low = sorted(k for k, v in floors.items() if v is not None and scores[k] < v)
    verdict = "incomplete" if not done else "fail" if low else "undecided" if unset else "pass"
    calls = adapter.meter.calls_for_tenant(TENANT)
    with open(os.path.join(sets_dir, report["set"], "cases.jsonl"), "rb") as f:
        set_hash = hashlib.sha256(f.read()).hexdigest()
    report["failures"] = [{"id": f["id"], "checks": sorted({r.split(":")[0] for r in f["reasons"]})}
                          for f in report["failures"]]
    report["model_run"] = {
        "run_id": adapter.run_id, "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "provider": adapter.config["provider"], "model": adapter.config["model"],
        "models_reported": sorted({c.model_id for c in calls}), "effort": adapter.config["effort"],
        "prompt_version": adapter.config["prompt_version"],
        "prompt_sha256": hashlib.sha256(adapter.prompt.encode("utf-8")).hexdigest(), "set_sha256": set_hash,
        "price": adapter.config["price"], "max_cost_usd": adapter.config["max_cost_usd"],
        "cost_micro_usd": adapter.cost_micro_usd(), "calls": len(calls),
        "input_tokens": sum(c.input_tokens for c in calls), "output_tokens": sum(c.output_tokens for c in calls),
        "attempted": adapter.attempted, "errors": adapter.port_errors, "stopped": adapter.stopped,
        "floors": floors, "scores": scores, "floors_unset": unset, "floors_missed": low, "verdict": verdict}
    report["gate_passed"] = verdict == "pass"
    return report


def store(report: dict, results_dir: str) -> str:
    os.makedirs(results_dir, exist_ok=True)
    m = report["model_run"]
    stamp = m["at"].replace("-", "").replace(":", "")
    path = os.path.join(results_dir, f"{stamp}-{report['set']}-{m['model']}-{m['run_id'][:8]}.json")
    with open(path, "x", encoding="utf-8") as f:
        f.write(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    return path
