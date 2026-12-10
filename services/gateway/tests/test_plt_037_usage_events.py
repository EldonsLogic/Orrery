"""PLT-037: `meter.ai_usage` for model-call contract section 8 (response-cache hits, closed trace)."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import unittest

GATEWAY_PARENT = Path(__file__).resolve().parents[2]
EVENTS_PARENT = GATEWAY_PARENT / "blueprint" / "events"
for _path in (GATEWAY_PARENT, EVENTS_PARENT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from gateway import (  # noqa: E402
    DEFAULT_ASSUMED_RATES,
    CallUsage,
    GatewayContext,
    GatewayMeter,
    UlidGenerator,
    build_ai_usage_event,
    compute_call_cost,
)

try:
    import evstream  # noqa: E402
except ImportError:  # pragma: no cover - optional unless jsonschema installed
    evstream = None

CTX = GatewayContext(tenant_id="t_alpha", actor_kind="user", actor_id="u_1", correlation_id="aud_corr_1")


def _usage(**overrides: object) -> CallUsage:
    fields: dict = {
        "model_id": "synth-small",
        "tier": "small",
        "purpose": "chat",
        "input_tokens": 1_000,
        "output_tokens": 500,
    }
    fields.update(overrides)
    return CallUsage(**fields)


@unittest.skipIf(
    evstream is None and os.environ.get("REQUIRE_EVSTREAM_TESTS") != "1",
    "Requires jsonschema and services/blueprint/events on PYTHONPATH",
)
class UsageEventTests(unittest.TestCase):
    def _emit(self, usage: CallUsage) -> dict:
        meter = GatewayMeter()
        meter.record_call(CTX, usage)
        (event,) = meter.events_for_tenant(CTX.tenant_id)
        result = evstream.validate_event(event, stamped=False)
        self.assertTrue(result.ok, result.as_dict())
        return event

    def test_response_cache_hit_is_flagged_with_zero_usage(self) -> None:
        data = self._emit(_usage(input_tokens=0, output_tokens=0, cache_hit=True))["data"]
        self.assertIs(data["cache_hit"], True)
        for key in ("input_tokens", "output_tokens", "cached_tokens", "cost_micro_usd"):
            self.assertEqual(data[key], 0, key)

    def test_normal_call_has_no_cache_hit_field(self) -> None:
        data = self._emit(_usage())["data"]
        self.assertNotIn("cache_hit", data)
        # small tier: 1000 * 0.8 + 500 * 4 micro-USD
        self.assertEqual(data["cost_micro_usd"], 2_800)

    def test_trace_holds_only_the_contract_4_envelope_fields(self) -> None:
        schema = json.loads((EVENTS_PARENT / "schemas" / "envelope.schema.json").read_text(encoding="utf-8"))
        event = self._emit(
            _usage(
                prompt_version="v1",
                tool="sales_order.transition",
                audit_id="aud_1",
                agent_id="agent_1",
                latency_ms=42,
                metadata={"prompt": "synthetic prompt text", "routing_version": "rt_1"},
            )
        )
        self.assertEqual(set(event["trace"]), set(schema["properties"]["trace"]["properties"]))
        self.assertNotIn("synthetic prompt text", json.dumps(event))

    def test_trace_omits_fields_the_call_does_not_have(self) -> None:
        self.assertEqual(self._emit(_usage())["trace"], {"model_id": "synth-small"})


class CacheHitRefusalTests(unittest.TestCase):
    """No event is emitted here, so these run without the validator."""

    def test_cache_hit_with_token_usage_is_refused(self) -> None:
        for tokens in ({"input_tokens": 1, "output_tokens": 0}, {"input_tokens": 0, "output_tokens": 1}):
            with self.subTest(**tokens), self.assertRaises(ValueError):
                _usage(cache_hit=True, **tokens)

    def test_cache_hit_flag_must_be_a_boolean(self) -> None:
        with self.assertRaises(ValueError):
            _usage(cache_hit="false")

    def test_cache_hit_with_a_cost_is_refused(self) -> None:
        cost = compute_call_cost(DEFAULT_ASSUMED_RATES["small"], input_tokens=1_000, output_tokens=500)
        with self.assertRaises(ValueError):
            build_ai_usage_event(
                CTX,
                _usage(input_tokens=0, output_tokens=0, cache_hit=True),
                cost,
                event_id=UlidGenerator().generate(),
                occurred_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
            )


if __name__ == "__main__":
    unittest.main()
